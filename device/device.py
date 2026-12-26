"""One device, emulated or real: the worker of the node image and a control port for the dashboard.

Stopping a device closes its worker, so the requester sees a lost connection. Delay, jitter and
loss are the worker's own emulation settings and take effect with the next image.
"""
import json
import logging
import os
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from variant_parallelism.runtime.worker import Worker

LIMITS = {"delay_ms": 2000.0, "jitter_ms": 2000.0, "drop_rate": 1.0}


class Device:
    def __init__(self, name: str):
        self.name, self.lock, self.worker = name, threading.Lock(), None
        self.settings = dict.fromkeys(LIMITS, 0.0)
        self.start()

    def start(self) -> None:
        with self.lock:
            if self.worker is None:
                self.worker = Worker(port=7700, name=self.name, **self.settings).start()

    def stop(self) -> None:
        with self.lock:
            if self.worker is not None:
                self.worker.close()
                self.worker = None

    def configure(self, values: dict) -> None:
        with self.lock:
            for key, limit in LIMITS.items():
                if key in values:
                    self.settings[key] = min(max(float(values[key]), 0.0), limit)
                    if self.worker is not None:
                        setattr(self.worker, key, self.settings[key])

    def state(self) -> dict:
        return {"running": self.worker is not None, **self.settings}


class Handler(BaseHTTPRequestHandler):
    device: Device

    def _reply(self, code: int = 200) -> None:
        body = json.dumps(self.device.state()).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self) -> None:
        self._reply()

    def do_POST(self) -> None:
        body = self.rfile.read(int(self.headers.get("Content-Length", 0)))
        try:
            if self.path == "/start":
                self.device.start()
            elif self.path == "/stop":
                self.device.stop()
            elif self.path == "/configure":
                self.device.configure(json.loads(body))
            else:
                return self._reply(404)
        except (TypeError, ValueError):
            return self._reply(400)
        self._reply()

    def log_message(self, *_) -> None:
        pass


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s")
    Handler.device = Device(os.environ.get("HOSTNAME", "device"))
    ThreadingHTTPServer(("0.0.0.0", 7701), Handler).serve_forever()
