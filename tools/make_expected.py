"""Copy the measured accuracy of every combination of variants, and of the baseline, from the main
repository. We did not measure a baseline on ImageNet, so that value is the one Keras publishes.

    python tools/make_expected.py ../variant-parallelism/results
"""
import json
import sys
from pathlib import Path

KERAS_IMAGENET = 71.3    # https://keras.io/api/applications/
RUNS = {"cifar10": "vp-cifar10", "food101": "vp-food101", "imagenet": "vp-imagenet-2023"}
root = Path(sys.argv[1])
out = {}
for name, run in RUNS.items():
    report = json.loads((root / run / "report.json").read_text())
    out[name] = {key: round(value, 2) for key, value in report["subsets"].items()}
    out[name]["mobilenetv2"] = (KERAS_IMAGENET if name == "imagenet"
                                else round(report["baseline"]["top1"], 2))
# Speedup over the baseline on one CPU core, float32. We timed the Food-101 models, and the CIFAR-10
# variants differ from them only in the size of the last layer.
ms = {v["name"]: v["median_ms"] for f in ("bench-food101.json", "bench-food101-baseline.json")
      for v in json.loads((root / f).read_text())["variants"]}
out["speedup"] = {v: round(ms["mobilenetv2"] / t, 1) for v, t in ms.items()}
path = Path(__file__).parent.parent / "controller" / "expected.json"
path.write_text(json.dumps(out, indent=0) + "\n")
print(path)
