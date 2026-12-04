# /// script
# requires-python = ">=3.12"
# dependencies = ["PyYAML>=6,<7", "pypdf>=5,<7"]
# ///
"""Fetch the two OLiMPiC scanned release assets, including their alignment."""
import fcntl
import hashlib
import json
import os
import shutil
import subprocess
import tarfile
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

RELEASE = "https://github.com/ufal/olimpic-icdar24/releases/download/datasets"
API = "https://api.github.com/repos/ufal/olimpic-icdar24/releases/tags/datasets"
SCANNED = "olimpic-1.0-scanned.2024-02-12.tar.gz"
SOURCES = "olimpic-1.0-sources-for-scanned.2024-02-12.tar.gz.tgz"
# LINDAT's deposit of the same scanned asset publishes this MD5.
MD5_SOURCE = "https://lindat.mff.cuni.cz/repository/server/api/core/bitstreams/e809419e-daa0-400c-a45f-3e5bbf5673d9/checksum"
SCANNED_MD5 = "cca3555c8a469fc7d9d349fb66040a40"
# Locally measured on the initial, gzip-CRC-checked release download.
SOURCES_SHA256 = "8b77529d06cbf3d0f392af7ea5457906a510cf6ca7dad8eb751f6839bfde39f8"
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


def digest(path, algorithm="sha256"):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, algorithm).hexdigest()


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
    with tarfile.open(archive, "r|gz") as tar:
        for member in tar:
            path = root / member.name
            if (not path.resolve().is_relative_to(root) or Path(member.name).is_absolute()
                    or ".." in Path(member.name).parts):
                raise ValueError(f"Unsafe archive path {member.name!r}")
            if member.isdir():
                path.mkdir(exist_ok=True, parents=True)
                continue
            if not member.isfile():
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


def fetch(root):
    metadata = subprocess.check_output(["curl", "-q", "--fail", "--silent", "--show-error",
                                        "--retry", "3", "--max-time", "30", API])
    assets = {a["name"]: a for a in json.loads(metadata)["assets"]}
    sizes = {name: assets[name]["size"] for name in (SCANNED, SOURCES)}
    check_size(list(sizes.values()))
    # Both archives mostly contain PDFs and PNGs. Budget 3x compressed size for
    # a fresh installation and check exact member sizes during extraction.
    installed = sum(p.stat().st_size for p in root.rglob("*") if p.is_file())
    space_for(root, max(0, 3 * sum(sizes.values()) - installed))
    sums = root / "SHA256SUMS"
    hashes = {}
    for name, size in sizes.items():
        checks = {"md5": SCANNED_MD5} if name == SCANNED else {"sha256": SOURCES_SHA256}
        if published := assets[name].get("digest"):
            algorithm, value = published.split(":", 1)
            checks[algorithm] = value
        print(f"Checking {name} ({size:,} bytes)", flush=True)
        download(root / name, size, checks)
        hashes[name] = digest(root / name)
    tmp = sums.with_suffix(".tmp")
    tmp.write_text("".join(f"{sha}  {name}\n" for name, sha in hashes.items()))
    tmp.replace(sums)
    extracted = root / "unpacked"
    extracted.mkdir(exist_ok=True)
    for name in sizes:
        print(f"Unpacking {name}", flush=True)
        unpack(root / name, extracted)
    report = survey(extracted)
    counts = report["file_counts_by_type"]
    counts.update({".tar.gz": 1, ".tar.gz.tgz": 1})
    payload = [p for p in root.rglob("*") if p.is_file() and p.name not in ("SHA256SUMS", "FETCH_REPORT.json", "FETCH_REPORT.tmp")]
    report.update({
        "version": "OLiMPiC 1.0, 2024-02-12", "source_urls": [asset_url(n) for n in sizes],
        "sha256": hashes, "published_md5": {SCANNED: SCANNED_MD5}, "md5_source": MD5_SOURCE,
        "date_fetched_utc": datetime.fromtimestamp(max((root / n).stat().st_mtime for n in sizes), timezone.utc).isoformat(),
        "bytes_on_disk": sum(p.stat().st_blocks * 512 for p in payload),
        "payload_file_bytes": sum(p.stat().st_size for p in payload),
        "size_and_count_scope": "archives and unpacked regular files, excluding fetch bookkeeping",
    })
    tmp = root / "FETCH_REPORT.tmp"
    tmp.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n")
    tmp.replace(root / "FETCH_REPORT.json")
    print(json.dumps(report, indent=2), flush=True)


if __name__ == "__main__":
    root = Path(os.environ["SCORISTA_DATA"]).resolve() / "olimpic"
    root.mkdir(exist_ok=True, parents=True)
    lock = os.open(root, os.O_RDONLY)
    fcntl.flock(lock, fcntl.LOCK_EX)
    fetch(root)
