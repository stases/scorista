"""Pinned GitHub release downloads and local fetch bookkeeping."""

import fcntl
import hashlib
import json
import os
import shutil
import tarfile
from collections import Counter
from dataclasses import dataclass
from datetime import UTC, datetime
from http.client import HTTPException
from pathlib import Path
from urllib.request import Request, urlopen

CHUNK = 1024 * 1024


@dataclass(frozen=True)
class Asset:
    name: str
    size: int
    sha256: str
    asset_id: int | None = None


def digest(path, algorithm="sha256"):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, algorithm).hexdigest()


def is_complete(path, size, expected):
    return path.is_file() and path.stat().st_size == size and digest(path) == expected


def release_metadata(url):
    try:
        with urlopen(url, timeout=15) as response:
            return json.load(response)["assets"]
    except (OSError, HTTPException, ValueError, KeyError) as error:
        print(f"Release metadata unavailable ({error}). Using local pins.")
        return None


def check_metadata(metadata, asset, url):
    entry = next((item for item in metadata if item["name"] == asset.name), None)
    if (
        entry is None
        or entry["browser_download_url"] != url
        or entry["size"] != asset.size
        or (asset.asset_id is not None and asset.asset_id != entry["id"])
    ):
        raise ValueError(f"Release metadata differs from pin for {asset.name}")
    digest = entry.get("digest")
    if digest and digest != f"sha256:{asset.sha256}":
        raise ValueError(f"Published checksum differs from pinned SHA-256 for {asset.name}")
    return digest


def download(path, partial, url, asset):
    offset = partial.stat().st_size if partial.exists() else 0
    if offset >= asset.size:
        offset = 0
    headers = {"Accept-Encoding": "identity"}
    if offset:
        headers["Range"] = f"bytes={offset}-"
    with urlopen(Request(url, headers=headers), timeout=90) as response:
        if response.status == 206:
            expected_range = f"bytes {offset}-{asset.size - 1}/{asset.size}"
            if response.headers.get("Content-Range") != expected_range:
                raise ValueError("Unexpected byte range in release asset response")
        elif response.status == 200:
            offset = 0  # Server ignored Range. Replace the partial contents.
        else:
            raise ValueError(f"Unexpected download status {response.status}")
        remaining = asset.size - offset
        length = response.headers.get("Content-Length")
        if length is not None and int(length) != remaining:
            raise ValueError("Response size differs from pinned size")
        with partial.open("ab" if offset else "wb") as target:
            while chunk := response.read(CHUNK):
                if len(chunk) > remaining:
                    raise ValueError("Release asset exceeded advertised size")
                target.write(chunk)
                remaining -= len(chunk)
    if remaining:
        raise ValueError(f"Incomplete download: {remaining} bytes still needed")
    if digest(partial) != asset.sha256:
        raise ValueError(f"SHA-256 mismatch for {path.name}")
    partial.replace(path)
    print(f"Downloaded {path.name} ({asset.size - offset} bytes)")


def write_bytes(path, data):
    if path.is_file() and path.read_bytes() == data:
        return
    tmp = path.with_name(path.name + ".part")
    tmp.write_bytes(data)
    tmp.replace(path)


def write_json(path, data):
    write_bytes(path, (json.dumps(data, indent=2, sort_keys=True) + "\n").encode())


def fetch_date(root, *, downloaded=False, marker=".fetch-date"):
    """Persist completion before extraction, including dates from legacy reports."""
    stamp = root / marker
    if stamp.is_file():
        return stamp.read_text().strip()
    report = root / "FETCH_REPORT.json"
    date = json.loads(report.read_bytes()).get("date_fetched_utc") if report.exists() else None
    if not date and downloaded:
        date = datetime.now(UTC).isoformat()
    if date:
        write_bytes(stamp, (date + "\n").encode())
    return date


def check_space(root, needed):
    if shutil.disk_usage(root).free < needed:
        raise ValueError(f"Insufficient space for {needed:,} more bytes")


