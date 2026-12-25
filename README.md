<p align="center">
  <a href="https://variantparallelism.github.io"><img src="https://img.shields.io/badge/Project%20page-variantparallelism.github.io-00776a" alt="Project page"></a>
  <a href="https://github.com/VariantParallelism/variant-parallelism"><img src="https://img.shields.io/badge/Code-variant--parallelism-00776a" alt="Code"></a>
</p>

# Variant Parallelism live demo

Seven emulated devices classify the same image, each with its own variant of a neural network. The dashboard
shows the top two classes of each device and the combined prediction. Stop, slow down or restart devices, and
see that answers continue and how the accuracy changes.

![A device is slowed down and others are stopped while predictions continue](docs/demo.gif)

The whole recording: [docs/demo.mp4](docs/demo.mp4)

## Start

Needs Docker with Compose, on x86_64 or arm64. A GPU is not needed.

```bash
git clone https://github.com/VariantParallelism/demo && cd demo
docker compose up
```

Then open <http://localhost:8090>. The first start downloads the exported models (57 MB) and 500 CIFAR-10 test
images (1.5 MB) from the release of
[variant-parallelism](https://github.com/VariantParallelism/variant-parallelism) and checks their SHA-256.
`docker compose down -v` removes everything again. Use `PORT=9000 docker compose up` for another port. If you
already have the release files, `VP_RELEASE=/path/to/release docker compose up` reads them from there.

## What to try

| images | devices | |
|---|---|---|
| CIFAR-10, labelled test images | 5 | running accuracy, next to the one measured on the full test set |
| Food-101, camera or picture | 7 | show it a dish |
| ImageNet, camera or picture | 7 | show it an object |

* **Stop** closes the worker, and the master sees a lost connection. **Restart** brings it back, and the
  master sends its model again.
* **Delay** makes a device slower. Beyond the deadline, its answer is left out.
* **Loss** drops answers at random. The master then waits until the deadline.
* `docker compose kill device-3` takes a whole container away.

Pictures stay on your computer. Browsers allow the camera on `localhost` only, unless you add HTTPS.

## How it works

| folder | content |
|---|---|
| `device/` | the worker from `variant-parallelism`, with a control port for the dashboard |
| `controller/` | web server around `Master` from `variant-parallelism`, plus class names and measured accuracies |
| `dashboard/` | static page |
| `tools/make_expected.py` | copies the measured accuracies from the results of the main repository |

All containers use the image `ghcr.io/variantparallelism/node`. Protocol, compression and aggregation come from
it; nothing of them is reimplemented here.

The devices are containers on one computer. Latencies therefore describe that computer, not an edge device. To
use real devices, see
[docs/devices.md](https://github.com/VariantParallelism/variant-parallelism/blob/main/docs/devices.md).

## Licence

[Apache License 2.0](LICENSE). The font CMU Sans Serif has the
[SIL Open Font License](dashboard/fonts/OFL.txt).
