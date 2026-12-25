const $ = (id) => document.getElementById(id);
const post = async (path, body) => {
  const r = await fetch(path, { method: "POST", body });
  const data = await r.json();
  if (!r.ok) throw new Error(data.error);
  return data;
};
const WINDOW = 500, BARS = 150;
let state, expected, samples, cards = {}, paused = false, epoch = 0;
let source = null;                       // the picture or video that is classified
let next = 0, recent = [], perSet = {}, history = [];

function fail(e) {
  $("error").textContent = e.message;
  $("error").hidden = false;
  clearTimeout(fail.timer);
  fail.timer = setTimeout(() => { $("error").hidden = true; }, 5000);
}
const el = (tag, cls, text) => {
  const e = document.createElement(tag);
  if (cls) e.className = cls;
  if (text !== undefined) e.textContent = text;
  return e;
};

// ---- devices -------------------------------------------------------------
function buildCards() {
  $("cards").replaceChildren();
  cards = {};
  for (const d of state.devices) {
    const card = el("article", "card"), head = el("div", "head"), c = { card };
    c.state = el("span", "state");
    head.append(el("b", "", d.name), el("span", "muted", `variant ${d.variant}`), c.state);
    c.ms = el("p", "ms", "-");
    c.votes = el("div", "votes");
    const model = el("p", "muted", `${(d.bytes / 1e6).toFixed(2)} MB, ${Math.round(d.macs / 1e6)} M MACs`);
    c.delay = slider("Delay", 1000, 10, (v) => `${v} ms`, (v) => configure(d.name, { delay_ms: v }));
    c.loss = slider("Loss", 100, 5, (v) => `${v} %`, (v) => configure(d.name, { drop_rate: v / 100 }));
    c.button = el("button", "", "Stop");
    c.button.onclick = () => device(d.name, c.running ? "stop" : "start");
    card.append(head, model, c.ms, c.votes, c.delay.box, c.loss.box, c.button);
    $("cards").append(card);
    cards[d.name] = c;
  }
}
function slider(name, max, step, format, send) {
  const box = el("label", "", name), input = el("input"), out = el("output");
  Object.assign(input, { type: "range", min: 0, max, step, value: 0 });
  const s = { box, busy: false, set(v) { if (!s.busy) { input.value = v; out.textContent = format(+input.value); } } };
  input.oninput = () => { s.busy = true; out.textContent = format(+input.value); };
  input.onchange = async () => { await send(+input.value); s.busy = false; };
  box.append(input, out);
  s.set(0);
  return s;
}
const device = (name, action) => post(`/api/device/${name}/${action}`).then(refresh).catch(fail);
const configure = (name, values) => post(`/api/device/${name}/configure`, JSON.stringify(values)).then(refresh).catch(fail);

async function refresh() {
  const at = epoch, s = await (await fetch("/api/state")).json();
  if (at !== epoch) return;
  state = s;
  for (const d of s.devices) {
    const c = cards[d.name];
    if (!c) continue;
    c.online = d.online;
    c.running = !!d.control?.running;
    c.button.disabled = !d.control;
    c.button.textContent = !d.control ? "Container is down" : c.running ? "Stop" : "Restart";
    if (d.control) { c.delay.set(d.control.delay_ms); c.loss.set(Math.round(d.control.drop_rate * 100)); }
    if (!d.online) { mark(c, "down", c.running ? "connecting" : "stopped"); c.ms.textContent = "-"; }
    c.card.classList.toggle("off", !d.online);
  }
}
function mark(c, cls, text) {
  c.state.className = `state ${cls}`;
  c.state.textContent = text;
  c.card.classList.toggle("late", cls === "late");
}

