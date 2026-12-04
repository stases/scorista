"""Offline tests for the pinned DeepScoresV2 dense fetch."""

import hashlib
import importlib.util
import io
import json
import shutil
import tarfile
from datetime import UTC, datetime
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / "scripts/fetch/deepscores_v2_dense.py"
spec = importlib.util.spec_from_file_location("deepscores_fetch", SCRIPT)
fetcher = importlib.util.module_from_spec(spec)
spec.loader.exec_module(fetcher)


def test_archive_url():
    assert fetcher.archive_url() == "https://zenodo.org/records/4012193/files/ds2_dense.tar.gz"


def test_size_boundary():
    fetcher.check_size(10_000_000_000)
    for size in (0, -1, 10_000_000_001):
        with pytest.raises(ValueError, match="10 GB"):
            fetcher.check_size(size)


@pytest.fixture
def release(monkeypatch):
    payload = b"example archive"
    monkeypatch.setattr(fetcher, "SIZE", len(payload))
    monkeypatch.setattr(fetcher, "MD5", hashlib.md5(payload).hexdigest())
    monkeypatch.setattr(fetcher, "SHA256", hashlib.sha256(payload).hexdigest())
    return payload


def test_checksum_and_skip_complete(tmp_path, monkeypatch, release):
    archive = tmp_path / fetcher.ARCHIVE
    archive.write_bytes(release)
    monkeypatch.setattr(fetcher, "urlopen", lambda *a, **k: pytest.fail("unexpected download"))
    assert fetcher.fetch(tmp_path) == archive
    archive.write_bytes(b"X" + release[1:])
    assert not fetcher.complete(archive)
    archive.write_bytes(release[:-1])
    assert not fetcher.complete(archive)


@pytest.mark.parametrize("status", [200, 206])
def test_resume_or_restart(tmp_path, monkeypatch, release, status):
    partial = tmp_path / (fetcher.ARCHIVE + ".part")
    partial.write_bytes(release[:5])

    def respond(request, **kwargs):
        assert request.get_header("Range") == "bytes=5-"
        body = release[5:] if status == 206 else release
        response = io.BytesIO(body)
        response.status = status
        response.headers = {
            "Content-Length": str(len(body)),
            "Content-Range": f"bytes 5-{len(release) - 1}/{len(release)}",
        }
        return response

    monkeypatch.setattr(fetcher, "urlopen", respond)
    before = datetime.now(UTC)
    assert fetcher.fetch(tmp_path).read_bytes() == release
    date = (tmp_path / "FETCHED_UTC").read_text().strip()
    assert before <= datetime.fromisoformat(date) <= datetime.now(UTC)


@pytest.mark.parametrize("with_length", [True, False], ids=["content-length", "stream-overrun"])
def test_reject_oversized_response(tmp_path, monkeypatch, release, with_length):
    body = release + b"x"
    response = io.BytesIO(body)
    response.status = 200
    response.headers = {"Content-Length": str(len(body))} if with_length else {}
    monkeypatch.setattr(fetcher, "urlopen", lambda *a, **k: response)
    with pytest.raises(
        ValueError, match="server announced" if with_length else "exceeds the pinned"
    ):
        fetcher.fetch(tmp_path)
    assert not (tmp_path / fetcher.ARCHIVE).exists()
    part = tmp_path / (fetcher.ARCHIVE + ".part")
    if with_length:
        assert not part.exists()
    else:
        assert part.read_bytes() == b""


def test_check_space_boundary(tmp_path, monkeypatch):
    usage = shutil.disk_usage(tmp_path)._replace(free=20)
    monkeypatch.setattr(shutil, "disk_usage", lambda _: usage)
    fetcher.check_space(tmp_path, 20)
    with pytest.raises(ValueError, match="Insufficient space"):
        fetcher.check_space(tmp_path, 21)


def test_fetch_checks_remaining_bytes(tmp_path, monkeypatch, release):
    (tmp_path / (fetcher.ARCHIVE + ".part")).write_bytes(release[:5])
    requests = []

    def check(root, needed):
        requests.append((root, needed))
        raise ValueError("Insufficient space")

    monkeypatch.setattr(fetcher, "check_space", check)
    with pytest.raises(ValueError, match="Insufficient space"):
        fetcher.fetch(tmp_path)
    assert requests == [(tmp_path, len(release) - 5)]