def unpack_tar(archive, root, *, create_dirs=False):
    root = root.resolve()
    files = []
    with tarfile.open(archive, "r|gz") as tar:
        for member in tar:
            rel = Path(member.name)
            path = root / rel
            if rel.is_absolute() or ".." in rel.parts or not path.resolve().is_relative_to(root):
                raise ValueError(f"Unsafe archive path {rel}")
            if member.isdir():
                if create_dirs:
                    path.mkdir(parents=True, exist_ok=True)
                continue
            if member.type not in (tarfile.REGTYPE, tarfile.AREGTYPE):
                raise ValueError(f"Unsupported archive entry {rel}")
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


def read_json(path):
    return json.loads(path.read_bytes()) if path.exists() else {}


def fetch_assets(root, repo, tag, assets):
    metadata_url = f"https://api.github.com/repos/{repo}/releases/tags/{tag}"
    metadata = None
    checked_metadata = False
    urls = []
    previous = read_json(root / "FETCH_REPORT.json")
    dates_path = root / ".fetch-dates.json"
    dates = read_json(dates_path)
    published = previous.get("published_checksum")
    for asset in assets:
        path = root / asset.name
        partial = path.with_suffix(path.suffix + ".part")
        url = f"https://github.com/{repo}/releases/download/{tag}/{asset.name}"
        urls.append(url)
        if is_complete(path, asset.size, asset.sha256):
            print(f"Verified existing {asset.name}")
            # Import the original report on first use after a storage move.
            # An orphaned local file has no knowable download date.
            date = None
            if previous.get("sha256", {}).get(asset.name) == asset.sha256:
                date = previous.get("asset_fetch_dates_utc", {}).get(asset.name)
                if date is None and asset == assets[0]:
                    date = previous.get("date_fetched_utc")
        else:
            if is_complete(partial, asset.size, asset.sha256):
                partial.replace(path)
                print(f"Verified complete partial {asset.name}")
            else:
                if not checked_metadata:
                    metadata = release_metadata(metadata_url)
                    checked_metadata = True
                if metadata is not None:
                    digest = check_metadata(metadata, asset, url)
                    if asset == assets[0]:
                        published = digest
                download(path, partial, url, asset)
            date = datetime.now(UTC).isoformat()
        if dates.get(asset.name) is None and date is not None:
            dates[asset.name] = date
            write_bytes(dates_path, (json.dumps(dates, indent=2) + "\n").encode())

    checksums = {asset.name: asset.sha256 for asset in assets}
    write_bytes(
        root / "SHA256SUMS", "".join(f"{sha}  {name}\n" for name, sha in checksums.items()).encode()
    )
    return {
        "source_urls": [*urls, metadata_url],
        "release_tag": tag,
        "release_asset_id": assets[0].asset_id,
        "date_fetched_utc": dates.get(assets[0].name),
        "asset_fetch_dates_utc": {asset.name: dates.get(asset.name) for asset in assets},
        "sha256": checksums,
        "published_checksum": published,
        "downloaded_bytes": sum(asset.size for asset in assets),
    }


def write_report(root, report):
    bookkeeping = {
        root / name
        for name in (".fetch.lock", ".fetch-dates.json", "SHA256SUMS", "FETCH_REPORT.json")
    }
    files = [p for p in root.rglob("*") if p.is_file() and p not in bookkeeping]
    report.update(
        bytes_on_disk=sum(p.stat().st_size for p in files),
        size_scope="Apparent payload bytes, excluding fetch bookkeeping",
        file_counts_per_type=dict(
            sorted(Counter(p.suffix.lower() or "(none)" for p in files).items())
        ),
    )
    contents = json.dumps(report, indent=2)
    write_bytes(root / "FETCH_REPORT.json", (contents + "\n").encode())
    print(contents)


def run(dataset, fetch):
    if not os.environ.get("SCORISTA_DATA"):
        raise SystemExit("Set SCORISTA_DATA to the dataset storage directory")
    # uv's standalone Python may not discover the cluster's system CA bundle.
    if Path("/etc/pki/tls/certs/ca-bundle.crt").is_file():
        bundle = os.environ.setdefault("SSL_CERT_FILE", "/etc/pki/tls/certs/ca-bundle.crt")
        os.environ.setdefault("REQUESTS_CA_BUNDLE", bundle)
    root = (Path(os.environ["SCORISTA_DATA"]) / dataset).resolve()
    root.mkdir(parents=True, exist_ok=True)
    with (root / ".fetch.lock").open("a+b") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        fetch(root)
