<p align="center"><a href="https://variantparallelism.github.io"><img src="dashboard/favicon.svg" width="96" alt="Variant Parallelism"></a></p>

<p align="center">
  <a href="https://variantparallelism.github.io"><img src="https://img.shields.io/badge/Project%20page-variantparallelism.github.io-00776a" alt="Project page"></a>
  <a href="https://github.com/VariantParallelism/variant-parallelism"><img src="https://img.shields.io/badge/Code-variant--parallelism-00776a" alt="Code"></a>
  <a href="https://doi.org/10.1109/JIOT.2023.3285877"><img src="https://img.shields.io/badge/VP-IEEE%20Internet%20of%20Things%20Journal%202024-00776a" alt="VP paper"></a>
  <a href="https://doi.org/10.1109/GCWkshps68340.2025.11590858"><img src="https://img.shields.io/badge/VIP-Globecom%202025-00776a" alt="VIP paper"></a>
  <br>
  <a href="https://github.com/VariantParallelism/variant-parallelism/blob/main/ARTIFACT.md"><img src="https://img.shields.io/badge/Artifact-available-1C39BB" alt="Artifact available"></a>
  <a href="https://github.com/VariantParallelism/variant-parallelism/blob/main/ARTIFACT.md"><img src="https://img.shields.io/badge/Artifact-functional-CC3333" alt="Artifact functional"></a>
  <a href="https://github.com/VariantParallelism/variant-parallelism/blob/main/ARTIFACT.md"><img src="https://img.shields.io/badge/VP%20results-reproduced-CA910D" alt="VP results reproduced"></a>
</p>

# Variant Parallelism live demo

> **Variant Parallelism: Lightweight Deep Convolutional Models for Distributed Inference on IoT Devices**<br>
> Navidreza Asadi, Maziar Goudarzi<br>
> IEEE Internet of Things Journal 2024 | [Paper](https://doi.org/10.1109/JIOT.2023.3285877) | [arXiv](https://arxiv.org/abs/2210.08376) | [Project page](https://variantparallelism.github.io)

> **Variant Generation and Diversity Strategies for Enhanced Variant Parallelism in Edge AI**<br>
> Navidreza Asadi, Sagnik Dutta, Wolfgang Kellerer<br>
> IEEE Globecom Workshops 2025 | [Paper](https://doi.org/10.1109/GCWkshps68340.2025.11590858) | [Project page](https://variantparallelism.github.io)

Seven emulated devices classify images, each with its own variant of a neural network, and one more runs the full base
model. Stop or slow down devices and watch speed and accuracy.

![Devices are stopped and predictions continue](docs/demo.gif)

[Video](docs/demo.mp4)

## Start

You need Docker with Compose v2, 2 CPU cores, 1 GB of free memory and 1 GB of disk space.

```bash
git clone --depth 1 https://github.com/VariantParallelism/demo && cd demo
docker compose up
```

Open <http://localhost:8090>. The first start downloads the models, CIFAR-10 samples, and 303 images from
[Food-101](https://huggingface.co/datasets/ethz/food101). `docker compose down -v` removes everything again.

| option | |
|---|---|
| `PORT=9000` | another port |
| `VP_RELEASE=/path` | release files that you already have |

The dashboard tells you when this repository has new commits and shows the command for the update. For this, your browser
asks GitHub once per hour.

The ImageNet task takes your camera or a picture, which stays on your machine.

## Run it on Raspberry Pi and Jetson Nano boards

You need up to seven boards that share a network with your computer, with Docker and a 64-bit system.

On every board:

```bash
git clone --depth 1 https://github.com/VariantParallelism/demo && cd demo
docker run -d --name vp-device --restart unless-stopped \
  --network host -v "$PWD/device:/device:ro" --entrypoint python \
  ghcr.io/variantparallelism/node:latest /device/device.py
```

On your computer, with your boards from the slowest to the fastest:

```bash
export DEVICES=192.168.1.11,192.168.1.12
docker compose up --no-deps dashboard
```

* The last board also runs the base model, unless you set `BASELINE` to another address.
* On a Jetson Nano, Docker has to be 20.10.10 or later. We use its CPU, not the GPU.
* Workers accept anyone who can reach ports 7700 and 7701, so use a trusted network.
* We have tested this with containers, not with physical boards.

## Citation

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

[Apache License 2.0](LICENSE). The font has the [SIL Open Font License](dashboard/fonts/OFL.txt), and the Food-101 photos in
the recording belong to their authors.
