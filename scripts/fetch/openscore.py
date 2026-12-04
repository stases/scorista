# /// script
# requires-python = ">=3.11"
# dependencies = ["PyYAML==6.0.3"]
# ///
"""Fetch immutable, depth-one OpenScore repositories. Only GitHub is contacted."""
import csv
import fcntl
import hashlib
import json
import os
import re
import shutil
import subprocess
import zipfile
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import NamedTuple
from xml.etree import ElementTree


class Snapshot(NamedTuple):
    repo: str
    revision: str
    checkout_bytes: int


# Sum of all blob sizes in each immutable commit, including repeated blobs.
# Pinning these measurements keeps size checks independent of GitHub API quotas.
CORPORA = {
    "Lieder": Snapshot("OpenScore/Lieder", "38c5db510224d9facdc4b08d741fc788cfb58ea8", 667_262_469),
    "StringQuartets": Snapshot("OpenScore/StringQuartets", "2614b0b2958dd1ce3f52e172a43e5f4d0e29570f", 1_896_603_703),
    "Orchestra": Snapshot("MarkGotham/Hauptstimme", "9309b15c44b8e1e8c5ebce5b88173a16f72dd243", 145_488_276),
}
LIMIT = 10_000_000_000
MUSICXML = {".mxl", ".musicxml"}
MUSESCORE = {".mscx", ".mscz"}


def source_url(repo):
    return f"https://github.com/{repo}.git"


def check_size(sizes):
    total = sum(sizes)
    if total > LIMIT:
        raise ValueError(f"Download upper bound {total:,} bytes exceeds 10 GB. Aborting before fetch.")
    return total


def git(path, *args, stdin=None):
    return subprocess.check_output(
        ["git", "-c", "credential.helper=", "-c", "pack.threads=2", "-c", "index.threads=2",
         "-C", str(path), *args],
        input=stdin, env={**os.environ, "GIT_TERMINAL_PROMPT": "0"},
    )


def missing_batches(blobs, complete, max_objects=512):
    batch = []
    for oid in blobs:
        if oid in complete:
            continue
        batch.append(oid)
        if len(batch) == max_objects:
            yield batch
            batch = []
    if batch:
        yield batch


def checkout(path, url, revision):
    # init + depth-one fetch targets an exact SHA even after upstream HEAD moves.
    path.mkdir(exist_ok=True)
    if not (path / ".git").exists():
        git(path, "init", "-q")
    git(path, "config", "remote.origin.url", url)
    git(path, "config", "remote.origin.promisor", "true")
    git(path, "config", "remote.origin.partialclonefilter", "blob:none")
    git(path, "config", "gc.auto", "0")
    git(path, "config", "fetch.unpackLimit", "1")
    if not (path / ".git/shallow").is_file() or revision not in (path / ".git/shallow").read_text().splitlines():
        git(path, "fetch", "--no-tags", "--depth=1", "--filter=blob:none", "origin", revision)
    # Git validates and installs packs atomically. Retrying an interrupted
    # fetch resumes at the first missing batch without retransferring good packs.
    # Reading IDs (without sizes) needs only trees, already in the first pack.
    blobs = dict.fromkeys(git(path, "ls-tree", "-r", "--format=%(objectname)", revision).decode().splitlines())
    complete = set(git(path, "cat-file", "--batch-all-objects", "--batch-check=%(objectname)").decode().splitlines())
    print(f"{path.name}: {len(complete.intersection(blobs))}/{len(blobs)} source blobs already local", flush=True)
    for batch in missing_batches(blobs, complete):
        git(path, "fetch", "--quiet", "--no-tags", "--no-write-fetch-head",
            "--recurse-submodules=no", "--stdin", "origin", stdin=("\n".join(batch) + "\n").encode())
    if (path / ".git/HEAD").read_text().strip() != revision:
        git(path, "checkout", "--quiet", "--detach", revision)
    # A previous interrupted checkout (or missing file) can leave HEAD valid.
    changed = git(path, "diff", "--name-only", "-z", revision, "--")
    if changed:
        git(path, "--literal-pathspecs", "restore", "--source", revision, "--staged", "--worktree",
            "--pathspec-from-file=-", "--pathspec-file-nul", stdin=changed)
    git(path, "fsck", "--full", "--no-dangling")
    if git(path, "rev-parse", "HEAD").decode().strip() != revision or git(path, "diff", "--name-only", revision):
        raise ValueError(f"Incomplete checkout of {url} at {revision}")


