"""Export the CIFAR-10 and ImageNet baselines that vp-tflite.tar.gz does not contain.

    docker run --rm -v "$PWD:/work" -w /work --entrypoint python \
        ghcr.io/variantparallelism/artifact tools/export_baselines.py RUNS OUT

RUNS holds the unpacked vp-models.tar.gz. The CIFAR-10 baseline is our own training. For ImageNet we
convert the MobileNetV2 weights that Keras publishes. OUT is packed as vp-baselines-tflite.tar.gz.
"""
import json
import sys
from pathlib import Path

import keras
from keras import layers
from variant_parallelism import export, models
from variant_parallelism.variants import get_variant


def save(run: str, dataset: str, size: int, classes: int, net, full) -> None:
    out = Path(sys.argv[2]) / run / "tflite-dynamic"
    out.mkdir(parents=True, exist_ok=True)
    blob = export.to_tflite(full, size, "dynamic")
    (out / "mobilenetv2.tflite").write_bytes(blob)
    (out / "manifest.json").write_text(json.dumps({
        "dataset": dataset, "input_size": size, "num_classes": classes, "quant": "dynamic",
        "variants": [{"name": "mobilenetv2", "file": "mobilenetv2.tflite", "bytes": len(blob),
                      "params": net.count_params(), "macs": models.count_macs(net), "weight": 1.0}],
    }, indent=2))
    print(run, len(blob))


keras.mixed_precision.set_global_policy("float32")
path = Path(sys.argv[1]) / "vp-cifar10-baseline" / "variants" / "mobilenetv2.keras"
net = export._float32(keras.models.load_model(path, compile=False))
save("vp-cifar10-baseline", "cifar10", 32, 10, net,
     models.deployable(net, get_variant("mobilenetv2"), 32))

net = keras.applications.MobileNetV2(weights="imagenet")
image = keras.Input((256, 256, 3))
x = layers.CenterCrop(224, 224)(layers.Rescaling(1 / 127.5, offset=-1.0)(image))
save("vp-imagenet-baseline", "imagenet", 256, 1000, net, keras.Model(image, net(x, training=False)))
