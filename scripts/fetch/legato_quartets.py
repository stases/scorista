# /// script
# requires-python = ">=3.12"
# dependencies = ["huggingface-hub>=0.34,<1", "pyarrow>=17,<25", "Pillow>=11,<14"]
# ///
"""Download one pinned LEGATO evaluation set and unpack its page-level pairs."""
import fcntl
import hashlib
import io
import json
import os
import shutil
import xml.etree.ElementTree as ET
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import quote

NAME = "legato_quartets"
REPO = "guang-yang/OpenScore-StringQuartets"
REVISION = "c5b16c487329bb5af9236b723d8a2a00389a3512"
PAGE = "https://huggingface.co/datasets/" + REPO
GATE_PAGES = ("https://huggingface.co/datasets/guang-yang/OpenScore-StringQuartets",
              "https://huggingface.co/datasets/guang-yang/OpenScore-Lieder")
LIMIT = 10_000_000_000
RESERVE = 20_000_000_000


def file_url(filename):
    path = Path(filename)
    if path.is_absolute() or ".." in path.parts or path.suffix != ".parquet":
        raise ValueError(f"Invalid Parquet shard name {filename!r}")
    return f"{PAGE}/resolve/{REVISION}/{quote(filename)}"


def check_size(sizes):
    if not sizes or any(s is None or s <= 0 for s in sizes):
        raise ValueError("Missing or invalid Parquet shard sizes")
    if sum(sizes) > LIMIT:
        raise ValueError(f"Download is {sum(sizes):,} bytes and exceeds 10 GB")


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def complete(path, size, expected):
    return path.is_file() and path.stat().st_size == size and digest(path) == expected


def write_bytes(path, data):
    if path.is_file() and path.read_bytes() == data:
        return
    tmp = path.with_name(path.name + ".part")
    tmp.write_bytes(data)
    tmp.replace(path)


def write_json(path, data):
    write_bytes(path, (json.dumps(data, indent=2, sort_keys=True) + "\n").encode())


def payload_sizes(payload):
    logical = allocated = 0
    for path in payload:
        # Newly written files may still report zero allocated blocks on NFS.
        with path.open("rb") as stream:
            os.fsync(stream.fileno())
            stat = os.fstat(stream.fileno())
        allocated += stat.st_blocks * 512
        logical += stat.st_size
    return {"bytes_on_disk": allocated, "payload_file_bytes": logical}


def unpack(shards, root):
    import pyarrow.parquet as pq
    from PIL import Image

    pages = root / "pages"
    pages.mkdir(exist_ok=True)
    records = []
    schema = {}
    counts = Counter()
    for path in shards:
        parquet = pq.ParquetFile(path)
        schema[path.relative_to(root).as_posix()] = {f.name: str(f.type) for f in parquet.schema_arrow}
        shard_row = 0
        for batch in parquet.iter_batches(batch_size=1, columns=["filename", "image_imslp", "image_mscore", "musicxml"]):
            row = batch.to_pylist()[0]
            folder = pages / f"{len(records):06d}"
            folder.mkdir(exist_ok=True)
            record = {"filename": row["filename"], "shard": path.relative_to(root).as_posix(), "row": shard_row}
            xml = row["musicxml"].encode("utf-8")
            ET.fromstring(xml)
            write_bytes(folder / "score.musicxml", xml)
            record["musicxml"] = (folder / "score.musicxml").relative_to(root).as_posix()
            counts[".musicxml"] += 1
            for key in ("image_imslp", "image_mscore"):
                data = row[key]["bytes"]
                with Image.open(io.BytesIO(data)) as img:
                    suffix = img.format.lower()
                    img.verify()
                image = folder / f"{key}.{suffix}"
                write_bytes(image, data)
                record[key] = image.relative_to(root).as_posix()
                counts[image.suffix] += 1
            records.append(record)
            shard_row += 1
    write_bytes(root / "pages.jsonl", "".join(json.dumps(r) + "\n" for r in records).encode())
    counts.update({".jsonl": 1, ".parquet": len(shards)})
    return {"schema": schema, "page_count": len(records), "file_counts_by_type": dict(counts),
            "pairing": "One Parquet row holds filename, both images and page MusicXML. pages.jsonl links their extracted paths."}