// ---- one image -------------------------------------------------------------
function showSample(i) {
  const n = 32, ctx = $("view").getContext("2d"), px = ctx.createImageData(n, n);
  for (let p = 0, q = i * n * n * 3; p < px.data.length; p += 4, q += 3) {
    px.data.set([samples[q], samples[q + 1], samples[q + 2], 255], p);
  }
  ctx.putImageData(px, 0, 0);
}
function grab() {                         // centre square of the picture, as RGB bytes
  const n = state.input_size, ctx = $("view").getContext("2d", { willReadFrequently: true });
  const w = source.videoWidth || source.width, h = source.videoHeight || source.height, s = Math.min(w, h);
  ctx.imageSmoothingQuality = "high";
  ctx.drawImage(source, (w - s) / 2, (h - s) / 2, s, s, 0, 0, n, n);
  const a = ctx.getImageData(0, 0, n, n).data, rgb = new Uint8Array(n * n * 3);
  for (let p = 0, q = 0; p < a.length; p += 4) { rgb[q++] = a[p]; rgb[q++] = a[p + 1]; rgb[q++] = a[p + 2]; }
  return rgb;
}
function show(r) {
  const answered = Object.keys(r.devices), total = state.devices.length;
  $("label").textContent = r.label ?? "no answer";
  $("label").classList.toggle("none", r.label === null);
  $("detail").textContent = r.label === null ? "No device answered before the deadline."
    : `${Math.round(r.confidence * 100)} % of the combined score` +
      (r.truth ? (r.truth === r.label ? ", correct" : `, wrong, this is a ${r.truth}`) : "");
  $("t-answers").textContent = `${answered.length} of ${total}`;
  $("t-latency").textContent = `${r.latency_ms.toFixed(1)} ms`;
  for (const [name, c] of Object.entries(cards)) {
    const a = r.devices[name];
    if (!a) { if (c.online) mark(c, "late", "no answer"); continue; }
    mark(c, "ok", "answered");
    c.ms.textContent = `${a.ms.toFixed(1)} ms`;
    c.votes.replaceChildren(...a.top.map(([label, p]) => {
      const v = el("div", "vote"), bar = el("i");
      bar.style.width = `${p * 100}%`;
      v.append(bar, el("span", "", label), el("span", "", `${Math.round(p * 100)} %`));
      return v;
    }));
  }
  history.push(answered.length);
  if (history.length > BARS) history.shift();
  drawStrip(total);
  const key = state.devices.filter((d) => d.name in r.devices).map((d) => d.variant).join("+");
  if (r.truth) {
    const hit = r.truth === r.label;
    recent.push(hit);
    if (recent.length > WINDOW) recent.shift();
    const s = perSet[key] ??= { n: 0, hits: 0 };
    s.n++; s.hits += hit;
    $("t-window").textContent = percent(recent.filter(Boolean).length, recent.length);
    $("t-set").textContent = percent(s.hits, s.n);
  }
  const e = expected[r.dataset][key];
  $("expected").textContent = e === undefined ? "Without an answer there is no prediction."
    : `Measured accuracy of ${key.replaceAll("+", ", ")} on the full ${state.datasets[r.dataset]} test set: ${e.toFixed(1)} %`;
}
const percent = (hits, n) => `${(100 * hits / n).toFixed(1)} %`;

function drawStrip(total) {
  const c = $("strip"), dpr = devicePixelRatio || 1, w = c.clientWidth, h = 84;
  if (c.width !== Math.round(w * dpr)) { c.width = Math.round(w * dpr); c.height = h * dpr; }
  const g = c.getContext("2d"), css = getComputedStyle(document.documentElement), left = 18, base = h - 6;
  g.setTransform(dpr, 0, 0, dpr, 0, 0);
  g.clearRect(0, 0, w, h);
  g.font = "13px sans-serif";
  g.textBaseline = "middle";
  const y = (v) => base - (v / total) * (h - 16);
  for (const v of [0, total]) {
    g.fillStyle = css.getPropertyValue("--line"); g.fillRect(left, y(v), w - left, 1);
    g.fillStyle = css.getPropertyValue("--muted"); g.fillText(v, 4, y(v));
  }
  const step = (w - left) / BARS;
  history.forEach((v, i) => {
    g.fillStyle = css.getPropertyValue(v ? "--accent" : "--bad");
    g.fillRect(left + i * step, y(v || total), Math.max(1, step - 2), base - y(v || total));
  });
}

