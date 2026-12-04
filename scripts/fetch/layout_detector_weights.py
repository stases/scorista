# /// script
# requires-python = ">=3.11"
# dependencies = []
# ///
"""Fetch the pinned layout_detector_weights release into SCORISTA_DATA."""

import fcntl
import hashlib
import json
import os
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from urllib.request import Request, urlopen

DATASET = "layout_detector_weights"
REPO = "v-dvorak/omr-layout-analysis"
TAG = "ola-v1.0"
FILENAME = "ola-layout-analysis-1.0-2024-10-10.pt"
ASSET_ID = 198243613
# Locally measured on the pinned release asset. GitHub supplied no digest.
PINNED_SHA256 = "01db42a05b1ed12807f9b309ec119403c8a0959f2ed477dca64ba55ce2b385a2"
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
    # Keep the native checkpoint intact. It contains weights and no labelled pages.
    files = [p for p in root.rglob("*") if p.is_file()
             and p not in (root / "FETCH_REPORT.json", root / "SHA256SUMS")]
    report = {
        "dataset": DATASET,
        "page_images": 0,
        "boxes_per_class": {},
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
