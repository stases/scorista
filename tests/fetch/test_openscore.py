"""Offline checks for pinned Git checkouts and score inventories."""

import hashlib
import importlib.util
import json
import stat
import subprocess
from pathlib import Path
from zipfile import ZipFile, ZipInfo

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / "scripts/fetch/openscore.py"
spec = importlib.util.spec_from_file_location("openscore", SCRIPT)
fetch = importlib.util.module_from_spec(spec)
spec.loader.exec_module(fetch)


@pytest.mark.parametrize("snapshot", fetch.CORPORA.values())
def test_source_url(snapshot):
    assert fetch.source_url(snapshot.repo) == f"https://github.com/{snapshot.repo}.git"
    assert len(bytes.fromhex(snapshot.revision)) == 20


def test_archive_checksum(tmp_path):
    archive = tmp_path / "example.pack"
    archive.write_bytes(b"abc")
    expected = "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"
    fetch.verify_checksum(fetch.digest(archive), expected, archive)
    archive.write_bytes(b"abcx")
    with pytest.raises(ValueError, match="SHA-256 mismatch"):
        fetch.verify_checksum(fetch.digest(archive), expected, archive)


def test_resume_batches_and_skip_complete():
    objects = ["a", "b", "c", "d"]
    assert list(fetch.missing_batches(objects, {"a"}, 2)) == [["b", "c"], ["d"]]
    assert list(fetch.missing_batches(objects, set(objects))) == []


def test_imslp_file_ids_preserve_padding_and_exclude_work_links():
    refs = {
        "song": "#01234\xa0",
        "quartet": "#3456  ",
        "work": "https://imslp.org/wiki/Work",
        "audio": "",
        "unknown": "#?",
    }
    assert fetch.catalogue_file_ids(refs) == {"song": "#01234", "quartet": "#3456"}


@pytest.mark.parametrize(
    "source,expected",
    [
        ("IMSLP #06303", "#06303"),
        ("https://imslp.org/wiki/Some_work", None),
        ("https://musescore.com/score/5073154", None),
    ],
)
def test_embedded_orchestra_imslp_id(tmp_path, source, expected):
    path = tmp_path / "movement.mxl"
    with ZipFile(path, "w") as archive:
        archive.writestr(
            "META-INF/container.xml",
            '<container><rootfiles><rootfile full-path="main.xml"/></rootfiles></container>',
        )
        archive.writestr(
            "main.xml",
            f"<score-partwise><identification><source>{source}</source>"
            "</identification><part-list/><credit>IMSLP #999</credit></score-partwise>",
        )
    assert fetch.embedded_imslp_id(path) == expected


@pytest.mark.parametrize(
    "name,mode", [("../x", stat.S_IFREG), ("/x", stat.S_IFREG), ("link", stat.S_IFLNK)]
)
def test_reject_unsafe_mxl_member(tmp_path, name, mode):
    path = tmp_path / "unsafe.mxl"
    with ZipFile(path, "w") as archive:
        info = ZipInfo(name)
        info.external_attr = (mode | 0o644) << 16
        archive.writestr(info, "target")
    with pytest.raises(ValueError, match="Unsafe MXL member"):
        fetch.embedded_imslp_id(path)


@pytest.fixture
def upstream(tmp_path):
    repo = tmp_path / "upstream"
    repo.mkdir()
    fetch.git(repo, "init", "-q")
    fetch.git(repo, "config", "uploadpack.allowFilter", "true")
    fetch.git(repo, "config", "uploadpack.allowAnySHA1InWant", "true")
    fetch.git(repo, "config", "user.name", "Fixture")
    fetch.git(repo, "config", "user.email", "fixture@example.invalid")
    score = repo / "scores/work/sq123.mscz"
    score.parent.mkdir(parents=True)
    pins = []
    for version in (b"first\n", b"second\n"):
        score.write_bytes(version)
        fetch.git(repo, "add", "scores")
        fetch.git(repo, "-c", "commit.gpgsign=false", "commit", "-qm", "fixture score")
        revision = fetch.git(repo, "rev-parse", "HEAD").decode().strip()
        tree = fetch.git(repo, "rev-parse", "HEAD^{tree}").decode().strip()
        line = hashlib.sha256(version).hexdigest() + "  scores/work/sq123.mscz\n"
        pins.append(
            fetch.Snapshot(
                "fixture", revision, tree, hashlib.sha256(line.encode()).hexdigest(), len(version)
            )
        )
    return repo, pins


