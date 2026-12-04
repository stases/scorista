# /// script
# requires-python = ">=3.11"
# dependencies = ["PyYAML==6.0.3"]
# ///
"""Fetch immutable, depth-one OpenScore repositories. Only GitHub is contacted."""

import csv
import hashlib
import json
import os
import re
import shutil
import stat
import subprocess
import zipfile
from collections import Counter, defaultdict
from datetime import UTC, datetime
from pathlib import Path, PureWindowsPath
from typing import NamedTuple
from xml.etree import ElementTree

from _common import digest, run, write_bytes


class Snapshot(NamedTuple):
    repo: str
    revision: str
    tree: str
    checkout_sha256: str
    checkout_bytes: int


# Sum of all blob sizes in each immutable commit, including repeated blobs.
# Pinning these measurements keeps size checks independent of GitHub API quotas.
CORPORA = {
    "Lieder": Snapshot(
        "OpenScore/Lieder",
        "38c5db510224d9facdc4b08d741fc788cfb58ea8",
        "4cc02acf365c1c231a9c281d567c7196b50019a3",
        "15da2c9431fb38795f17d2d2e4be515bcee485f5db341d6a5367f261f06ce7e1",
        667_262_469,
    ),
    "StringQuartets": Snapshot(
        "OpenScore/StringQuartets",
        "2614b0b2958dd1ce3f52e172a43e5f4d0e29570f",
        "7c07ae94554f2126c1d61c5f6ac2a85becaf2b2b",
        "74bff9135112f2147210b2bd7b64b9e417786e292cddc0a6f4e28b4136ecfc90",
        1_896_603_703,
    ),
    "Orchestra": Snapshot(
        "MarkGotham/Hauptstimme",
        "9309b15c44b8e1e8c5ebce5b88173a16f72dd243",
        "038a9ddf46ac6458b5171cadad0519ef64b6f021",
        "9baa80a2ff02ed7a7f83d009178e350160d4c9c12d144ed670ab4276269f51f8",
        145_488_276,
    ),
}
MUSICXML = {".mxl", ".musicxml"}
MUSESCORE = {".mscx", ".mscz"}


def source_url(repo):
    return f"https://github.com/{repo}.git"


