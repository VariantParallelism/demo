"""Dashboard server. Classifies images with the requester of variant-parallelism.

The protocol and the aggregation come from `variant_parallelism.runtime.requester`. This file adds
a web API, the download of the released models and the controls of the emulated devices.
"""
import hashlib
import json
import logging
import mimetypes
import os
import tarfile
import threading
import time
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import food101
import numpy as np
from variant_parallelism.runtime.requester import NoAnswer, Requester, load_deployments

log = logging.getLogger("demo")
HERE = Path(__file__).parent
DASHBOARD = Path(os.environ.get("DASHBOARD", HERE.parent / "dashboard")).resolve()
MODELS = Path(os.environ.get("MODELS", "/models"))
LOCAL = Path(os.environ.get("LOCAL_RELEASE", "/release"))
URL = os.environ.get("RELEASE_URL", "https://github.com/VariantParallelism/variant-parallelism"
                     "/releases/download/v0.1.0")
FILES = {
    "vp-tflite.tar.gz": "ab86035b5b9fabb6cc5103aa4ac9de0682d966a948c39093c65703e3ac2f94c3",
    "vp-demo-float32.tar.gz": "fbe8151de08b2e511ffd4641ad956056e2fdd75d8c239edfe474a22ed1c8b7f8",
    "samples-cifar10.npz": "309668cc13ca599ae256ad4fb2a2a23e9f7ade1ffa3bcee0d8ed8d6f10c1c014",
}
DATASETS = {
    "food101": {"title": "Food-101", "run": "vp-food101", "baseline": "vp-food101-baseline"},
    "cifar10": {"title": "CIFAR-10", "run": "vp-cifar10", "baseline": "vp-cifar10-baseline"},
    "imagenet": {"title": "ImageNet", "run": "vp-imagenet-2023",
                 "baseline": "vp-imagenet-baseline"},
}
# Name in the dashboard -> address. DEVICES lists real devices, the one for the smallest variant
# first. BASELINE runs the full MobileNetV2, by default on the last device of that list.
ADDRESSES = [a.strip() for a in os.environ.get("DEVICES", "").split(",") if a.strip()]
EXTERNAL = bool(ADDRESSES)
DEVICES = {f"device-{i}": a for i, a in
           enumerate(ADDRESSES[:7] or [f"device-{i}" for i in range(1, 8)], 1)}
BASELINE = "baseline"
HOSTS = DEVICES | {BASELINE: os.environ.get("BASELINE")
                   or (ADDRESSES[:7][-1] if EXTERNAL else BASELINE)}
LABELS = json.loads((HERE / "labels.json").read_text())
EXPECTED = json.loads((HERE / "expected.json").read_text())
REPO = Path(os.environ.get("REPO", HERE.parent))


def git_commit() -> str | None:
    """The commit of the clone, or None for a copy without git."""
    git = REPO / ".git"
    try:
        head = (git / "HEAD").read_text().strip()
        if not head.startswith("ref: "):
            return head
        ref = head.removeprefix("ref: ")
        if (git / ref).is_file():
            return (git / ref).read_text().strip()
        for line in (git / "packed-refs").read_text().splitlines():
            if line.endswith(f" {ref}"):
                return line.split()[0]
    except OSError:
        pass
    return None


# Read once, so that the dashboard still asks for a restart after `git pull`. GitHub writes the
# commit into commit.txt when it packs the source code of a release.
CLONE = git_commit()
COMMIT = CLONE or (HERE / "commit.txt").read_text().strip()


def fetch_release() -> None:
    """Copy the models from a local folder, or download them once, and check them."""
    MODELS.mkdir(parents=True, exist_ok=True)
    for name, digest in FILES.items():
        done = MODELS / f"{name}.{digest[:12]}.ok"
        if done.exists():
            continue
        local = LOCAL / name
        if local.exists():
            log.info("reading %s", local)
            data = local.read_bytes()
        else:
            log.info("downloading %s/%s", URL, name)
            with urllib.request.urlopen(f"{URL}/{name}", timeout=60) as r:
                data = r.read()
        if hashlib.sha256(data).hexdigest() != digest:
            raise SystemExit(f"{name}: wrong checksum")
        (MODELS / name).write_bytes(data)
        if name.endswith(".tar.gz"):
            with tarfile.open(MODELS / name) as tar:
                tar.extractall(MODELS, filter="data")
            (MODELS / name).unlink()
        done.touch()


