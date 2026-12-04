# /// script
# requires-python = ">=3.11"
# dependencies = []
# ///
"""Fetch the pinned audiolabs_v2 release into SCORISTA_DATA."""

import json
import shutil
import stat
import zipfile
import zlib
from collections import Counter
from pathlib import PureWindowsPath

from _common import CHUNK, Asset, fetch_assets, run, write_report

DATASET = "audiolabs_v2"
REPO = "apacha/OMR-Datasets"
TAG = "datasets"
# Locally measured on the pinned release asset. GitHub supplied no digest.
ARCHIVE = Asset(
    "AudioLabs_v2.zip",
    263_569_712,
    "0b5ffff7503baa77027182054c553eabc8734b1fa32dbb708e81e30181933bfa",
    35501139,
)


def crc32(path):
    crc = 0
    with path.open("rb") as stream:
        while chunk := stream.read(CHUNK):
            crc = zlib.crc32(chunk, crc)
    return crc


def unpack(archive, dest):
    dest = dest.resolve()
    special_dos_types = (
        0x08 | stat.FILE_ATTRIBUTE_REPARSE_POINT | stat.FILE_ATTRIBUTE_DEVICE
    )  # Volume label, link or device
    with zipfile.ZipFile(archive) as source:
        for member in source.infolist():
            name = PureWindowsPath(member.filename)
            path = dest / member.filename
            kind = stat.S_IFMT(member.external_attr >> 16)
            expected_kind = stat.S_IFDIR if member.is_dir() else stat.S_IFREG
            # ZIPs made on Windows can omit the Unix file type entirely.
            if (
                name.anchor
                or ".." in name.parts
                or "\\" in member.filename
                or kind not in (0, expected_kind)
                or member.external_attr & special_dos_types
                or not path.resolve().is_relative_to(dest)
            ):
                raise ValueError(f"Unsafe archive entry {member.filename!r}")
            if member.is_dir():
                path.mkdir(parents=True, exist_ok=True)
                continue
            if (
                path.is_file()
                and path.stat().st_size == member.file_size
                and crc32(path) == member.CRC
            ):
                continue
            path.parent.mkdir(parents=True, exist_ok=True)
            pending = path.with_suffix(path.suffix + ".part")
            if pending.is_symlink():
                raise ValueError(f"Unsafe extraction temporary file for {member.filename!r}")
            with source.open(member) as reader, pending.open("wb") as writer:
                shutil.copyfileobj(reader, writer)
            pending.replace(path)


def annotation_inventory(dest):
    coco = json.loads((dest / "coco" / "all_annotations.json").read_bytes())
    images = coco["images"]
    pages = list(dest.glob("*/img/*.png"))
    if Counter(p.name for p in pages) != Counter(i["file_name"] for i in images):
        raise ValueError("Page images differ from the COCO inventory")
    categories = {int(c["id"]): c["name"] for c in coco["categories"]}
    annotations = coco["annotations"]
    boxes = Counter(categories[a["category_id"]] for a in annotations)
    coordinates = Counter((a["image_id"], a["category_id"], tuple(a["bbox"])) for a in annotations)
    unique_boxes = Counter(categories[category] for _, category, _ in coordinates)
    licenses = {int(item["id"]): item["name"] for item in coco["licenses"]}
    return {
        "coco_version": coco["info"]["version"],
        "page_images": len(pages),
        "pages_with_boxes": len({a["image_id"] for a in annotations}),
        "boxes_per_class": dict(boxes),
        "unique_boxes_per_class": dict(unique_boxes),
        "duplicate_boxes": len(annotations) - len(coordinates),
        "pages_with_duplicate_boxes": len(
            {image for (image, _, _), count in coordinates.items() if count > 1}
        ),
        "boxes_total": sum(boxes.values()),
        "coco_licenses": licenses,
        "image_counts_by_license_id": dict(Counter(i["license"] for i in images)),
    }


def fetch(root):
    assets = fetch_assets(root, REPO, TAG, [ARCHIVE])
    unpack(root / ARCHIVE.name, root / "unpacked")
    write_report(root, {"dataset": DATASET, **assets, **annotation_inventory(root / "unpacked")})


def main():
    run(DATASET, fetch)


if __name__ == "__main__":
    main()
