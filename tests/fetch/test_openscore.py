"""Offline checks for the fetch plan and resumable object selection."""
import importlib.util
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / "scripts/fetch/openscore.py"
spec = importlib.util.spec_from_file_location("openscore", SCRIPT)
fetch = importlib.util.module_from_spec(spec)
spec.loader.exec_module(fetch)


@pytest.mark.parametrize("snapshot", fetch.CORPORA.values())
def test_source_url(snapshot):
    assert fetch.source_url(snapshot.repo) == f"https://github.com/{snapshot.repo}.git"
    assert len(bytes.fromhex(snapshot.revision)) == 20


def test_total_size_guard():
    assert fetch.check_size([9_000_000_000, 1_000_000_000]) == 10_000_000_000
    with pytest.raises(ValueError, match="exceeds 10 GB"):
        fetch.check_size([9_000_000_000, 1_000_000_001])


def test_archive_checksum(tmp_path):
    archive = tmp_path / "example.pack"
    archive.write_bytes(b"abc")
    expected = "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"
    fetch.verify_checksum(fetch.sha256(archive), expected, archive)
    archive.write_bytes(b"abcx")
    with pytest.raises(ValueError, match="SHA-256 mismatch"):
        fetch.verify_checksum(fetch.sha256(archive), expected, archive)


def test_resume_batches_and_skip_complete():
    objects = ["a", "b", "c", "d"]
    assert list(fetch.missing_batches(objects, {"a"}, 2)) == [["b", "c"], ["d"]]
    assert list(fetch.missing_batches(objects, set(objects))) == []


def test_imslp_file_ids_preserve_padding_and_exclude_work_links():
    refs = {"song": "#01234\xa0", "quartet": "#3456  ", "work": "https://imslp.org/wiki/Work",
            "audio": "", "unknown": "#?"}
    assert fetch.catalogue_file_ids(refs) == {"song": "#01234", "quartet": "#3456"}


@pytest.mark.parametrize("source,expected", [
    ("IMSLP #06303", "#06303"),
    ("https://imslp.org/wiki/Some_work", None),
    ("https://musescore.com/score/5073154", None),
])
def test_embedded_orchestra_imslp_id(tmp_path, source, expected):
    from zipfile import ZipFile

    path = tmp_path / "movement.mxl"
    with ZipFile(path, "w") as archive:
        archive.writestr("META-INF/container.xml",
                         '<container><rootfiles><rootfile full-path="main.xml"/></rootfiles></container>')
        archive.writestr("main.xml", f"<score-partwise><identification><source>{source}</source>"
                         "</identification><part-list/><credit>IMSLP #999</credit></score-partwise>")
    assert fetch.embedded_imslp_id(path) == expected
