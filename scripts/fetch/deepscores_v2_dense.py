# /// script
# requires-python = ">=3.12"
# dependencies = []
# ///
"""Fetch the original dense DeepScoresV2 release and inventory its annotations."""
import fcntl
import hashlib
import json
import os
import re
import shutil
import ssl
import sys
import tarfile
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from datetime import UTC, datetime
from pathlib import Path
from urllib.request import Request, urlopen

DATASET = "deepscores_v2_dense"
RECORD = "https://zenodo.org/records/4012193"
ARCHIVE = "ds2_dense.tar.gz"
# Pinned from the files entry at https://zenodo.org/api/records/4012193.
SIZE = 741_814_529
MD5 = "7237318e381e6e0848ec30eb82decb83"
# Verified against the original dense release.
SHA256 = "b08d7a9d34e62ad4854ddfbabc21a758c4bd2d93ff818457cc64e630602fc64e"
LIMIT = 10_000_000_000
CHUNK = 1024 * 1024
POSITION = re.compile(r"(?:^|;)rel_position:([^;]+)")


def archive_url():
    return f"{RECORD}/files/{ARCHIVE}"


def check_size(total):
    if not 0 < total <= LIMIT:
        raise ValueError(f"Download size {total:,} bytes is unknown or exceeds the 10 GB limit")


def digest(path, algorithm):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, algorithm).hexdigest()


def complete(path):
    return path.is_file() and path.stat().st_size == SIZE and digest(path, "sha256") == SHA256


def check_space(root, needed):
    if shutil.disk_usage(root).free < needed:
        raise ValueError(f"Insufficient space for {needed:,} more bytes")


def fetch(root):
    target = root / ARCHIVE
    if complete(target):
        print("Verified local archive; skipping download", flush=True)
        return target

    part = target.with_suffix(".gz.part")
    if complete(part):
        part.replace(target)
        return target
    offset = part.stat().st_size if part.exists() else 0
    if offset >= SIZE:
        offset = 0
    check_space(root, SIZE - offset)
    print(f"Fetching {archive_url()} from byte {offset:,}", flush=True)
    request = Request(archive_url(), headers={"Range": f"bytes={offset}-"} if offset else {})
    tls = ssl.create_default_context()
    # uv's managed Python may not discover the cluster's system CA bundle.
    system_bundle = Path("/etc/pki/tls/certs/ca-bundle.crt")
    if system_bundle.is_file() and not os.getenv("SSL_CERT_FILE"):
        tls.load_verify_locations(cafile=system_bundle)
    with urlopen(request, timeout=120, context=tls) as response:
        if response.status == 206:
            if response.headers.get("Content-Range") != f"bytes {offset}-{SIZE - 1}/{SIZE}":
                raise ValueError("Unexpected Content-Range for dense archive")
        elif response.status == 200:
            offset = 0  # The server may ignore Range. Replace the partial file in this case.
        else:
            raise ValueError(f"Unexpected download status {response.status}")
        remaining = SIZE - offset
        length = response.headers.get("Content-Length")
        if length is not None:
            length = int(length)
            check_size(length)
            if length != remaining:
                raise ValueError(f"Expected {remaining} bytes, server announced {length}")
        with part.open("ab" if offset else "wb") as stream:
            while chunk := response.read(CHUNK):
                if len(chunk) > remaining:
                    raise ValueError("Response exceeds the pinned archive size")
                stream.write(chunk)
                remaining -= len(chunk)
            stream.flush()
            os.fsync(stream.fileno())
    if not complete(part):
        raise ValueError("Partial archive or SHA-256 mismatch; rerun to recover")
    if digest(part, "md5") != MD5:
        raise ValueError("Downloaded archive does not match the published MD5")
    part.replace(target)
    return target


def unpack(archive, root):
    root = root.resolve()
    files = []
    with tarfile.open(archive, "r|gz") as tar:
        for member in tar:
            rel = Path(member.name)
            path = root / rel
            if rel.is_absolute() or ".." in rel.parts or not path.resolve().is_relative_to(root):
                raise ValueError(f"Unsafe archive path {rel}")
            if member.isdir():
                continue
            if not member.isfile():
                raise ValueError(f"Unexpected archive entry {rel}")
            files.append(path)
            if path.is_file() and path.stat().st_size == member.size:
                continue
            check_space(root, member.size)
            path.parent.mkdir(parents=True, exist_ok=True)
            partial = path.with_name(path.name + ".part")
            with tar.extractfile(member) as src, partial.open("wb") as dest:
                shutil.copyfileobj(src, dest, length=CHUNK)
            partial.replace(path)
    return files


