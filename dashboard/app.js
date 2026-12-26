const $ = (id) => document.getElementById(id);
const post = async (path, body) => {
  const r = await fetch(path, { method: "POST", body });
  const data = await r.json();
  if (!r.ok) throw new Error(data.error);
  return data;
};
const BARS = 150;
let state, expected, samples, cards = {}, paused = false, epoch = 0;
let switching = false, working = Promise.resolve();   // a new task waits for the image in progress
let source = null;                       // the picture or video that is classified
let next = 0, history = [], ours = [], theirs = [], lastKey = "";

function fail(e) {
  $("error").textContent = e.message;
  $("error").hidden = false;
  clearTimeout(fail.timer);
  fail.timer = setTimeout(() => { $("error").hidden = true; }, 5000);
}
const keep = (list, value) => { list.push(value); if (list.length > 20) list.shift(); };
const median = (list, i) => {
  const v = list.map((x) => x[i]).sort((a, b) => a - b);
  return v.length ? v[v.length >> 1] : null;
};
const compare = (row, ours, base) => {   // the better one is bold, and lower is better
  const known = ours !== null && base !== null;
  $(`o-${row}`).classList.toggle("best", known ? ours < base : ours !== null);
  $(`b-${row}`).classList.toggle("best", known ? base < ours : base !== null);
};
const label = (button, icon, text) => {  // of a button with an icon
  button.querySelector("use").setAttribute("href", `#i-${icon}`);
  button.querySelector("span").textContent = text;
};
const variants = () => state.devices.filter((d) => !d.baseline);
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
    const card = el("article", d.baseline ? "card base" : "card"), head = el("div", "head"), c = { card };
    c.state = el("span", "state");
    head.append(el("b", "", d.name.replace("device-", "Device ").replace("baseline", "Base model")), el("span", "muted", d.baseline ? "full network" : `variant ${d.variant.replace(/^v(im)?/, "V$1")}`), c.state);
    c.ms = el("p", "ms", "-");
    c.votes = el("div", "votes");
    const model = el("p", "muted", `${state.external ? `${d.host}, ` : ""}${(d.bytes / 1e6).toFixed(2)} MB, ${Math.round(d.macs / 1e6)} M operations`);
    c.delay = slider("Delay", 1000, 10, (v) => `${v} ms`, (v) => configure(d.name, { delay_ms: v }));
    c.loss = slider("Loss", 100, 5, (v) => `${v} %`, (v) => configure(d.name, { drop_rate: v / 100 }));
    c.button = el("button");
    c.button.innerHTML = '<svg class="icon" aria-hidden="true"><use href="#i-stop"/></svg><span>Stop</span>';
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
  if (at !== epoch || switching) return;
  if (s.commit !== state.commit) return location.reload();   // the demo was updated
  const changed = s.dataset !== state.dataset;           // from another window
  state = s;
  if (changed) { $("dataset").value = s.dataset; if (s.samples) use(null); return reset(); }
  for (const d of s.devices) {
    const c = cards[d.name];
    if (!c) continue;
    c.online = d.online;
    c.running = !!d.control?.running;
    c.button.disabled = !d.control;
    label(c.button, ...(!d.control ? ["off", state.external ? "No connection" : "Container is down"] : c.running ? ["stop", "Stop"] : ["restart", "Restart"]));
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
const ahead = document.createElement("canvas");
async function loadFood(i) {               // scaled to a square, as for the measured accuracy
  const r = await fetch(`/api/food101/${i}`);
  if (!r.ok) throw new Error("A Food-101 image is missing.");
  const picture = await createImageBitmap(await r.blob(), { imageOrientation: "none" });
  const n = state.input_size;             // drawn aside and shown together with its answer
  Object.assign(ahead, { width: n, height: n });
  const ctx = ahead.getContext("2d", { willReadFrequently: true });
  ctx.imageSmoothingQuality = "low";
  ctx.drawImage(picture, 0, 0, n, n);
  picture.close();
  return pixels(ctx, n);
}
function grab() {                         // centre square of the picture
  const n = state.input_size, ctx = $("view").getContext("2d", { willReadFrequently: true });
  const w = source.videoWidth || source.width, h = source.videoHeight || source.height, s = Math.min(w, h);
  ctx.imageSmoothingQuality = "high";
  ctx.drawImage(source, (w - s) / 2, (h - s) / 2, s, s, 0, 0, n, n);
  return pixels(ctx, n);
}
function pixels(ctx, n) {
  const a = ctx.getImageData(0, 0, n, n).data, rgb = new Uint8Array(n * n * 3);
  for (let p = 0, q = 0; p < a.length; p += 4) { rgb[q++] = a[p]; rgb[q++] = a[p + 1]; rgb[q++] = a[p + 2]; }
  return rgb;
}
function show(r) {
  const answered = Object.keys(r.devices), used = variants(), total = used.length, b = r.baseline;
  $("label").textContent = r.label ?? "no answer";
  $("label").classList.toggle("none", r.label === null);
  $("detail").textContent = r.label === null ? "No device answered before the deadline."
    : `${Math.round(r.confidence * 100)} % of the combined score` +
      (r.truth ? (r.truth === r.label ? ", correct" : `, wrong, this is a ${r.truth}`) : "");
  const verdict = (id, label) => {
    $(id).textContent = label ?? "no answer";
    $(id).className = !label ? "bad" : !r.truth ? "" : label === r.truth ? "good" : "bad";
  };
  verdict("o-label", r.label);
  verdict("b-label", b?.label);
  $("o-answers").textContent = `${answered.length} of ${total}`;
  $("b-answers").textContent = `${b ? 1 : 0} of 1`;
  const key = used.filter((d) => d.name in r.devices).map((d) => d.variant).join("+");
  if (key !== lastKey) { ours = []; lastKey = key; }          // other devices, other times
  if (key) keep(ours, [Math.max(...answered.map((d) => r.devices[d].ms)), r.latency_ms]);
  if (b) keep(theirs, [b.ms, b.latency_ms]);
  const ms = [median(ours, 0), b ? median(theirs, 0) : null, median(ours, 1), b ? median(theirs, 1) : null];
  ["o-cpu", "b-cpu", "o-ms", "b-ms"].forEach((id, i) => { $(id).textContent = ms[i] === null ? "-" : `${ms[i].toFixed(1)} ms`; });
  compare("cpu", ms[0], ms[1]);
  compare("ms", ms[2], ms[3]);
  for (const [name, c] of Object.entries(cards)) {
    const a = name === "baseline" ? b : r.devices[name];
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
  const e = expected[r.dataset][key], base = expected[r.dataset].mobilenetv2;
  const base_ms = median(theirs, 1);
  const late = used.some((d) => cards[d.name]?.online && !(d.name in r.devices));
  $("s-value").textContent = key && base_ms ? `${(base_ms / ms[2]).toFixed(1)}×` : "-";
  $("s-note").textContent = !key ? "" : late ? "a late device holds up the answer" : base_ms ? `${ms[2].toFixed(1)} ms instead of ${base_ms.toFixed(1)} ms` : "";
  $("a-value").textContent = e === undefined ? "-" : `${e.toFixed(1)} %`;
  $("a-note").textContent = `base model ${base.toFixed(1)} %`;
}

function drawStrip(total) {
  const c = $("strip"), dpr = devicePixelRatio || 1, w = c.clientWidth, h = c.clientHeight;
  if (c.width !== Math.round(w * dpr) || c.height !== Math.round(h * dpr)) { c.width = Math.round(w * dpr); c.height = Math.round(h * dpr); }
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
    let wait = 60, done;
    working = new Promise((f) => { done = f; });
    if (!paused && !switching && (labelled || (source && (source.videoWidth || source.width)))) {
      try {
        const deadline = $("deadline").value;
        let r;
        if (labelled) {
          const i = next++ % state.samples;
          if (state.dataset === "food101") {
            const body = await loadFood(i);
            if (at !== epoch) { done(); continue; }
            r = await post(`/api/classify?deadline=${deadline}&sample=${i}`, body);
            if (at === epoch) $("view").getContext("2d").drawImage(ahead, 0, 0);
          } else {
            r = await post(`/api/classify?deadline=${deadline}&sample=${i}`);
            if (at === epoch) showSample(i);
          }
          if (at === epoch) show(r);
          wait = +$("rate").value ? 1000 / $("rate").value : 0;
        } else {
          r = await post(`/api/classify?deadline=${deadline}`, grab());
          if (at === epoch && r.dataset === state.dataset) show(r);
          wait = 100;
        }
      } catch (e) { if (at === epoch) fail(e); wait = 1000; }
    }
    done();
    await new Promise((f) => setTimeout(f, Math.max(0, wait - (performance.now() - t0))));
  }
}

// ---- controls -------------------------------------------------------------
function reset() {
  epoch++;
  history = []; ours = []; theirs = []; lastKey = ""; next = 0;
  const live = !state.samples;
  $("live").hidden = !live;
  $("rate-box").hidden = live;
  Object.assign($("view"), { width: state.input_size, height: state.input_size });
  $("view").classList.toggle("pixels", state.input_size < 64);
  $("label").textContent = "waiting"; $("label").classList.remove("none");
  for (const id of ["detail", "s-note", "a-note"]) $(id).textContent = "";
  for (const id of ["s-value", "a-value"]) $(id).textContent = "-";
  for (const id of ["label", "answers", "cpu", "ms"]) for (const who of "ob") {
    $(`${who}-${id}`).textContent = "-"; $(`${who}-${id}`).className = "";
  }
  const base = state.devices.find((d) => d.baseline), used = variants();
  const range = (f, format) => [Math.min(...used.map(f)), Math.max(...used.map(f))].map(format).join(" to ");
  const mb = (d) => d.bytes / 1e6, macs = (d) => d.macs / 1e6;
  $("o-size").textContent = `${range(mb, (x) => x.toFixed(1))} MB`;
  $("b-size").textContent = `${mb(base).toFixed(1)} MB`;
  $("o-macs").textContent = range(macs, Math.round);
  $("b-macs").textContent = Math.round(macs(base));
  compare("size", Math.max(...used.map(mb)), mb(base));
  compare("macs", Math.max(...used.map(macs)), macs(base));
  $("b-note").textContent = `The base model is the full MobileNetV2 on ${state.external ? "one of the devices" : "one more device"}. It gets every image too, and we alternate which side goes first. Times are medians over the latest 20 images with float32 models, and the time to the answer includes sending the image.` +
    (state.dataset === "imagenet" ? " Its weights and its accuracy are those published by Keras." : "");
  $("hint").textContent = live ? "Pictures stay on this machine. The models see the centre square." : "";
  $("place").textContent = state.external ? "Time to the answer includes the network between this machine and your boards." : "All devices are containers on a single machine, so expect other times on edge hardware.";
  buildCards();
  drawStrip(used.length);
  refresh();
}
function use(s) {
  $("video").srcObject?.getTracks().forEach((t) => t.stop());
  $("video").srcObject = null;
  source = s;
}
$("dataset").onchange = async (e) => {
  switching = true;
  try {
    await working;
    state = await post(`/api/dataset/${e.target.value}`);
    if (state.samples) use(null);
    reset();
  } catch (x) { fail(x); }
  switching = false;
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
$("pause").onclick = () => { paused = !paused; label($("pause"), ...(paused ? ["play", "Continue"] : ["pause", "Pause"])); };
$("random").onclick = () => {
  const up = variants().filter((d) => d.control?.running);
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
for (const b of document.querySelectorAll(".copy")) {
  const text = b.textContent;
  b.onclick = async () => {
    try { await navigator.clipboard.writeText(b.parentElement.querySelector("pre").textContent); label(b, "check", "Copied"); } catch (e) { label(b, "copy", "Not possible"); }
    setTimeout(() => { label(b, "copy", text); }, 1500);
  };
}
const themeLabel = () => $("theme").setAttribute("aria-label", document.documentElement.dataset.theme === "light" ? "Switch to dark mode" : "Switch to light mode");
const setMenu = (open) => {
  $("topbar").classList.toggle("open", open);
  $("menu").setAttribute("aria-expanded", open);
  $("menu").setAttribute("aria-label", open ? "Close the menu" : "Open the menu");
};
$("menu").onclick = () => setMenu(!$("topbar").classList.contains("open"));
$("nav-links").onclick = () => setMenu(false);
$("theme").onclick = () => {
  const t = document.documentElement.dataset.theme === "light" ? "dark" : "light";
  document.documentElement.dataset.theme = t;
  try { localStorage.setItem("theme", t); } catch (e) {}
  themeLabel();
};

// ---- update notice -------------------------------------------------------
const REPO = "VariantParallelism/demo";
function updateCommand() {
  const env = location.port === "8090" || !location.port ? "" : `PORT=${location.port} `;
  const up = "docker compose up -d --pull always --force-recreate";
  if (!state.external) return `git pull && ${env}${up}`;
  const hosts = variants().map((d) => d.host), base = state.devices.find((d) => d.baseline).host;
  return `git pull && ${env}DEVICES=${hosts.join(",")} BASELINE=${base} ${up} --no-deps dashboard`;
}
async function checkUpdate() {
  if (!/^[0-9a-f]{40}$/.test(state.commit)) return;
  let news, skipped;
  try {
    const r = await fetch(`https://api.github.com/repos/${REPO}/compare/${state.commit}...main`, { cache: "no-cache" });
    if (!r.ok) return;                   // a commit that is not on GitHub, or too many requests
    news = await r.json();
  } catch (e) { return; }                // offline
  try { skipped = localStorage.getItem("skip-update"); } catch (e) {}
  const latest = news.commits?.at(-1);
  if (!news.ahead_by || !latest || latest.sha === skipped) { $("update").hidden = true; return; }
  $("update-title").textContent = news.ahead_by === 1 ? "The demo has a new commit." : `The demo has ${news.ahead_by} new commits.`;
  $("update-commit").textContent = latest.commit.message.split("\n")[0];
  $("update-commit").href = `https://github.com/${REPO}/commit/${latest.sha}`;
  $("update-date").textContent = new Date(latest.commit.committer.date).toLocaleDateString("en-GB", { day: "numeric", month: "long", year: "numeric" });
  $("update-command").textContent = updateCommand();
  $("update-how").hidden = $("update-run").hidden = !state.clone;
  $("update-zip").hidden = state.clone;
  $("update-boards").hidden = !state.external || !state.clone;
  $("update-close").onclick = () => {
    $("update").hidden = true;
    try { localStorage.setItem("skip-update", latest.sha); } catch (e) {}
  };
  $("update").hidden = false;
}

(async () => {
  themeLabel();
  state = await (await fetch("/api/state")).json();
  expected = await (await fetch("/api/expected")).json();
  samples = new Uint8Array(await (await fetch("/api/samples")).arrayBuffer());
  for (const [k, title] of Object.entries(state.datasets)) {
    const o = el("option", "", title);
    o.value = k;
    $("dataset").append(o);
  }
  $("dataset").value = state.dataset;
  reset();
  setInterval(() => refresh().catch(() => {}), 1000);
  checkUpdate();
  setInterval(checkUpdate, 3600e3);
  loop();
})().catch(fail);
