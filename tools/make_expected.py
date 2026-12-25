"""Copy the measured accuracy of every combination of variants from the main repository.

    python tools/make_expected.py ../variant-parallelism/results
"""
import json
import sys
from pathlib import Path

RUNS = {"cifar10": "vp-cifar10", "food101": "vp-food101", "imagenet": "vp-imagenet-2023"}
root = Path(sys.argv[1])
out = {}
for name, run in RUNS.items():
    subsets = json.loads((root / run / "report.json").read_text())["subsets"]
    out[name] = {key: round(value, 2) for key, value in subsets.items()}
path = Path(__file__).parent.parent / "controller" / "expected.json"
path.write_text(json.dumps(out, indent=0) + "\n")
print(path)