def gated_message(status):
    return (f"HTTP {status}: Hugging Face denied file access for {REPO}. "
            "The account owner can review the access conditions at " + " and ".join(GATE_PAGES))


def fetch(root):
    # Hub reads its usual login. HTTP transport resumes local_dir's incomplete downloads.
    os.environ["HF_HUB_DISABLE_XET"] = "1"
    os.environ["HF_HUB_DISABLE_TELEMETRY"] = "1"
    os.environ["HF_DEBUG"] = "0"
    from huggingface_hub import HfApi, get_hf_file_metadata, hf_hub_download
    from huggingface_hub.errors import HfHubHTTPError

    report = {"revision": REVISION, "dataset_page": PAGE, "source_urls": [PAGE]}
    try:
        info = HfApi().dataset_info(REPO, revision=REVISION, files_metadata=True)
        shards = sorted((s for s in info.siblings if s.rfilename.endswith(".parquet")), key=lambda s: s.rfilename)
        check_size([s.size for s in shards])
        report.update({"source_urls": [file_url(s.rfilename) for s in shards],
                       "published_sha256": {s.rfilename: s.lfs.sha256 for s in shards},
                       "license_from_card": info.card_data.license})
        archives = root / "archives"
        paths = [archives / s.rfilename for s in shards]
        missing = [(s, p) for s, p in zip(shards, paths) if not complete(p, s.size, s.lfs.sha256)]
        # Probe access before reserving space or creating any Hub cache files.
        for s, path in missing:
            get_hf_file_metadata(file_url(s.rfilename))
        installed = sum(p.stat().st_size for p in root.rglob("*") if p.is_file())
        estimated_growth = max(0, 4 * sum(s.size for s in shards) - installed)
        if shutil.disk_usage(root).free - estimated_growth < RESERVE:
            raise ValueError("Insufficient free space to retain the 20 GB reserve")
        for s, path in missing:
            hf_hub_download(REPO, s.rfilename, repo_type="dataset", revision=REVISION,
                            local_dir=archives, force_download=path.exists())
            if not complete(path, s.size, s.lfs.sha256):
                raise ValueError(f"Checksum or size mismatch for {s.rfilename}")
    except HfHubHTTPError as exc:
        status = exc.response.status_code if exc.response is not None else None
        if status in (401, 403):
            message = gated_message(status)
            present = [p for p in (root / "archives").glob("**/*.parquet") if p.is_file()]
            report.update({"status": "access_denied", "http_status": status, "message": message,
                           "date_fetched_utc": None, "attempted_utc": datetime.now(timezone.utc).isoformat(),
                           "bytes_on_disk": sum(p.stat().st_blocks * 512 for p in present),
                           "file_counts_by_type": {".parquet": len(present)},
                           "size_and_count_scope": "finalized Parquet files"})
            write_json(root / "FETCH_REPORT.json", report)
            raise SystemExit(message) from None
        raise SystemExit(f"Hugging Face request failed (HTTP {status}) for {PAGE}") from None

    sums = "".join(f"{s.lfs.sha256}  {p.relative_to(root).as_posix()}\n" for s, p in zip(shards, paths))
    write_bytes(root / "SHA256SUMS", sums.encode())
    report.update(unpack(paths, root))
    payload = paths + [root / "pages.jsonl"] + [p for p in (root / "pages").rglob("*") if p.is_file()]
    report.update(payload_sizes(payload))
    report.update({"status": "complete",
                   "size_and_count_scope": "shards, pages and pages.jsonl, excluding fetch bookkeeping",
                   "date_fetched_utc": datetime.fromtimestamp(max(p.stat().st_mtime for p in paths), timezone.utc).isoformat()})
    write_json(root / "FETCH_REPORT.json", report)
    print(f"Verified {report['page_count']} page pairs from {PAGE} at {REVISION}")


if __name__ == "__main__":
    root = Path(os.environ["SCORISTA_DATA"]).resolve() / NAME
    root.mkdir(exist_ok=True, parents=True)
    lock = os.open(root, os.O_RDONLY)
    fcntl.flock(lock, fcntl.LOCK_EX)
    fetch(root)