def git(path, *args, stdin=None):
    return subprocess.check_output(
        [
            "git",
            "-c",
            "credential.helper=",
            "-c",
            "pack.threads=2",
            "-c",
            "index.threads=2",
            "-C",
            str(path),
            *args,
        ],
        input=stdin,
        env={**os.environ, "GIT_TERMINAL_PROMPT": "0"},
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


def local_objects(path):
    output = git(path, "cat-file", "--batch-all-objects", "--batch-check=%(objectname)")
    return set(output.decode().splitlines())


def enable_partial_fetch(path):
    git(path, "config", "remote.origin.promisor", "true")
    git(path, "config", "remote.origin.partialclonefilter", "blob:none")


def checkout(path, url, revision, checkout_bytes=None):
    # init + depth-one fetch targets an exact SHA even after upstream HEAD moves.
    path.mkdir(exist_ok=True)
    if not (path / ".git").exists():
        git(path, "init", "-q")
    # The caller holds the dataset lock, so no other fetch can own this index lock.
    try:
        os.unlink(path / ".git/index.lock")
    except FileNotFoundError:
        pass
    git(path, "config", "remote.origin.url", url)
    git(path, "config", "gc.auto", "0")
    git(path, "config", "fetch.unpackLimit", "1")
    complete = local_objects(path)
    downloaded = False
    if revision not in complete:
        downloaded = True
        enable_partial_fetch(path)
        git(path, "fetch", "--no-tags", "--depth=1", "--filter=blob:none", "origin", revision)
        # A server may also send blobs in the initial fetch.
        complete = local_objects(path)
    # Trees from the initial fetch list every required blob without lazy-fetching its size.
    blobs = dict.fromkeys(
        git(path, "ls-tree", "-r", "--format=%(objectname)", revision).decode().splitlines()
    )
    print(
        f"{path.name}: {len(complete.intersection(blobs))}/{len(blobs)} source blobs already local",
        flush=True,
    )
    if checkout_bytes is not None:
        existing = sum(f.stat().st_size for f in tracked_files(path) if f.is_file())
        required = max(0, checkout_bytes - existing)
        if not complete.issuperset(blobs):
            # Allow for incompressible blobs and Git pack headers while fetching.
            required += checkout_bytes + checkout_bytes // 100 + 32 * 1024**2
        if shutil.disk_usage(path).free < required:
            raise ValueError(
                f"{path.name}: estimated checkout needs {required:,} additional free bytes"
            )
    if not complete.issuperset(blobs):
        downloaded = True
        enable_partial_fetch(path)
        for batch in missing_batches(blobs, complete):
            git(
                path,
                "fetch",
                "--quiet",
                "--no-tags",
                "--no-write-fetch-head",
                "--recurse-submodules=no",
                "--stdin",
                "origin",
                stdin=("\n".join(batch) + "\n").encode(),
            )
    # With all pinned objects present, subsequent checks and consumers operate locally.
    # Also clear settings left by an interrupted fetch that received its last batch.
    keys = git(path, "config", "--local", "--name-only", "--list").splitlines()
    for key in ("remote.origin.promisor", "remote.origin.partialclonefilter"):
        if key.encode() in keys:
            git(path, "config", "--unset-all", key)
    if (path / ".git/HEAD").read_text().strip() != revision:
        git(path, "checkout", "--quiet", "--detach", revision)
    # A previous interrupted checkout (or missing file) can leave HEAD valid.
    changed = git(path, "diff", "--name-only", "-z", revision, "--")
    if changed:
        git(
            path,
            "--literal-pathspecs",
            "restore",
            "--source",
            revision,
            "--staged",
            "--worktree",
            "--pathspec-from-file=-",
            "--pathspec-file-nul",
            stdin=changed,
        )
    git(path, "fsck", "--full", "--no-dangling")
    status = git(path, "status", "--porcelain", "--untracked-files=all")
    if git(path, "rev-parse", "HEAD").decode().strip() != revision or status:
        raise ValueError(f"Incomplete checkout of {url} at {revision}")
    return downloaded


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
        # MXL is read in memory. Accept ordinary ZIP files and directories only.
        for info in archive.infolist():
            path = PureWindowsPath(info.filename)
            kind = stat.S_IFMT(info.external_attr >> 16)
            if path.anchor or ".." in path.parts or kind not in (0, stat.S_IFREG, stat.S_IFDIR):
                raise ValueError(f"Unsafe MXL member {info.filename!r}")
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
        details["composer_scores_total"] = sum(
            int(r["scores"]) for r in tsv(data / "composers.tsv")
        )
        prefix = data.relative_to(path.parent)
        metadata_keys = {str(prefix / r["path"]) for r in raw}
        disk_keys = {str(prefix / Path(k).parent) for k in identities}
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
        **details,
        "metadata_claim": claimed,
        "metadata_only": sorted(metadata_keys - disk_keys),
        "disk_only": sorted(disk_keys - metadata_keys),
        "metadata_rows_with_imslp_file_id": len(ids),
        "on_disk_with_catalogue_imslp_file_id": len(disk_keys & ids.keys()),
        "distinct_catalogue_imslp_file_ids": len(set(ids.values())),
    }


def tracked_files(path):
    names = sorted(name for name in git(path, "ls-files", "-z").split(b"\0") if name)
    return [path / os.fsdecode(name) for name in names]


def checksum_line(digest, path):
    # GNU sha256sum escapes backslashes and newlines in filenames.
    name = os.fsencode(path)
    escaped = name.replace(b"\\", b"\\\\").replace(b"\n", b"\\n")
    return (b"\\" if escaped != name else b"") + digest.encode("ascii") + b"  " + escaped + b"\n"