def sha256(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def verify_checksum(digest, expected, name):
    if digest != expected:
        raise ValueError(f"SHA-256 mismatch for {name}: expected {expected}, found {digest}")


def tsv(path):
    with path.open(encoding="utf-8", newline="") as stream:
        return list(csv.DictReader(stream, delimiter="\t"))


def catalogue_file_ids(references):
    # Several Lieder references end with a space or a non-breaking space.
    # The leading zeros are part of the upstream spelling of an IMSLP index.
    refs = {key: value.strip() for key, value in references.items()}
    return {key: value for key, value in refs.items() if re.fullmatch(r"#\d+", value)}


def embedded_imslp_id(mxl):
    """Read the MusicXML identification header without following source links."""
    with zipfile.ZipFile(mxl) as archive:
        container = ElementTree.fromstring(archive.read("META-INF/container.xml"))
        member = container.find(".//{*}rootfile").attrib["full-path"]
        with archive.open(member) as score:
            for _, element in ElementTree.iterparse(score, events=("end",)):
                tag = element.tag.rsplit("}", 1)[-1]
                if tag == "identification":
                    for source in element.findall("{*}source"):
                        match = re.fullmatch(r"IMSLP\s+(#\d+)", (source.text or "").strip(), re.I)
                        if match:
                            return match[1]
                    break
                if tag == "part-list":
                    break
    return None


def score_catalogue(path, identities):
    import yaml

    data = path / "data"
    raw = yaml.safe_load((data / "scores.yaml").read_text())
    tsv_rows = tsv(data / "scores.tsv") if (data / "scores.tsv").exists() else None
    details = {"yaml_rows": len(raw)}
    if tsv_rows is not None:
        details["tsv_rows"] = len(tsv_rows)

    if path.name == "Orchestra":
        sets = tsv(data / "sets.tsv")
        claimed = sum(int(s["scores"]) for s in sets)
        details["composer_scores_total"] = sum(int(r["scores"]) for r in tsv(data / "composers.tsv"))
        metadata_keys = {r["path"] for r in raw}
        disk_keys = {str(Path(k).parent) for k in identities}
        ids = {}
    else:
        claimed = yaml.safe_load((data / "corpus.yaml").read_text())["TOTAL"]["scores"]
        prefix = "lc" if path.name == "Lieder" else "sq"
        # Score IDs survive directory renames. Catalogue paths can be stale.
        paths = {f"{prefix}{i}": r["path"] for i, r in raw.items()}
        actual = {Path(k).name: str(Path(k).parent) for k in identities}
        metadata_keys, disk_keys = set(paths), set(actual)
        ids = catalogue_file_ids({f"{prefix}{i}": str(r.get("imslp", "")) for i, r in raw.items()})
        details["catalogue_directory_mismatches"] = sorted(
            key for key in metadata_keys & disk_keys if paths[key] != actual[key]
        )
        if tsv_rows is not None:
            refs = catalogue_file_ids({prefix + r["id"]: r["imslp"] for r in tsv_rows})
            details.update(
                tsv_ids_without_files=sorted({prefix + r["id"] for r in tsv_rows} - disk_keys),
                tsv_rows_with_imslp_file_id=len(refs),
                set_movements=sum(int(r["movements"]) for r in tsv(data / "sets.tsv")),
            )
    if len(disk_keys) != len(identities):
        raise ValueError(f"Ambiguous score identifiers in {path}")
    return {
        **details, "metadata_claim": claimed,
        "metadata_only": sorted(metadata_keys - disk_keys), "disk_only": sorted(disk_keys - metadata_keys),
        "metadata_rows_with_imslp_file_id": len(ids),
        "on_disk_with_catalogue_imslp_file_id": len(disk_keys & ids.keys()),
        "distinct_catalogue_imslp_file_ids": len(set(ids.values())),
    }


def inventory(path):
    orchestra = path.name == "Orchestra"
    data = path / "data"
    scores = data if orchestra else path / "scores"
    files = [path / os.fsdecode(s) for s in git(path, "ls-files", "-z").split(b"\0") if s]
    counts = Counter(f.suffix.lower() or "(none)" for f in files)
    formats, extras = Counter(), Counter()
    identities = defaultdict(set)
    embedded_ids = {}
    for f in files:
        if not f.is_relative_to(scores):
            continue
        ext = f.suffix.lower()
        if ext == ".pdf":
            extras["part_pdf" if "-Part-" in f.name else "full_score_pdf"] += 1
        if ext not in MUSESCORE | MUSICXML | {".krn"}:
            continue
        formats[ext] += 1
        if orchestra and f.stem.endswith("_melody"):
            extras["melody_mxl"] += 1
            continue
        if orchestra and ext == ".mxl":
            file_id = embedded_imslp_id(f)
            if file_id:
                embedded_ids[f.relative_to(path).as_posix()] = file_id
        identities[f.relative_to(scores).with_suffix("").as_posix()].add(ext)

    catalogue = score_catalogue(path, identities)
    return {
        "tracked_file_counts_by_type": dict(sorted(counts.items())),
        "score_files_by_format": {ext: formats[ext] for ext in (".mscx", ".mscz", ".mxl", ".musicxml", ".krn")},
        "additional_files": dict(extras), "unique_scores": len(identities),
        "direct_musicxml": sum(bool(exts & MUSICXML) for exts in identities.values()),
        "musescore_only": sum(bool(exts & MUSESCORE) and not exts & MUSICXML for exts in identities.values()),
        **catalogue,
        "embedded_orchestra_imslp_ids": embedded_ids,
        "on_disk_with_imslp_file_id": (len(embedded_ids) if orchestra
                                       else catalogue["on_disk_with_catalogue_imslp_file_id"]),
        "tracked_file_bytes": sum(f.stat().st_size for f in files),
    }


def write_atomic(path, content):
    tmp = path.with_suffix(".tmp")
    tmp.write_text(content)
    tmp.replace(path)


def run(root):
    # An uncompressed checkout overestimates the compressed payload. Allow
    # another 1% for incompressible blobs and 32 MiB per pin for paths,
    # pack/tree headers and framing (the largest pin has 10,609 entries).
    sizes = [s.checkout_bytes for s in CORPORA.values()]
    upper = check_size(n + n // 100 + 32 * 1024**2 for n in sizes)
    required = upper + sum(sizes)
    existing = sum(p.stat().st_size for p in root.rglob("*") if p.is_file())
    if shutil.disk_usage(root).free < 20_000_000_000 + max(0, required - existing):
        raise ValueError(f"Estimated install {required:,} bytes would breach the 20 GB free-space reserve")
    print(f"Git download upper bound {upper:,} bytes; checkout and pack estimate {required:,} bytes", flush=True)
    sums_path = root / "SHA256SUMS"
    previous = {}
    if sums_path.is_file():
        for line in sums_path.read_text().splitlines():
            digest, name = line.split("  ", 1)
            previous[name] = digest
    sums, corpora = {}, {}
    for name, (repo, rev, expected_bytes) in CORPORA.items():
        print(f"Checking {name} at {rev}", flush=True)
        path = root / name
        url = source_url(repo)
        checkout(path, url, rev)
        packs = sorted((path / ".git/objects/pack").glob("*.pack"))
        if not packs:
            raise ValueError(f"No Git pack archives for {name}")
        for pack in packs:
            rel = pack.relative_to(root).as_posix()
            sums[rel] = sha256(pack)
            if rel in previous:
                verify_checksum(sums[rel], previous[rel], rel)
        facts = inventory(path)
        if facts["tracked_file_bytes"] != expected_bytes:
            raise ValueError(f"{name}: checked-out file sizes differ from the pinned total {expected_bytes}")
        corpora[name] = {"source_url": url, "revision": rev, **facts}
    write_atomic(sums_path, "".join(f"{digest}  {name}\n" for name, digest in sums.items()))
    report_path = root / "FETCH_REPORT.json"
    fetched = datetime.now(timezone.utc).isoformat()
    if report_path.exists():
        fetched = json.loads(report_path.read_text())["date_fetched_utc"]
    contents = [p for p in root.rglob("*") if p not in (report_path, report_path.with_suffix(".tmp"))]
    files = [p for p in contents if p.is_file()]
    report = {
        "date_fetched_utc": fetched, "corpora": corpora, "archive_sha256": sums,
        "bytes_on_disk": sum(p.stat().st_size for p in files),
        "bytes_definition": "Apparent file bytes including Git packs and SHA256SUMS, excluding FETCH_REPORT.json.",
        "allocated_bytes_excluding_report": sum(p.stat().st_blocks * 512 for p in [root, *contents]),
        "file_counts_by_type": dict(sorted(Counter(p.suffix or "(none)" for p in files).items())),
    }
    write_atomic(report_path, json.dumps(report, ensure_ascii=False, indent=2) + "\n")
    print(f"Verified {sum(c['unique_scores'] for c in corpora.values())} scores.", flush=True)


if __name__ == "__main__":
    if not os.environ.get("SCORISTA_DATA"):
        raise SystemExit("Set SCORISTA_DATA to the shared dataset directory.")
    destination = Path(os.environ["SCORISTA_DATA"]) / "openscore"
    destination.mkdir(parents=True, exist_ok=True)
    # Lock the directory itself; concurrent jobs must not write the same clone.
    fd = os.open(destination, os.O_RDONLY)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        run(destination)
    finally:
        os.close(fd)
