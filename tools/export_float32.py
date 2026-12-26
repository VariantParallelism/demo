"""Export the float32 models of the demo that vp-tflite.tar.gz does not contain.

    docker run --rm -v "$PWD:/work" -w /work --entrypoint python \
        ghcr.io/variantparallelism/artifact tools/export_float32.py RUNS OUT

RUNS holds the unpacked vp-models.tar.gz and vp-imagenet-2023.tar.gz. The base model for CIFAR-10
and the ImageNet variants are our own training. The base model for ImageNet has the MobileNetV2
weights that Keras publishes. OUT is packed as vp-demo-float32.tar.gz.
"""
import json
import sys
from pathlib import Path

import keras
from keras import layers
from variant_parallelism import export, models
from variant_parallelism.aggregate import scale_factors
from variant_parallelism.variants import get_variant

RUNS, OUT = Path(sys.argv[1]), Path(sys.argv[2])


def load(run: str, name: str) -> keras.Model:
    path = RUNS / run / "variants" / f"{name}.keras"
    return export._float32(keras.models.load_model(path, compile=False))


def save(run: str, dataset: str, size: int, classes: int, entries: list[tuple]) -> None:
    out = OUT / run / "tflite-float32"
    out.mkdir(parents=True, exist_ok=True)
    variants = []
    for name, weight, net, full in entries:
        blob = export.to_tflite(full, size, "float32")
        (out / f"{name}.tflite").write_bytes(blob)
        variants.append({"name": name, "file": f"{name}.tflite", "bytes": len(blob),
                         "params": net.count_params(), "macs": models.count_macs(net),
                         "weight": round(float(weight), 6)})
        print(run, name, len(blob), flush=True)
    (out / "manifest.json").write_text(json.dumps({
        "dataset": dataset, "input_size": size, "num_classes": classes, "quant": "float32",
        "variants": variants}, indent=2))


keras.mixed_precision.set_global_policy("float32")
net = load("vp-cifar10-baseline", "mobilenetv2")
save("vp-cifar10-baseline", "cifar10", 32, 10,
     [("mobilenetv2", 1, net, models.deployable(net, get_variant("mobilenetv2"), 32))])

names = [f"vim{i}" for i in range(1, 8)]
entries = []
for name, weight in zip(names, scale_factors([get_variant(n) for n in names]), strict=True):
    net = load("vp-imagenet-2023", name)
    entries.append((name, weight, net, models.deployable(net, get_variant(name), 256)))
save("vp-imagenet-2023", "imagenet", 256, 1000, entries)

net = keras.applications.MobileNetV2(weights="imagenet")
image = keras.Input((256, 256, 3))
x = layers.CenterCrop(224, 224)(layers.Rescaling(1 / 127.5, offset=-1.0)(image))
save("vp-imagenet-baseline", "imagenet", 256, 1000,
     [("mobilenetv2", 1, net, keras.Model(image, net(x, training=False)))])