def inventory(path, files=None):
    orchestra = path.name == "Orchestra"
    data = path / "data"
    scores = data if orchestra else path / "scores"
    if files is None:
        files = tracked_files(path)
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
                embedded_ids[f.relative_to(path.parent).as_posix()] = file_id
        identities[f.relative_to(scores).with_suffix("").as_posix()].add(ext)

    catalogue = score_catalogue(path, identities)
    return {
        "tracked_file_counts_by_type": dict(sorted(counts.items())),
        "score_files_by_format": {
            ext: formats[ext] for ext in (".mscx", ".mscz", ".mxl", ".musicxml", ".krn")
        },
        "additional_files": dict(extras),
        "unique_scores": len(identities),
        "direct_musicxml": sum(bool(exts & MUSICXML) for exts in identities.values()),
        "musescore_only": sum(
            bool(exts & MUSESCORE) and not exts & MUSICXML for exts in identities.values()
        ),
        **catalogue,
        "embedded_orchestra_imslp_ids": embedded_ids,
        "on_disk_with_imslp_file_id": (
            len(embedded_ids) if orchestra else catalogue["on_disk_with_catalogue_imslp_file_id"]
        ),
        "tracked_file_bytes": sum(f.stat().st_size for f in files),
    }


def fetch_corpora(root):
    sums = bytearray()
    corpora = {}
    downloaded = False
    for name, pin in CORPORA.items():
        print(f"Checking {name} at {pin.revision}", flush=True)
        path = root / name
        url = source_url(pin.repo)
        if checkout(path, url, pin.revision, pin.checkout_bytes):
            downloaded = True
        tree = git(path, "rev-parse", "HEAD^{tree}").decode().strip()
        if tree != pin.tree:
            raise ValueError(f"{name}: expected tree {pin.tree}, found {tree}")
        files = tracked_files(path)
        facts = inventory(path, files)
        if facts["tracked_file_bytes"] != pin.checkout_bytes:
            raise ValueError(
                f"{name}: checked-out file sizes differ from the pinned total {pin.checkout_bytes}"
            )
        checksum = hashlib.sha256()
        for file in files:
            file_hash = digest(file)
            checksum.update(checksum_line(file_hash, file.relative_to(path)))
            sums.extend(checksum_line(file_hash, file.relative_to(root)))
        checkout_hash = checksum.hexdigest()
        verify_checksum(checkout_hash, pin.checkout_sha256, name)
        corpora[name] = {
            "source_url": url,
            "revision": pin.revision,
            "tree": tree,
            "checkout_sha256": checkout_hash,
            **facts,
        }
        print(f"{name}: verified checkout SHA-256 {checkout_hash}", flush=True)

    write_bytes(root / "SHA256SUMS", sums)
    report_path = root / "FETCH_REPORT.json"
    fetched = None
    if report_path.exists():
        previous = json.loads(report_path.read_text())
        old_pins = {name: facts["revision"] for name, facts in previous["corpora"].items()}
        if old_pins == {name: pin.revision for name, pin in CORPORA.items()}:
            fetched = previous.get("date_fetched_utc")
    if fetched is None and downloaded:
        fetched = datetime.now(UTC).isoformat()
    excluded = {
        report_path,
        root / "FETCH_REPORT.json.part",
        report_path.with_suffix(".tmp"),
        root / ".fetch.lock",
    }
    files = [p for p in root.rglob("*") if p not in excluded and p.is_file()]
    report = {
        "date_fetched_utc": fetched,
        "corpora": corpora,
        "bytes_on_disk": sum(p.stat().st_size for p in files),
        "bytes_definition": (
            "Apparent file bytes including Git metadata and SHA256SUMS, "
            "excluding FETCH_REPORT.json and .fetch.lock."
        ),
        "file_counts_by_type": dict(sorted(Counter(p.suffix or "(none)" for p in files).items())),
    }
    write_bytes(report_path, (json.dumps(report, ensure_ascii=False, indent=2) + "\n").encode())
    print(
        f"Wrote {report_path.name}: {report['bytes_on_disk']:,} apparent bytes, fetched {fetched}.",
        flush=True,
    )
    print(f"Verified {sum(c['unique_scores'] for c in corpora.values())} scores.", flush=True)


if __name__ == "__main__":
    run("openscore", fetch_corpora)
