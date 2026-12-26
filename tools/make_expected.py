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
path = Path(__file__).parent.parent / "controller" / "expected.json"
path.write_text(json.dumps(out, indent=0) + "\n")
print(path)