async function loop() {
  for (;;) {
    const t0 = performance.now(), at = epoch, labelled = state.samples > 0;
    let wait = 60;
    if (!paused && (labelled || (source && (source.videoWidth || source.width)))) {
      try {
        const deadline = $("deadline").value;
        let r;
        if (labelled) {
          const i = next++ % state.samples;
          r = await post(`/api/classify?deadline=${deadline}&sample=${i}`);
          if (at === epoch) { showSample(i); show(r); }
          wait = +$("rate").value ? 1000 / $("rate").value : 0;
        } else {
          r = await post(`/api/classify?deadline=${deadline}`, grab());
          if (at === epoch && r.dataset === state.dataset) show(r);
          wait = 100;
        }
      } catch (e) { if (at === epoch) fail(e); wait = 1000; }
    }
    await new Promise((f) => setTimeout(f, Math.max(0, wait - (performance.now() - t0))));
  }
}

// ---- controls -------------------------------------------------------------
function reset() {
  epoch++;
  recent = []; perSet = {}; history = [];
  const live = !state.samples;
  $("live").hidden = !live;
  $("rate-box").hidden = live;
  document.querySelectorAll(".labelled").forEach((e) => { e.hidden = live; });
  Object.assign($("view"), { width: state.input_size, height: state.input_size });
  $("view").classList.toggle("pixels", !live);
  $("label").textContent = "waiting"; $("label").classList.remove("none");
  for (const id of ["detail", "expected"]) $(id).textContent = "";
  for (const id of ["t-answers", "t-latency", "t-window", "t-set"]) $(id).textContent = "-";
  $("hint").textContent = live
    ? "Pictures go to the devices on this computer and nowhere else. The models see the centre square."
    : `${state.samples} test images with known labels, 32 x 32 pixels each.`;
  buildCards();
  refresh();
}
function use(s) {
  $("video").srcObject?.getTracks().forEach((t) => t.stop());
  $("video").srcObject = null;
  source = s;
}
$("dataset").onchange = async (e) => {
  try { state = await post(`/api/dataset/${e.target.value}`); if (state.samples) use(null); reset(); } catch (x) { fail(x); }
};
$("camera").onclick = async () => {
  try {
    const stream = await navigator.mediaDevices.getUserMedia({ video: true });
    use(null);
    $("video").srcObject = stream; $("video").hidden = false;
    await $("video").play();
    source = $("video");
  } catch (e) { fail(new Error(`The camera is not available. ${e.message}`)); }
};
$("open").onclick = () => $("file").click();
$("file").onchange = async (e) => {
  const file = e.target.files[0];
  e.target.value = "";
  if (file) try { use(await createImageBitmap(file)); } catch { fail(new Error("This file is not a picture.")); }
};
$("pause").onclick = () => { paused = !paused; $("pause").textContent = paused ? "Continue" : "Pause"; };
$("random").onclick = () => {
  const up = state.devices.filter((d) => d.control?.running);
  if (up.length) device(up[Math.floor(Math.random() * up.length)].name, "stop");
};
$("all").onclick = async () => {
  try {
    await Promise.all(state.devices.filter((d) => d.control).map(async (d) => {
      await post(`/api/device/${d.name}/configure`, JSON.stringify({ delay_ms: 0, jitter_ms: 0, drop_rate: 0 }));
      await post(`/api/device/${d.name}/start`);
    }));
  } catch (e) { fail(e); }
  refresh();
};
const themeLabel = () => { $("theme").textContent = document.documentElement.dataset.theme === "light" ? "Dark mode" : "Light mode"; };
$("theme").onclick = () => {
  const t = document.documentElement.dataset.theme === "light" ? "dark" : "light";
  document.documentElement.dataset.theme = t;
  try { localStorage.setItem("theme", t); } catch (e) {}
  themeLabel();
};

(async () => {
  themeLabel();
  state = await (await fetch("/api/state")).json();
  expected = await (await fetch("/api/expected")).json();
  samples = new Uint8Array(await (await fetch("/api/samples")).arrayBuffer());
  for (const [k, title] of Object.entries(state.datasets)) {
    const o = el("option", "", k === "cifar10" ? `${title}, labelled test images` : `${title}, camera or picture`);
    o.value = k;
    $("dataset").append(o);
  }
  $("dataset").value = state.dataset;
  reset();
  setInterval(() => refresh().catch(() => {}), 1000);
  loop();
})().catch(fail);