def test_pinned_checkout_repair_and_offline_rerun(tmp_path, upstream, monkeypatch):
    repo, (first, _) = upstream
    clone = tmp_path / "clone"
    fetch.checkout(clone, repo.as_uri(), first.revision)
    assert fetch.git(clone, "rev-parse", "HEAD").decode().strip() == first.revision
    score = clone / "scores/work/sq123.mscz"
    assert score.read_bytes() == b"first\n"

    monkeypatch.setenv("GIT_ALLOW_PROTOCOL", "")  # Deny every Git transport, including file://.
    fetch.checkout(clone, repo.as_uri(), first.revision)
    # Recover settings left after an interrupted final batch, without enabling them again.
    monkeypatch.setattr(fetch, "enable_partial_fetch", lambda _: pytest.fail("complete repository"))
    fetch.git(clone, "config", "remote.origin.promisor", "true")
    fetch.git(clone, "config", "remote.origin.partialclonefilter", "blob:none")
    score.rename(tmp_path / "removed-from-checkout")
    lock = clone / ".git/index.lock"
    lock.touch()
    fetch.checkout(clone, repo.as_uri(), first.revision)
    assert score.read_bytes() == b"first\n"
    assert not lock.exists()
    config = fetch.git(clone, "config", "--local", "--list")
    assert b"remote.origin.promisor=" not in config
    assert b"remote.origin.partialclonefilter=" not in config

    (clone / "unexpected").touch()
    with pytest.raises(ValueError, match="Incomplete checkout"):
        fetch.checkout(clone, repo.as_uri(), first.revision)


def test_inventory_musescore_only(upstream, monkeypatch):
    repo, _ = upstream
    # Isolate classification of actual tracked files from the upstream catalogue schema.
    monkeypatch.setattr(
        fetch, "score_catalogue", lambda *_: {"on_disk_with_catalogue_imslp_file_id": 0}
    )
    facts = fetch.inventory(repo)
    assert facts["unique_scores"] == facts["musescore_only"] == 1
    assert facts["direct_musicxml"] == 0


def test_full_rerun_preserves_date_for_same_pins(tmp_path, upstream, monkeypatch):
    repo, (first, second) = upstream
    root = tmp_path / "openscore"
    monkeypatch.setenv("SCORISTA_DATA", str(tmp_path))
    monkeypatch.setattr(fetch, "CORPORA", {"StringQuartets": first})
    monkeypatch.setattr(fetch, "source_url", lambda _: repo.as_uri())
    monkeypatch.setattr(
        fetch, "score_catalogue", lambda *_: {"on_disk_with_catalogue_imslp_file_id": 0}
    )
    fetch.run("openscore", fetch.fetch_corpora)
    report_path = root / "FETCH_REPORT.json"
    old = json.loads(report_path.read_bytes())
    assert old["date_fetched_utc"] is not None
    report_path.rename(tmp_path / "saved-report.json")
    fetch.run("openscore", fetch.fetch_corpora)
    assert json.loads(report_path.read_bytes())["date_fetched_utc"] is None
    # Give the old report a distinguishable date, independent of clock resolution.
    old["date_fetched_utc"] = "2024-01-02T03:04:05+00:00"
    report_path.write_text(json.dumps(old))
    with monkeypatch.context() as offline:
        offline.setenv("GIT_ALLOW_PROTOCOL", "")
        fetch.run("openscore", fetch.fetch_corpora)
    same = json.loads(report_path.read_bytes())
    assert same["date_fetched_utc"] == old["date_fetched_utc"]
    assert same["corpora"]["StringQuartets"]["checkout_sha256"] == first.checkout_sha256
    assert same["corpora"]["StringQuartets"]["tree"] == first.tree
    subprocess.run(["sha256sum", "--check", "--status", "SHA256SUMS"], cwd=root, check=True)
    payload = [
        p for p in root.rglob("*") if p.is_file() and p not in (report_path, root / ".fetch.lock")
    ]
    assert same["bytes_on_disk"] == sum(p.stat().st_size for p in payload)
    assert sum(same["file_counts_by_type"].values()) == len(payload)
    monkeypatch.setitem(fetch.CORPORA, "StringQuartets", second)
    fetch.run("openscore", fetch.fetch_corpora)
    updated = json.loads(report_path.read_bytes())
    assert updated["date_fetched_utc"] != old["date_fetched_utc"]
    assert updated["corpora"]["StringQuartets"]["checkout_sha256"] == second.checkout_sha256


def test_orchestra_file_ids_use_dataset_relative_paths(tmp_path, monkeypatch):
    corpus = tmp_path / "Orchestra"
    score = corpus / "data/composer/work/1/score.mxl"
    score.parent.mkdir(parents=True)
    with ZipFile(score, "w") as archive:
        archive.writestr(
            "META-INF/container.xml", '<container><rootfile full-path="main.xml"/></container>'
        )
        archive.writestr(
            "main.xml",
            "<score-partwise><identification><source>IMSLP #42</source>"
            "</identification></score-partwise>",
        )
    fetch.git(corpus, "init", "-q")
    fetch.git(corpus, "add", "data")
    monkeypatch.setattr(fetch, "score_catalogue", lambda *_: {})
    assert fetch.inventory(corpus)["embedded_orchestra_imslp_ids"] == {
        "Orchestra/data/composer/work/1/score.mxl": "#42",
    }
