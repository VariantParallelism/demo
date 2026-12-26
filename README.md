<p align="center">
  <a href="https://variantparallelism.github.io"><img src="https://img.shields.io/badge/Project%20page-variantparallelism.github.io-00776a" alt="Project page"></a>
  <a href="https://doi.org/10.1109/JIOT.2023.3285877"><img src="https://img.shields.io/badge/VP-IEEE%20Internet%20of%20Things%20Journal%202024-00776a" alt="VP paper"></a>
  <a href="https://doi.org/10.1109/GCWkshps68340.2025.11590858"><img src="https://img.shields.io/badge/VIP-Globecom%202025-00776a" alt="VIP paper"></a>
  <a href="https://github.com/VariantParallelism/variant-parallelism"><img src="https://img.shields.io/badge/Code-variant--parallelism-00776a" alt="Code"></a>
</p>

# Variant Parallelism live demo

Seven emulated devices classify the same image, each with its own variant of a neural network. One more device
runs the full base model for comparison. The dashboard shows the top k classes of each device, the combined
prediction, the speedup, and the accuracy. Stop, slow down or restart devices, and see how speed and accuracy
change while the answers continue.

![Devices are stopped and the group gets faster while predictions continue](docs/demo.gif)

The whole recording: [docs/demo.mp4](docs/demo.mp4)

## Start

Minimum requirements:

* Docker with Compose v2, on x86_64 or arm64
* 2 CPU cores, 1 GB of free memory, 1 GB of disk space
* an internet connection for the first start
* no GPU

```bash
git clone https://github.com/VariantParallelism/demo && cd demo
docker compose up
```

Then open <http://localhost:8090>. The first start downloads the exported models (119 MB) and
500 CIFAR-10 test images (1.5 MB) from the release of
[variant-parallelism](https://github.com/VariantParallelism/variant-parallelism), and 303 Food-101 test images
(33 MB) from the [public dataset](https://huggingface.co/datasets/ethz/food101) on Hugging Face. It checks the
SHA-256 of everything. The Food-101 images are not ours and are not part of this repository. If they cannot be
downloaded, the demo starts with CIFAR-10.
`docker compose down -v` removes everything again. Use `PORT=9000 docker compose up` for another port. If you
already have the release files, `VP_RELEASE=/path/to/release docker compose up` reads them from there.

## What to try

| task | devices | images |
|---|---|---|
| Food-101 (default) | 7 | 303 labelled test images, three per class |
| CIFAR-10 | 5 | 500 labelled test images |
| ImageNet | 7 | your camera or a picture |

* **Stop the largest variants** first. The slowest device sets the speed, so the speedup grows and the accuracy
  drops a little.
* **Stop the base model.** It has no other device to help out, so it gives no answer.
* **Stop** closes the worker, and the requester sees a lost connection. **Restart** brings it back, and the
  requester sends its model again.
* **Delay** makes a device slower. Beyond the deadline, its answer is left out.
* **Loss** drops answers at random. The requester then waits until the deadline.
* `docker compose kill device-3` takes a whole container away.

Pictures stay on your machine. Browsers allow the camera on `localhost` only, unless you add HTTPS.

## How it works

| folder | content |
|---|---|
| `device/` | the worker from `variant-parallelism`, with a control port for the dashboard |
| `controller/` | web server around `Requester` from `variant-parallelism`, plus class names and measured accuracies |
| `dashboard/` | static page |
| `tools/make_expected.py` | copies the measured accuracies from the results of the main repository |
| `tools/make_food101_index.py` | finds the positions of the Food-101 test images in the public dataset |
| `tools/export_float32.py` | exports the models that the release of the main repository does not contain |

All containers use the image `ghcr.io/variantparallelism/node`. Protocol, compression and aggregation come from
it; nothing of them is reimplemented here.

The base model is MobileNetV2. For ImageNet we use the weights that
[Keras](https://keras.io/api/applications/) publishes, and the accuracy given there. All models use float32, as in
our benchmark. The speedup compares the median time to the answer of the variants and of the base model, for the
latest 20 images on your machine. The two take turns in going first, so that neither profits from a processor that
the other one has woken up.

The devices are containers on a single machine. Latencies therefore describe that machine, not an edge device. To
use real devices, see
[docs/devices.md](https://github.com/VariantParallelism/variant-parallelism/blob/main/docs/devices.md).

## Citation

Navidreza Asadi and Maziar Goudarzi wrote the VP paper, and Navidreza Asadi, Sagnik Dutta and Wolfgang
Kellerer the VIP paper.

```bibtex
@article{asadi2024variant,
  author  = {Asadi, Navidreza and Goudarzi, Maziar},
  title   = {Variant Parallelism: Lightweight Deep Convolutional Models for Distributed Inference on {IoT} Devices},
  journal = {IEEE Internet of Things Journal},
  volume  = {11}, number = {1}, pages = {345--352}, year = {2024},
  doi     = {10.1109/JIOT.2023.3285877}
}
@inproceedings{asadi2025vip,
  author    = {Asadi, Navidreza and Dutta, Sagnik and Kellerer, Wolfgang},
  title     = {Variant Generation and Diversity Strategies for Enhanced Variant Parallelism in Edge {AI}},
  booktitle = {2025 IEEE Globecom Workshops (GC Wkshps)},
  pages     = {2277--2283}, year = {2025},
  doi       = {10.1109/GCWkshps68340.2025.11590858}
}
```

## Licence

[Apache License 2.0](LICENSE). The font CMU Sans Serif has the
[SIL Open Font License](dashboard/fonts/OFL.txt).
