# /// script
# requires-python = ">=3.12"
# dependencies = ["PyYAML>=6,<7", "pypdf>=5,<7"]
# ///
"""Fetch the two OLiMPiC scanned release assets, including their alignment."""
import json
import shutil
import subprocess
import tarfile
from collections import Counter
from pathlib import Path
from urllib.error import URLError
from urllib.request import urlopen

from fetch_common import digest, fetch_date, run_locked, write_bytes, write_json

RELEASE = "https://github.com/ufal/olimpic-icdar24/releases/download/datasets"
API = "https://api.github.com/repos/ufal/olimpic-icdar24/releases/tags/datasets"
SCANNED = "olimpic-1.0-scanned.2024-02-12.tar.gz"
SOURCES = "olimpic-1.0-sources-for-scanned.2024-02-12.tar.gz.tgz"
# LINDAT's deposit of the same scanned asset publishes this MD5.
MD5_SOURCE = "https://lindat.mff.cuni.cz/repository/server/api/core/bitstreams/e809419e-daa0-400c-a45f-3e5bbf5673d9/checksum"
SCANNED_MD5 = "cca3555c8a469fc7d9d349fb66040a40"
# Locally measured on the initial, gzip-CRC-checked release download.
SOURCES_SHA256 = "8b77529d06cbf3d0f392af7ea5457906a510cf6ca7dad8eb751f6839bfde39f8"
SIZES = {SCANNED: 225_607_163, SOURCES: 1_589_585_159}
SHA256 = {
    SCANNED: "a84091b50154251b66d37b50806f98d8a6d758b4195d2aa9805d1b9cb78e6993",
    SOURCES: SOURCES_SHA256,
}
LIMIT = 10_000_000_000
RESERVE = 20_000_000_000


def asset_url(name):
    if name not in (SCANNED, SOURCES):
        raise ValueError(f"Unknown OLiMPiC asset {name}")
    return f"{RELEASE}/{name}"


def check_size(sizes):
    if not sizes or any(s is None or s <= 0 for s in sizes):
        raise ValueError("Missing or invalid asset sizes")
    if sum(sizes) > LIMIT:
        raise ValueError(f"Download is {sum(sizes):,} bytes and exceeds 10 GB")


def space_for(root, additional):
    if shutil.disk_usage(root).free - additional < RESERVE:
        raise ValueError("Insufficient free space to retain the 20 GB reserve")


def complete(path, size, checks):
    return (path.is_file() and path.stat().st_size == size
            and all(digest(path, alg) == value for alg, value in checks.items()))


def download(path, size, checks):
    # A final name is installed only after validating the transfer.
    if complete(path, size, checks):
        return
    part = path.with_name(path.name + ".part")
    if part.exists() and part.stat().st_size >= size and not complete(part, size, checks):
        part.write_bytes(b"")
    if not complete(part, size, checks):
        subprocess.run(["curl", "-q", "--fail", "--location", "--silent", "--show-error",
                        "--retry", "3", "--continue-at", "-", "--output", str(part),
                        asset_url(path.name)], check=True)
    if not complete(part, size, checks):
        raise ValueError(f"Wrong size or checksum for {path.name}")
    part.replace(path)


def unpack(archive, root):
    root = root.resolve()
    with tarfile.open(archive, "r|gz") as tar:
        for member in tar:
            path = root / member.name
            if (not path.resolve().is_relative_to(root) or Path(member.name).is_absolute()
                    or ".." in Path(member.name).parts):
                raise ValueError(f"Unsafe archive path {member.name!r}")
            if member.isdir():
                path.mkdir(exist_ok=True, parents=True)
                continue
            if member.type not in (tarfile.REGTYPE, tarfile.AREGTYPE):
                raise ValueError(f"Unsupported member {member.name!r}")
            if path.is_file() and path.stat().st_size == member.size:
                continue
            path.parent.mkdir(exist_ok=True, parents=True)
            space_for(root, member.size)
            tmp = path.with_name(path.name + ".part")
            with tar.extractfile(member) as src, tmp.open("wb") as out:
                shutil.copyfileobj(src, out, length=1024 * 1024)
            tmp.replace(path)


