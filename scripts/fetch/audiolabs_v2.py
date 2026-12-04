# /// script
# requires-python = ">=3.11"
# dependencies = []
# ///
"""Fetch the pinned audiolabs_v2 release into SCORISTA_DATA."""

import fcntl
import hashlib
import json
import os
import shutil
import zipfile
import zlib
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from urllib.request import Request, urlopen

DATASET = "audiolabs_v2"
REPO = "apacha/OMR-Datasets"
TAG = "datasets"
FILENAME = "AudioLabs_v2.zip"
ASSET_ID = 35501139
# Locally measured on the pinned release asset. GitHub supplied no digest.
PINNED_SHA256 = "0b5ffff7503baa77027182054c553eabc8734b1fa32dbb708e81e30181933bfa"
LIMIT = 10_000_000_000
CHUNK = 1024 * 1024


def asset_url():
    return f"https://github.com/{REPO}/releases/download/{TAG}/{FILENAME}"


def check_size(size):
    if not isinstance(size, int) or size <= 0:
        raise ValueError(f"Unknown or invalid download size: {size!r}")
    if size > LIMIT:
        raise ValueError(f"Download is {size:,} bytes and exceeds the 10 GB limit")


def sha256(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def is_complete(path, size, digest):
    return (path.is_file() and path.stat().st_size == size
            and bool(digest) and sha256(path) == digest)


def download(path, size, digest):
    check_size(size)
    if is_complete(path, size, digest):
        print(f"Verified existing {path.name}")
        return digest
    partial = path.with_suffix(path.suffix + ".part")
    offset = partial.stat().st_size if partial.exists() else 0
    if offset == size and is_complete(partial, size, digest):
        partial.replace(path)
        return digest
    if offset >= size:
        offset = 0
    headers = {"Accept-Encoding": "identity"}
    if offset:
        headers["Range"] = f"bytes={offset}-"
    with urlopen(Request(asset_url(), headers=headers), timeout=90) as response:
        if response.status == 206:
            expected_range = f"bytes {offset}-{size - 1}/{size}"
            if response.headers.get("Content-Range") != expected_range:
                raise ValueError("Unexpected byte range in release asset response")
        elif response.status == 200:
            offset = 0  # Server ignored Range. Replace the partial contents.
        else:
            raise ValueError(f"Unexpected download status {response.status}")
        remaining = size - offset
        length = response.headers.get("Content-Length")
        if length is not None and int(length) != remaining:
            raise ValueError("Response size differs from release metadata")
        with partial.open("ab" if offset else "wb") as target:
            while chunk := response.read(CHUNK):
                if len(chunk) > remaining:
                    raise ValueError("Release asset exceeded advertised size")
                target.write(chunk)
                remaining -= len(chunk)
    if remaining:
        raise ValueError(f"Incomplete download: {remaining} bytes still needed")
    actual = sha256(partial)
    if digest != actual:
        raise ValueError(f"SHA-256 mismatch for {path.name}: {actual}")
    partial.replace(path)
    return actual


def atomic_text(path, value):
    pending = path.with_suffix(path.suffix + ".part")
    pending.write_text(value, encoding="utf-8")
    pending.replace(path)


def crc32(path):
    crc = 0
    with path.open("rb") as stream:
        while chunk := stream.read(CHUNK):
            crc = zlib.crc32(chunk, crc)
    return crc


def unpack(archive, dest):
    with zipfile.ZipFile(archive) as source:
        for member in source.infolist():
            path = dest / member.filename
            if not path.resolve().is_relative_to(dest.resolve()):
                raise ValueError(f"Unsafe archive entry {member.filename!r}")
            if member.is_dir():
                path.mkdir(parents=True, exist_ok=True)
                continue
            if (path.is_file() and path.stat().st_size == member.file_size
                    and crc32(path) == member.CRC):
                continue
            path.parent.mkdir(parents=True, exist_ok=True)
            pending = path.with_suffix(path.suffix + ".part")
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
    licenses = {int(item["id"]): item["name"] for item in coco["licenses"]}
    return {
        "coco_version": coco["info"]["version"],
        "page_images": len(pages),
        "pages_with_boxes": len({a["image_id"] for a in annotations}),
        "boxes_per_class": dict(boxes),
        "boxes_total": sum(boxes.values()),
        "coco_licenses": licenses,
        "image_counts_by_license_id": dict(Counter(i["license"] for i in images)),
    }


def fetch(root):
    metadata = f"https://api.github.com/repos/{REPO}/releases/assets/{ASSET_ID}"
    with urlopen(metadata, timeout=60) as response:
        asset = json.load(response)
    if asset["browser_download_url"] != asset_url():
        raise ValueError("Asset ID no longer matches pinned release")
    size = asset["size"]
    check_size(size)
    published = asset.get("digest")
    if published and not published.startswith("sha256:"):
        raise ValueError(f"Unsupported release checksum: {published}")
    digest = published.removeprefix("sha256:") if published else PINNED_SHA256
    if digest != PINNED_SHA256:
        raise ValueError("Published checksum differs from pinned SHA-256")
    archive = root / FILENAME
    actual = download(archive, size, digest)
    atomic_text(root / "SHA256SUMS", f"{actual}  {FILENAME}\n")
    unpack(archive, root / "unpacked")
    # Inventory all payload files, excluding the two generated bookkeeping files.
    files = [p for p in root.rglob("*") if p.is_file()
             and p not in (root / "FETCH_REPORT.json", root / "SHA256SUMS")]
    report = {
        "dataset": DATASET,
        **annotation_inventory(root / "unpacked"),
        "source_urls": [asset_url(), metadata],
        "release_tag": TAG,
        "release_asset_id": ASSET_ID,
        "date_fetched_utc": datetime.fromtimestamp(archive.stat().st_mtime, timezone.utc).isoformat(),
        "sha256": {FILENAME: actual},
        "published_checksum": published,
        "downloaded_bytes": archive.stat().st_size,
        "bytes_on_disk": sum(p.stat().st_size for p in files),
        "size_scope": "Logical payload bytes, including downloaded asset, excluding SHA256SUMS and FETCH_REPORT.json",
        "file_counts_per_type": dict(sorted(Counter(p.suffix.lower() or "(none)" for p in files).items())),
    }
    atomic_text(root / "FETCH_REPORT.json", json.dumps(report, indent=2) + "\n")
    print(json.dumps(report, indent=2))


def main():
    if not os.environ.get("SCORISTA_DATA"):
        raise SystemExit("Set SCORISTA_DATA to the dataset storage directory")
    # uv's standalone Python may not discover the cluster's system CA bundle.
    if Path("/etc/pki/tls/certs/ca-bundle.crt").is_file():
        os.environ.setdefault("SSL_CERT_FILE", "/etc/pki/tls/certs/ca-bundle.crt")
    root = Path(os.environ["SCORISTA_DATA"]) / DATASET
    root.mkdir(parents=True, exist_ok=True)
    # Lock the directory itself so concurrent jobs cannot share a partial file.
    fd = os.open(root, os.O_RDONLY)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        fetch(root)
    finally:
        os.close(fd)


if __name__ == "__main__":
    main()
