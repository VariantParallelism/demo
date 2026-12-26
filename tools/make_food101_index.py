"""Write controller/food101.json, the position of 303 Food-101 test images on Hugging Face.

    pip install pyarrow requests && python tools/make_food101_index.py

Takes images 0, 83 and 166 of the 250 test images of every class, so nothing is picked by hand.
Reads about 1.3 GB and stores no images.
"""
import hashlib
import io
import json
import random
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pyarrow.parquet as pq
import requests

REVISION = "83488de741c1bd1ce27aa6a2b33e19c7bdf92ca9"
URL = ("https://huggingface.co/datasets/ethz/food101/resolve/" + REVISION +
       "/data/validation-0000{part}-of-00003.parquet")
BLOCK = 65536


def read(part: int, start: int, size: int) -> bytes:
    for _ in range(4):
        r = requests.get(URL.format(part=part), timeout=120,
                         headers={"Range": f"bytes={start}-{start + size - 1}"})
        if r.status_code == 206 and len(r.content) == size:
            return r.content
    raise OSError(f"part {part}: HTTP {r.status_code}")


class Remote(io.RawIOBase):
    def __init__(self, part: int):
        self.part, self.pos = part, 0
        r = requests.head(URL.format(part=part), allow_redirects=True, timeout=60)
        self.size = int(r.headers["content-length"])

    def seekable(self): return True
    def readable(self): return True
    def tell(self): return self.pos

    def seek(self, offset, whence=0):
        self.pos = offset + (0, self.pos, self.size)[whence]
        return self.pos

    def readinto(self, buffer):
        size = min(len(buffer), self.size - self.pos)
        if size:
            buffer[:size] = read(self.part, self.pos, size)
        self.pos += size
        return size


def varint(data: bytes, i: int) -> tuple[int, int]:
    value = shift = 0
    while True:
        value |= (data[i] & 127) << shift
        shift, i = shift + 7, i + 1
        if data[i - 1] < 128:
            return value, i


def page(data: bytes) -> tuple[int, int]:
    """Start and compressed size of the first page. Its header is Thrift, compact protocol."""
    i, field, sizes, depth = 0, 0, {}, 0
    while True:
        head = data[i]
        i += 1
        if head == 0:
            if depth == 0:
                return i, sizes[3] >> 1                # zigzag
            depth -= 1
            continue
        kind = head & 15
        field += head >> 4
        if kind in (4, 5, 6):
            value, i = varint(data, i)
            if depth == 0:
                sizes[field] = value
        elif kind == 12:
            depth, field = depth + 1, 0
        elif kind not in (1, 2):
            raise ValueError(f"unexpected field type {kind}")


def blocks(data: bytes, start: int, end: int) -> list[int]:
    """Position of every 64 KiB block in the compressed page."""
    _, i = varint(data, start)
    out, marks = 0, []
    while i < end:
        if out % BLOCK == 0:
            marks.append(i)
        tag = data[i]
        kind, size = tag & 3, tag >> 2
        i += 1
        if kind == 0:
            if size >= 60:
                extra = size - 59
                size = int.from_bytes(data[i:i + extra], "little")
                i += extra
            i, out = i + size + 1, out + size + 1
        elif kind == 1:
            i, out = i + 1, out + (size & 7) + 4
        else:
            i, out = i + (2 if kind == 2 else 4), out + size + 1
    if len(marks) != -(-out // BLOCK):
        raise ValueError("a Snappy element crosses a block border")
    return [*marks, end]


def main() -> None:
    files = [pq.ParquetFile(Remote(part)) for part in range(3)]
    classes = defaultdict(list)
    for part, file in enumerate(files):
        labels = file.read(columns=["label"]).column("label").to_pylist()
        for row, label in enumerate(labels):
            classes[label].append((part, row))
    groups = defaultdict(list)
    for n in (0, 83, 166):
        for label in sorted(classes):
            part, row = classes[label][n]
            groups[part, row // 100].append((n, label, row % 100))

    def locate(item) -> list[tuple]:
        (part, group), wanted = item
        column = files[part].metadata.row_group(group).column(0)
        first = column.dictionary_page_offset
        data = read(part, first, column.total_compressed_size)
        start, size = page(data)
        marks = blocks(data, start, start + size)
        sizes, plain = [], unpack(data[marks[0]:marks[-1]])
        pos = 0
        while pos < len(plain):                        # PLAIN: length, bytes, length, bytes
            n = int.from_bytes(plain[pos:pos + 4], "little")
            sizes.append((pos + 4, n))
            pos += 4 + n
        if len(sizes) != 100 and group != files[part].metadata.num_row_groups - 1:
            raise ValueError("repeated images, rows and dictionary entries differ")
        found = []
        for n, label, row in wanted:
            at, length = sizes[row]
            a, b = at // BLOCK, (at + length - 1) // BLOCK + 1
            found.append((n, label, {
                "label": label, "part": part, "start": first + marks[a], "end": first + marks[b],
                "skip": at - a * BLOCK, "size": length,
                "sha256": hashlib.sha256(plain[at:at + length]).hexdigest()}))
        return found

    with ThreadPoolExecutor(6) as pool:
        found = [x for part in pool.map(locate, groups.items()) for x in part]
    entries = [e for _, _, e in sorted(found, key=lambda x: x[:2])]
    random.Random(0).shuffle(entries)
    path = Path(__file__).parent.parent / "controller" / "food101.json"
    path.write_text(json.dumps({"url": URL, "images": entries}, indent=0) + "\n")
    print(path, len(entries), f"{sum(e['end'] - e['start'] for e in entries) / 1e6:.0f} MB")


if __name__ == "__main__":
    import sys

    path = Path(__file__).parent.parent / "controller"
    if not (path / "food101.json").exists():           # food101.py reads it when imported
        (path / "food101.json").write_text('{"url": "", "images": []}')
    sys.path.insert(0, str(path))
    from food101 import unpack
    main()
