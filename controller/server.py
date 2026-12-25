"""Dashboard server. Classifies images with the master of variant-parallelism.

The protocol and the aggregation come from `variant_parallelism.runtime.master`. This file adds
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

import numpy as np
from variant_parallelism.runtime.master import Master, NoAnswer, load_deployments

log = logging.getLogger("demo")
HERE = Path(__file__).parent
DASHBOARD = Path(os.environ.get("DASHBOARD", HERE.parent / "dashboard")).resolve()
MODELS = Path(os.environ.get("MODELS", "/models"))
LOCAL = Path(os.environ.get("LOCAL_RELEASE", "/release"))
URL = os.environ.get("RELEASE_URL", "https://github.com/VariantParallelism/variant-parallelism"
                     "/releases/download/v0.1.0")
FILES = {
    "vp-tflite.tar.gz": "ab86035b5b9fabb6cc5103aa4ac9de0682d966a948c39093c65703e3ac2f94c3",
    "samples-cifar10.npz": "309668cc13ca599ae256ad4fb2a2a23e9f7ade1ffa3bcee0d8ed8d6f10c1c014",
}
DATASETS = {
    "cifar10": {"title": "CIFAR-10", "run": "vp-cifar10", "samples": True},
    "food101": {"title": "Food-101", "run": "vp-food101", "samples": False},
    "imagenet": {"title": "ImageNet", "run": "vp-imagenet-2023", "samples": False},
}
DEVICES = [f"device-{i}" for i in range(1, 8)]
LABELS = json.loads((HERE / "labels.json").read_text())
EXPECTED = json.loads((HERE / "expected.json").read_text())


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


class Cluster:
    """One master at a time; changing the dataset sends new models to the same devices."""

    def __init__(self, dataset: str):
        self.lock = threading.Lock()
        self.master: Master | None = None
        self.status: dict[str, dict | None] = dict.fromkeys(DEVICES)
        with np.load(MODELS / "samples-cifar10.npz") as z:
            self.samples, self.labels = z["images"], z["labels"]
        self.select(dataset)
        for name in DEVICES:
            threading.Thread(target=self._watch, args=(name,), daemon=True).start()

    def select(self, dataset: str) -> None:
        manifest = MODELS / DATASETS[dataset]["run"] / "tflite-dynamic" / "manifest.json"
        info = json.loads(manifest.read_text())
        nodes = [{"host": host, "variant": v["name"]}
                 for host, v in zip(DEVICES, info["variants"], strict=False)]
        deployments = load_deployments(manifest, nodes)
        with self.lock:
            if self.master:
                self.master.close()
            self.dataset, self.info = dataset, info
            self.master = Master(deployments, k=2)

    def classify(self, image: np.ndarray | None, sample: int | None, deadline_ms: float) -> dict:
        with self.lock:
            dataset, size, links = self.dataset, self.info["input_size"], self.master.links
            names = LABELS[dataset]
            out = {"dataset": dataset, "devices": {}, "label": None}
            if sample is not None:
                if not DATASETS[dataset]["samples"]:
                    raise ValueError("this dataset has no sample images")
                image = self.samples[sample]
                out["truth"] = names[int(self.labels[sample])]
            if image.size != size * size * 3:
                raise ValueError(f"expected {size} x {size} RGB pixels")
            t0 = time.perf_counter()
            try:
                p = self.master.infer(image.reshape(size, size, 3), deadline_ms)
            except NoAnswer:
                out["latency_ms"] = (time.perf_counter() - t0) * 1000
                return out
        out |= {"label": names[p.label], "confidence": float(p.probs[p.label]),
                "latency_ms": p.latency_ms}
        for link in links:
            if link.key in p.votes:
                vote = p.votes[link.key]
                best = np.argsort(-vote, kind="stable")[:2]
                out["devices"][link.dep.host] = {
                    "ms": p.worker_ms[link.key],
                    "top": [[names[i], float(vote[i])] for i in best]}
        return out

    def state(self) -> dict:
        with self.lock:
            links, dataset, info = self.master.links, self.dataset, self.info
        variants = {v["name"]: v for v in info["variants"]}
        return {
            "dataset": dataset, "input_size": info["input_size"],
            "datasets": {k: v["title"] for k, v in DATASETS.items()},
            "samples": len(self.samples) if DATASETS[dataset]["samples"] else 0,
            "devices": [{
                "name": link.dep.host, "variant": link.dep.variant,
                "online": link.ready.is_set(), "control": self.status[link.dep.host],
                "bytes": variants[link.dep.variant]["bytes"],
                "macs": variants[link.dep.variant]["macs"],
            } for link in links],
        }

    def control(self, name: str, action: str, body: bytes = b"") -> dict:
        request = urllib.request.Request(f"http://{name}:7701/{action}", data=body, method="POST")
        with urllib.request.urlopen(request, timeout=3) as r:
            self.status[name] = json.load(r)
        return self.status[name]

    def _watch(self, name: str) -> None:
        while True:
            try:
                with urllib.request.urlopen(f"http://{name}:7701/", timeout=2) as r:
                    self.status[name] = json.load(r)
            except (OSError, ValueError):
                self.status[name] = None
            time.sleep(1)


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    cluster: Cluster

    def _send(self, body: bytes, kind: str, code: int = 200) -> None:
        self.send_response(code)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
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
                if sample is not None:
                    sample %= len(self.cluster.samples)
                deadline = min(max(float(query.get("deadline", ["200"])[0]), 10), 2000)
                return self._json(self.cluster.classify(
                    np.frombuffer(body, np.uint8), sample, deadline))
            if parts[:2] == ["api", "dataset"] and parts[2] in DATASETS:
                self.cluster.select(parts[2])
                return self._json(self.cluster.state())
            if parts[:2] == ["api", "device"] and parts[2] in DEVICES \
                    and parts[3] in ("start", "stop", "configure"):
                return self._json(self.cluster.control(parts[2], parts[3], body))
        except OSError:
            return self._json({"error": "the container of this device does not answer"}, 502)
        except (IndexError, ValueError) as e:
            return self._json({"error": str(e)}, 400)
        self._json({"error": "not found"}, 404)

    def log_message(self, *_) -> None:
        pass


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s")
    fetch_release()
    Handler.cluster = Cluster("cifar10")
    log.info("open http://localhost:%s", os.environ.get("PUBLIC_PORT", "8090"))
    ThreadingHTTPServer(("0.0.0.0", 8090), Handler).serve_forever()