def test_offline_fetch_preserves_unknown_date(tmp_path, monkeypatch, release):
    archive = tmp_path / fetcher.ARCHIVE
    archive.write_bytes(release)
    monkeypatch.setattr(fetcher, "urlopen", lambda *a, **k: pytest.fail("unexpected network call"))
    dates = []
    monkeypatch.setattr(fetcher, "write_inventory", lambda root, path, date: dates.append(date))
    fetcher.fetch_dataset(tmp_path)
    assert dates == [None]
    assert not (tmp_path / "FETCHED_UTC").exists()


def test_migrate_date_from_existing_report(tmp_path):
    date = "2026-12-04T00:01:02+00:00"
    report = tmp_path / "FETCH_REPORT.json"
    report.write_text(json.dumps({"date_fetched_utc": date}))
    assert fetcher.fetch_date(tmp_path, marker="FETCHED_UTC") == date
    report.write_text("{}")
    assert fetcher.fetch_date(tmp_path, marker="FETCHED_UTC") == date


def test_unpack_repairs_truncation_and_skips_complete(tmp_path, monkeypatch):
    tarpath = tmp_path / fetcher.ARCHIVE
    name = "ds2_dense/images/example.png"
    with tarfile.open(tarpath, "w:gz") as tar:
        member = tarfile.TarInfo(name)
        member.size = 3
        tar.addfile(member, io.BytesIO(b"abc"))
    monkeypatch.chdir(tmp_path)
    (path,) = fetcher.unpack(tarpath, Path("."))
    assert path == tmp_path / name
    mtime = path.stat().st_mtime_ns
    fetcher.unpack(tarpath, tmp_path)
    assert path.stat().st_mtime_ns == mtime
    path.write_bytes(b"a")
    fetcher.unpack(tarpath, tmp_path)
    assert path.read_bytes() == b"abc"


@pytest.mark.parametrize(
    "name, kind, message",
    [
        ("../x", tarfile.REGTYPE, "Unsafe archive path"),
        ("/x", tarfile.REGTYPE, "Unsafe archive path"),
        ("link", tarfile.SYMTYPE, "Unsupported archive entry"),
    ],
)
def test_reject_unsafe_members(tmp_path, name, kind, message):
    root = tmp_path / "dataset"
    root.mkdir()
    archive = tmp_path / fetcher.ARCHIVE
    with tarfile.open(archive, "w:gz") as tar:
        member = tarfile.TarInfo(name)
        member.type = kind
        if kind == tarfile.SYMTYPE:
            member.linkname = "../x"
        tar.addfile(member)
    with pytest.raises(ValueError, match=message):
        fetcher.unpack(archive, root)
    assert not list(root.iterdir())
    assert not (tmp_path / "x").exists()


def test_positions_and_class_mapping(tmp_path):
    path = tmp_path / "split.json"
    classes = {
        "1": {"name": "noteheadBlackOnLine", "annotation_set": "deepscores"},
        "2": {"name": "stem", "annotation_set": "deepscores"},
        "3": {"name": "rest", "annotation_set": "deepscores"},
        "4": {"name": "notehead", "annotation_set": "muscima++"},
    }
    path.write_text(
        json.dumps(
            {
                "annotation_sets": ["muscima++", "deepscores"],
                "categories": classes,
                "images": [{"id": 0}],
                "annotations": {
                    "a": {"cat_id": ["4", "1"], "comments": "instance:#000;rel_position:-3;"},
                    "b": {"cat_id": ["4", "1"], "comments": "instance:#001;"},
                    "c": {"cat_id": ["4", "2"], "comments": "rel_position:0;"},
                },
            }
        )
    )
    stats, declared, observed = fetcher.split_stats(path)
    assert set(declared) == {"1", "2", "3"}
    assert observed == {"1", "2"}
    assert stats == {
        "image_records": 1,
        "annotations": 3,
        "noteheads": 2,
        "with_rel_position": 2,
        "noteheads_with_rel_position": 1,
        "rel_position_range": {"all": [-3, 0], "noteheads": [-3, -3]},
    }
