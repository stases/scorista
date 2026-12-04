"""Fetch and unpack the pinned page-level LEGATO evaluation sets."""

import io
import json
import os
import re
import shutil
import xml.etree.ElementTree as ET
from collections import Counter
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import quote

from _common import digest, fetch_date, run, write_bytes, write_json

SHARD = "data/train-00000-of-00001.parquet"


@dataclass(frozen=True)
class Dataset:
    repo: str
    revision: str
    size: int
    sha256: str
    index_works: bool = False

    @property
    def page(self):
        return "https://huggingface.co/datasets/" + self.repo

    def file_url(self, filename):
        path = Path(filename)
        if path.is_absolute() or ".." in path.parts or path.suffix != ".parquet":
            raise ValueError(f"Invalid Parquet shard name {filename!r}")
        return f"{self.page}/resolve/{self.revision}/{quote(filename)}"


DATASETS = {
    "legato_quartets": Dataset(
        "guang-yang/OpenScore-StringQuartets",
        "c5b16c487329bb5af9236b723d8a2a00389a3512",
        245_568_520,
        "fa4aca6dfd5e2058efc464ea72c6ebd3b38b28a5a92b6e88b81670cc159e209c",
        index_works=True,
    ),
    "legato_lieder": Dataset(
        "guang-yang/OpenScore-Lieder",
        "23aeec1819f459e22fc27e1950b19a8e5187fc33",
        36_556_934,
        "1fd1bbcbc28065d5cba779a4f163fdfe1f9884614a270f7086dc5250f572b398",
    ),
}


def complete(path, size, expected):
    return path.is_file() and path.stat().st_size == size and digest(path) == expected


def unpack(shards, root, *, index_works):
    import pyarrow.parquet as pq
    from PIL import Image

    pages = root / "pages"
    pages.mkdir(exist_ok=True)
    records = []
    schema = {}
    counts = Counter()
    for path in shards:
        parquet = pq.ParquetFile(path)
        schema[path.relative_to(root).as_posix()] = {
            f.name: str(f.type) for f in parquet.schema_arrow
        }
        columns = ["filename", "image_imslp", "image_mscore", "musicxml"]
        for shard_row, batch in enumerate(parquet.iter_batches(batch_size=1, columns=columns)):
            row = batch.to_pylist()[0]
            folder = pages / f"{len(records):06d}"
            folder.mkdir(exist_ok=True)
            record = {
                "filename": row["filename"],
                "shard": path.relative_to(root).as_posix(),
                "row": shard_row,
            }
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
    write_bytes(root / "pages.jsonl", "".join(json.dumps(r) + "\n" for r in records).encode())
    if index_works:
        rows = ["filename\timslp_file_id\twork\n"]
        for record in records:
            name = record["filename"]
            match = re.fullmatch(r"(IMSLP\d+)[-_](.+) (\d+)", name)
            if not match:
                raise ValueError(f"Unknown quartet page filename {name!r}")
            imslp, work, _ = match.groups()
            rows.append(f"{name}\t{imslp}\t{work}\n")
        write_bytes(root / "works.tsv", "".join(rows).encode())
        counts[".tsv"] += 1
    counts.update({".jsonl": 1, ".parquet": len(shards)})
    return {
        "schema": schema,
        "page_count": len(records),
        "file_counts_by_type": dict(counts),
        "pairing": (
            "One Parquet row holds filename, both images and page MusicXML. "
            "pages.jsonl links their extracted paths."
        ),
    }


def gated_message(dataset, status):
    pages = " and ".join(d.page for d in DATASETS.values())
    return (
        f"HTTP {status}: Hugging Face denied file access for {dataset.repo}. "
        f"The account owner can review the access conditions at {pages}"
    )


def download(dataset, archives):
    os.environ["HF_HUB_DISABLE_XET"] = "1"
    os.environ["HF_HUB_DISABLE_TELEMETRY"] = "1"
    os.environ["HF_DEBUG"] = "0"
    from huggingface_hub import HfApi, hf_hub_download
    from requests.exceptions import RequestException

    try:
        info = HfApi().dataset_info(
            dataset.repo, revision=dataset.revision, files_metadata=True, timeout=15
        )
    except RequestException:
        info = None
    if info is not None:
        shard = next((s for s in info.siblings if s.rfilename == SHARD), None)
        if (
            shard is None
            or shard.size != dataset.size
            or (shard.lfs and shard.lfs.sha256 != dataset.sha256)
        ):
            raise ValueError(f"Hub metadata disagrees with pin for {SHARD}")
    hf_hub_download(
        dataset.repo,
        SHARD,
        repo_type="dataset",
        revision=dataset.revision,
        local_dir=archives,
        force_download=(archives / SHARD).exists(),
    )


def fetch(dataset, root):
    archives = root / "archives"
    archive = archives / SHARD
    missing = not complete(archive, dataset.size, dataset.sha256)
    report = {
        "revision": dataset.revision,
        "dataset_page": dataset.page,
        "source_urls": [dataset.file_url(SHARD)],
        "published_sha256": {SHARD: dataset.sha256},
        "license_from_card": "cc-by-4.0",
    }
    if missing:
        installed = sum(p.stat().st_size for p in root.rglob("*") if p.is_file())
        if shutil.disk_usage(root).free < max(0, 4 * dataset.size - installed):
            raise ValueError("Insufficient free space for the shard and extracted pages")
        from huggingface_hub.errors import HfHubHTTPError

        try:
            download(dataset, archives)
        except HfHubHTTPError as exc:
            status = exc.response.status_code if exc.response is not None else None
            if status in (401, 403):
                message = gated_message(dataset, status)
                report.update(
                    {
                        "status": "access_denied",
                        "http_status": status,
                        "message": message,
                        "date_fetched_utc": fetch_date(root),
                        "attempted_utc": datetime.now(UTC).isoformat(),
                        "bytes_on_disk": archive.stat().st_size if archive.is_file() else 0,
                        "file_counts_by_type": {".parquet": int(archive.is_file())},
                        "size_and_count_scope": "finalized Parquet files",
                    }
                )
                write_json(root / "FETCH_REPORT.json", report)
                raise SystemExit(message) from None
            raise SystemExit(
                f"Hugging Face request failed (HTTP {status}) for {dataset.page}"
            ) from None
        if not complete(archive, dataset.size, dataset.sha256):
            raise ValueError(f"Checksum or size mismatch for {SHARD}")
    else:
        print("Verified local Parquet shard. No download needed.", flush=True)
    date = fetch_date(root, downloaded=missing)
    write_bytes(
        root / "SHA256SUMS", f"{dataset.sha256}  {archive.relative_to(root).as_posix()}\n".encode()
    )
    report.update(unpack([archive], root, index_works=dataset.index_works))
    payload = [archive, root / "pages.jsonl"]
    if dataset.index_works:
        payload.append(root / "works.tsv")
    size = sum(p.stat().st_size for p in payload)
    size += sum(p.stat().st_size for p in (root / "pages").rglob("*") if p.is_file())
    report.update(
        {
            "bytes_on_disk": size,
            "payload_file_bytes": size,
            "status": "complete",
            "size_and_count_scope": "shard, extracted pages and indexes",
            "date_fetched_utc": date,
        }
    )
    write_json(root / "FETCH_REPORT.json", report)
    print(
        f"Verified {report['page_count']} page pairs. "
        f"Wrote FETCH_REPORT.json ({size:,} payload bytes)."
    )


def main(name):
    run(name, lambda root: fetch(DATASETS[name], root))