def survey(root):
    import yaml
    from pypdf import PdfReader

    files = [p for p in root.rglob("*") if p.is_file()]
    samples = next(p for p in root.rglob("samples") if p.is_dir())
    triplets = [{p.relative_to(samples).with_suffix("").as_posix()
                 for p in samples.rglob("*" + ext)} for ext in (".png", ".lmx", ".musicxml")]
    if not triplets[0] or not triplets[0] == triplets[1] == triplets[2]:
        raise ValueError("Incomplete PNG, LMX and MusicXML triplets")
    mappings = {}
    mapping_files = list(root.glob("**/corpus_to_imslp/*.yaml"))
    for path in mapping_files:
        mappings.update(yaml.safe_load(path.read_bytes()) or {})
    pages = {(m["imslpDocument"], m["imslpPage"]) for m in mappings.values()}
    paired = [mappings[k] for k in triplets[0] if k in mappings]
    pdfs = [p for p in files if p.suffix.lower() == ".pdf"]
    pdf_pages = 0
    for pdf in pdfs:
        with pdf.open("rb") as f:
            pdf_pages += len(PdfReader(f).pages)
    return {
        "file_counts_by_type": dict(sorted(Counter(p.suffix.lower() or p.name for p in files).items())),
        "scores_with_triplets": len({k.split("/")[0] for k in triplets[0]}),
        "system_triplets": len(triplets[0]), "mapping_files": len(mapping_files),
        "mapped_systems": len(mappings), "mapped_document_pages": len(pages),
        "triplets_with_mapping": len(paired),
        "document_pages_with_triplets": len({(m["imslpDocument"], m["imslpPage"]) for m in paired}),
        "source_pdfs": len(pdfs), "all_pdf_pages": pdf_pages,
    }


def release_assets():
    try:
        with urlopen(API, timeout=15) as response:
            metadata = json.load(response)
    except (URLError, TimeoutError, ValueError):
        return {}
    return {asset["name"]: asset for asset in metadata.get("assets", [])}


def fetch(root):
    check_size(list(SIZES.values()))
    missing = [name for name, size in SIZES.items()
               if not complete(root / name, size, {"sha256": SHA256[name]})]
    if missing:
        installed = sum(p.stat().st_size for p in root.rglob("*") if p.is_file())
        space_for(root, max(0, 3 * sum(SIZES.values()) - installed))
        assets = release_assets()
        for name in missing:
            checks = {"sha256": SHA256[name]}
            if name == SCANNED:
                checks["md5"] = SCANNED_MD5
            if asset := assets.get(name):
                if asset["size"] != SIZES[name]:
                    raise ValueError(f"GitHub size disagrees with pin for {name}")
                if published := asset.get("digest"):
                    algorithm, value = published.split(":", 1)
                    if algorithm in checks and checks[algorithm] != value:
                        raise ValueError(f"GitHub {algorithm} disagrees with pin for {name}")
                    checks[algorithm] = value
            download(root / name, SIZES[name], checks)
    else:
        print("Verified both local archives. No download needed.", flush=True)
    date = fetch_date(root, downloaded=bool(missing))
    write_bytes(root / "SHA256SUMS", "".join(f"{sha}  {name}\n" for name, sha in SHA256.items()).encode())
    extracted = (root / "unpacked").resolve()
    extracted.mkdir(exist_ok=True)
    for name in SIZES:
        print(f"Unpacking {name}", flush=True)
        unpack(root / name, extracted)
    report = survey(extracted)
    counts = report["file_counts_by_type"]
    counts.update({".tar.gz": 1, ".tar.gz.tgz": 1})
    size = sum(SIZES.values()) + sum(p.stat().st_size for p in extracted.rglob("*") if p.is_file())
    report.update({
        "version": "OLiMPiC 1.0, 2024-02-12", "source_urls": [asset_url(n) for n in SIZES],
        "sha256": SHA256, "published_md5": {SCANNED: SCANNED_MD5}, "md5_source": MD5_SOURCE,
        "date_fetched_utc": date, "bytes_on_disk": size, "payload_file_bytes": size,
        "size_and_count_scope": "archives and unpacked regular files, excluding fetch bookkeeping",
    })
    write_json(root / "FETCH_REPORT.json", report)
    print(f"Verified {report['system_triplets']:,} system triplets. Wrote FETCH_REPORT.json ({size:,} payload bytes).")


if __name__ == "__main__":
    run_locked("olimpic", fetch)