def split_stats(path):
    with path.open("rb") as f:
        data = json.load(f)
    index = data["annotation_sets"].index("deepscores")
    classes = {key: cat["name"] for key, cat in data["categories"].items()
               if cat["annotation_set"] == "deepscores"}
    counts = Counter(annotations=len(data["annotations"]), image_records=len(data["images"]),
                     noteheads=0, with_rel_position=0, noteheads_with_rel_position=0)
    positions = set()
    notehead_positions = set()
    used = set()
    for ann in data["annotations"].values():
        key = str(ann["cat_id"][index])
        used.add(key)
        notehead = classes[key].startswith("notehead")
        counts["noteheads"] += notehead
        if match := POSITION.search(ann["comments"]):
            position = int(match[1])
            counts["with_rel_position"] += 1
            counts["noteheads_with_rel_position"] += notehead
            positions.add(position)
            if notehead:
                notehead_positions.add(position)
    ranges = {name: [min(values), max(values)] if values else []
              for name, values in (("all", positions), ("noteheads", notehead_positions))}
    return dict(counts, rel_position_range=ranges), classes, used


def write_text(path, text):
    if path.exists() and path.read_text() == text:
        return
    part = path.with_name(path.name + ".part")
    part.write_text(text)
    part.replace(path)


def fetch_date(root):
    marker = root / "FETCHED_UTC"
    if marker.is_file():
        return marker.read_text().strip()
    # Preserve the date already recorded for installations predating the marker.
    report = root / "FETCH_REPORT.json"
    if report.exists():
        date = json.loads(report.read_text())["date_fetched_utc"]
    else:
        date = datetime.now(UTC).isoformat()
    write_text(marker, date + "\n")
    return date


def write_inventory(root, archive, date):
    write_text(root / "SHA256SUMS", f"{SHA256}  {ARCHIVE}\n")
    files = unpack(archive, root)
    splits = {}
    classes = {}
    used = set()
    annotations = sorted(p for p in files if p.suffix == ".json")
    if not annotations:
        raise ValueError("Missing annotation JSON")
    with ProcessPoolExecutor(max_workers=2) as pool:
        for path, (stats, declared, observed) in zip(annotations, pool.map(split_stats, annotations)):
            if classes and declared != classes:
                raise ValueError("Inconsistent class map across annotation files")
            classes = declared
            used.update(observed)
            splits[str(path.relative_to(root))] = stats
    payload = [archive, *files]
    apparent_bytes = sum(p.stat().st_size for p in payload)
    report = {
        "dataset": DATASET, "version": "2.0", "source_urls": [RECORD, archive_url()],
        "licence": "CC BY 4.0", "published_md5": MD5, "archive_sha256": SHA256,
        "date_fetched_utc": date,
        "archive_bytes": archive.stat().st_size,
        "size_scope": "archive and extracted regular files",
        "bytes_on_disk": apparent_bytes, "apparent_bytes": apparent_bytes,
        "files_per_type": dict(Counter(".tar.gz" if p == archive else p.suffix for p in payload)),
        "files_per_directory": dict(Counter(str(p.parent.relative_to(root)) for p in files)),
        "deepscores_classes_declared": len(classes), "deepscores_classes_observed": len(used),
        "annotation_files": splits,
    }
    write_text(root / "FETCH_REPORT.json", json.dumps(report, indent=2, sort_keys=True) + "\n")
    print(json.dumps(report, indent=2))


def run(root):
    root = root.resolve()
    root.mkdir(exist_ok=True, parents=True)
    with (root / ".fetch.lock").open("a+b") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        archive = fetch(root)
        date = fetch_date(root)
        write_inventory(root, archive, date)


if __name__ == "__main__":
    if not os.environ.get("SCORISTA_DATA"):
        sys.exit("Set SCORISTA_DATA to the shared dataset directory")
    run(Path(os.environ["SCORISTA_DATA"]) / DATASET)
