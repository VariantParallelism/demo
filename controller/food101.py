"""Fetches single Food-101 test images from the public dataset, without the 5 GB archive.

The images are not ours, so neither this repository nor its release contains them. The file
`food101.json` lists where 303 images (three per class) lie inside the Parquet files on Hugging
Face, together with their SHA-256. `tools/make_food101_index.py` wrote it.

Parquet stores the images in Snappy blocks of 64 KiB that can be unpacked one by one. We request
the few blocks around an image and cut the JPEG file out of them.
"""
import hashlib
import json
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

INDEX = json.loads((Path(__file__).parent / "food101.json").read_text())


def unpack(data: bytes) -> bytes:
    """Decode Snappy elements, without the length that starts a whole stream."""
    out, i = bytearray(), 0
    while i < len(data):
        tag = data[i]
        i += 1
        kind, size = tag & 3, tag >> 2
        if kind == 0:                                  # literal bytes
            if size >= 60:
                extra = size - 59
                size = int.from_bytes(data[i:i + extra], "little")
                i += extra
            out += data[i:i + size + 1]
            i += size + 1
            continue
        if kind == 1:                                  # copy of earlier output
            size, back = (size & 7) + 4, (tag >> 5) << 8 | data[i]
            i += 1
        else:
            width = 2 if kind == 2 else 4
            size, back = size + 1, int.from_bytes(data[i:i + width], "little")
            i += width
        if not 0 < back <= len(out):
            raise ValueError("damaged data")
        for _ in range(size):
            out.append(out[-back])
    return bytes(out)


def fetch(entry: dict) -> bytes:
    request = urllib.request.Request(
        INDEX["url"].format(part=entry["part"]),
        headers={"Range": f"bytes={entry['start']}-{entry['end'] - 1}"})
    with urllib.request.urlopen(request, timeout=30) as r:
        if r.status != 206:
            raise OSError("the server ignored the requested range")
        data = r.read()
    image = unpack(data)[entry["skip"]:entry["skip"] + entry["size"]]
    if hashlib.sha256(image).hexdigest() != entry["sha256"]:
        raise ValueError("wrong checksum")
    return image


def download(folder: Path) -> None:
    """Save the images as 0.jpg, 1.jpg, ... and skip those that are already there."""
    folder.mkdir(parents=True, exist_ok=True)

    def one(item) -> None:
        i, entry = item
        path = folder / f"{i}.jpg"
        if path.exists():
            return
        for attempt in range(3):
            try:
                data = fetch(entry)
                break
            except (OSError, ValueError):
                if attempt == 2:
                    raise
        part = path.with_suffix(".part")
        part.write_bytes(data)
        part.replace(path)

    with ThreadPoolExecutor(8) as pool:
        list(pool.map(one, enumerate(INDEX["images"])))