def fetch_food101() -> bool:
    log.info("getting %d Food-101 test images", len(food101.INDEX["images"]))
    try:
        food101.download(MODELS / "food101")
        return True
    except (OSError, ValueError) as e:
        log.warning("Food-101 images are not available, starting with CIFAR-10: %s", e)
        del DATASETS["food101"]
        return False


def load(run: str, hosts: list[str]) -> tuple[Requester, dict]:
    manifest = MODELS / run / "tflite-float32" / "manifest.json"
    info = json.loads(manifest.read_text())
    nodes = [{"host": host, "variant": v["name"]}
             for host, v in zip(hosts, info["variants"], strict=False)]
    return Requester(load_deployments(manifest, nodes), k=2), info


def describe(vote: np.ndarray, ms: float, names: list[str]) -> dict:
    best = np.argsort(-vote, kind="stable")[:2]
    return {"ms": ms, "top": [[names[i], float(vote[i])] for i in best]}


class Cluster:
    """The variants and the baseline; changing the dataset sends new models to the same devices."""

    def __init__(self, dataset: str):
        self.lock = threading.Lock()
        self.requester: Requester | None = None
        self.baseline: Requester | None = None
        self.variants_first = False
        self.status: dict[str, dict | None] = dict.fromkeys(HOSTS)
        with np.load(MODELS / "samples-cifar10.npz") as z:
            self.samples, self.labels = z["images"], z["labels"]
        self.select(dataset)
        for name in self.status:
            threading.Thread(target=self._watch, args=(name,), daemon=True).start()

    def select(self, dataset: str) -> None:
        with self.lock:
            for requester in (self.requester, self.baseline):
                if requester:
                    requester.close()
            self.dataset = dataset
            self.requester, self.info = load(DATASETS[dataset]["run"], [*DEVICES.values()])
            self.baseline, self.baseline_info = load(
                DATASETS[dataset]["baseline"], [HOSTS[BASELINE]])

    def sample_count(self) -> int:
        return {"cifar10": len(self.samples), "food101": len(food101.INDEX["images"])}.get(
            self.dataset, 0)

    def classify(self, image: np.ndarray | None, sample: int | None, deadline_ms: float) -> dict:
        with self.lock:
            dataset, size, links = self.dataset, self.info["input_size"], self.requester.links
            names = LABELS[dataset]
            out = {"dataset": dataset, "devices": {}, "label": None, "baseline": None}
            if sample is not None:
                if not self.sample_count():
                    raise ValueError("this dataset has no sample images")
                sample %= self.sample_count()
                if dataset == "cifar10":
                    image, truth = self.samples[sample], int(self.labels[sample])
                else:                    # the browser has decoded and scaled the picture
                    truth = food101.INDEX["images"][sample]["label"]
                out["truth"] = names[truth]
            if image.size != size * size * 3:
                raise ValueError(f"expected {size} x {size} RGB pixels")
            image = image.reshape(size, size, 3)
            # One after the other, so that they do not compete for the processor. They take turns in
            # going first, because the first one often has to wake the processor up.
            self.variants_first = not self.variants_first
            answers = {}
            for requester in ((self.requester, self.baseline) if self.variants_first
                              else (self.baseline, self.requester)):
                t0 = time.perf_counter()
                try:
                    answers[requester] = requester.infer(image, deadline_ms)
                except NoAnswer:
                    answers[requester] = None
                    if requester is self.requester:
                        out["latency_ms"] = (time.perf_counter() - t0) * 1000
            p, b, link = answers[self.requester], answers[self.baseline], self.baseline.links[0]
            if b:
                out["baseline"] = {"label": names[b.label], "latency_ms": b.latency_ms} | describe(
                    b.votes[link.key], b.worker_ms[link.key], names)
        if p:
            out |= {"label": names[p.label], "confidence": float(p.probs[p.label]),
                    "latency_ms": p.latency_ms}
            out["devices"] = {
                name: describe(p.votes[link.key], p.worker_ms[link.key], names)
                for name, link in zip(DEVICES, links, strict=False) if link.key in p.votes}
        return out

    def state(self) -> dict:
        with self.lock:
            links = [*zip(DEVICES, self.requester.links, strict=False),
                     (BASELINE, self.baseline.links[0])]
            dataset, info = self.dataset, self.info
            variants = {v["name"]: v
                        for v in info["variants"] + self.baseline_info["variants"]}
        return {
            "commit": COMMIT, "clone": bool(CLONE), "dataset": dataset, "input_size": info["input_size"],
            "datasets": {k: v["title"] for k, v in DATASETS.items()},
            "samples": self.sample_count(), "external": EXTERNAL,
            "devices": [{
                "name": name, "host": link.dep.host, "variant": link.dep.variant,
                "online": link.ready.is_set(), "control": self.status[name],
                "bytes": variants[link.dep.variant]["bytes"],
                "macs": variants[link.dep.variant]["macs"],
                "baseline": name == BASELINE,
            } for name, link in links],
        }

    def control(self, name: str, action: str, body: bytes = b"") -> dict:
        request = urllib.request.Request(f"http://{HOSTS[name]}:7701/{action}", data=body,
                                         method="POST")
        with urllib.request.urlopen(request, timeout=3) as r:
            self.status[name] = json.load(r)
        return self.status[name]

    def _watch(self, name: str) -> None:
        while True:
            try:
                with urllib.request.urlopen(f"http://{HOSTS[name]}:7701/", timeout=2) as r:
                    self.status[name] = json.load(r)
            except (OSError, ValueError):
                self.status[name] = None
            time.sleep(1)


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    cluster: Cluster

    def _send(self, body: bytes, kind: str, code: int = 200, cache: str = "no-store") -> None:
        self.send_response(code)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", cache)
        self.end_headers()
        self.wfile.write(body)

    def _json(self, value, code: int = 200) -> None:
        self._send(json.dumps(value).encode(), "application/json", code)

    def do_GET(self) -> None:
        path = urlsplit(self.path).path
        if path == "/api/state":
            return self._json(self.cluster.state())
        if path == "/api/expected":
            return self._json(EXPECTED)
        if path == "/api/samples":
            return self._send(self.cluster.samples.tobytes(), "application/octet-stream")
        if path.startswith("/api/food101/"):
            number = path.rsplit("/", 1)[1]
            file = MODELS / "food101" / f"{number}.jpg"
            if not number.isdecimal() or not file.is_file():
                return self._json({"error": "not found"}, 404)
            return self._send(file.read_bytes(), "image/jpeg", cache="max-age=86400")
        file = (DASHBOARD / (path.lstrip("/") or "index.html")).resolve()
        if not file.is_relative_to(DASHBOARD) or not file.is_file():
            return self._json({"error": "not found"}, 404)
        self._send(file.read_bytes(), mimetypes.guess_type(file)[0] or "application/octet-stream")

    def do_POST(self) -> None:
        length = int(self.headers.get("Content-Length", 0))
        if length > 1_000_000:
            self.close_connection = True
            return self._json({"error": "too large"}, 413)
        body = self.rfile.read(length)
        origin = self.headers.get("Origin")
        if origin and urlsplit(origin).netloc != self.headers.get("Host"):
            return self._json({"error": "cross-origin request"}, 403)
        url = urlsplit(self.path)
        parts, query = url.path.strip("/").split("/"), parse_qs(url.query)
        try:
            if parts == ["api", "classify"]:
                sample = int(query["sample"][0]) if "sample" in query else None
                deadline = min(max(float(query.get("deadline", ["200"])[0]), 10), 2000)
                return self._json(self.cluster.classify(
                    np.frombuffer(body, np.uint8), sample, deadline))
            if parts[:2] == ["api", "dataset"] and parts[2] in DATASETS:
                self.cluster.select(parts[2])
                return self._json(self.cluster.state())
            if parts[:2] == ["api", "device"] and parts[2] in self.cluster.status \
                    and parts[3] in ("start", "stop", "configure"):
                return self._json(self.cluster.control(parts[2], parts[3], body))
        except OSError:
            return self._json({"error": "this device does not answer"}, 502)
        except (IndexError, ValueError) as e:
            return self._json({"error": str(e)}, 400)
        self._json({"error": "not found"}, 404)

    def log_message(self, *_) -> None:
        pass


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s")
    fetch_release()
    Handler.cluster = Cluster("food101" if fetch_food101() else "cifar10")
    log.info("open http://localhost:%s", os.environ.get("PUBLIC_PORT", "8090"))
    ThreadingHTTPServer(("0.0.0.0", 8090), Handler).serve_forever()
