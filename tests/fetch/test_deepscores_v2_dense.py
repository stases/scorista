"""Offline tests for the pinned DeepScoresV2 dense fetch."""
import hashlib
import importlib.util
import io
import json
from pathlib import Path
import tarfile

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
    monkeypatch.setattr(fetcher, "check_space", lambda *_: None)
    return payload


def test_checksum_and_skip_complete(tmp_path, monkeypatch, release):
    archive = tmp_path / fetcher.ARCHIVE
    archive.write_bytes(release)
    monkeypatch.setattr(fetcher, "urlopen", lambda *a, **k: pytest.fail("unexpected download"))
    assert fetcher.fetch(tmp_path) == archive
    archive.write_bytes(b"X" + release[1:])
    assert not fetcher.complete(archive, len(release), fetcher.MD5)
    archive.write_bytes(release[:-1])
    assert not fetcher.complete(archive, len(release), fetcher.MD5)


@pytest.mark.parametrize("status", [200, 206])
def test_resume_or_restart(tmp_path, monkeypatch, release, status):
    partial = tmp_path / (fetcher.ARCHIVE + ".part")
    partial.write_bytes(release[:5])

    def respond(request, **kwargs):
        assert request.get_header("Range") == "bytes=5-"
        body = release[5:] if status == 206 else release
        response = io.BytesIO(body)
        response.status = status
        response.headers = {"Content-Length": str(len(body)),
                            "Content-Range": f"bytes 5-{len(release)-1}/{len(release)}"}
        return response

    monkeypatch.setattr(fetcher, "urlopen", respond)
    assert fetcher.fetch(tmp_path).read_bytes() == release


def test_size_guard_precedes_transfer(tmp_path, monkeypatch):
    monkeypatch.setattr(fetcher, "SIZE", fetcher.LIMIT + 1)
    monkeypatch.setattr(fetcher, "urlopen", lambda *a, **k: pytest.fail("unexpected download"))
    with pytest.raises(ValueError, match="10 GB"):
        fetcher.fetch(tmp_path)
    assert not list(tmp_path.iterdir())


def test_unpack_repairs_truncation_and_skips_complete(tmp_path, monkeypatch):
    monkeypatch.setattr(fetcher, "check_space", lambda *_: None)
    tarpath = tmp_path / fetcher.ARCHIVE
    name = "ds2_dense/images/example.png"
    with tarfile.open(tarpath, "w:gz") as tar:
        member = tarfile.TarInfo(name)
        member.size = 3
        tar.addfile(member, io.BytesIO(b"abc"))
    (path,) = fetcher.unpack(tarpath, tmp_path)
    assert path == tmp_path / name
    mtime = path.stat().st_mtime_ns
    fetcher.unpack(tarpath, tmp_path)
    assert path.stat().st_mtime_ns == mtime
    path.write_bytes(b"a")
    fetcher.unpack(tarpath, tmp_path)
    assert path.read_bytes() == b"abc"


def test_positions_and_class_mapping(tmp_path):
    path = tmp_path / "split.json"
    classes = {"1": {"name": "noteheadBlackOnLine", "annotation_set": "deepscores"},
               "2": {"name": "stem", "annotation_set": "deepscores"},
               "3": {"name": "rest", "annotation_set": "deepscores"},
               "4": {"name": "notehead", "annotation_set": "muscima++"}}
    path.write_text(json.dumps({
        "annotation_sets": ["muscima++", "deepscores"], "categories": classes,
        "images": [{"id": 0}], "annotations": {
            "a": {"cat_id": ["4", "1"], "comments": "instance:#000;rel_position:-3;"},
            "b": {"cat_id": ["4", "1"], "comments": "instance:#001;"},
            "c": {"cat_id": ["4", "2"], "comments": "rel_position:0;"},
        },
    }))
    stats, declared, observed = fetcher.split_stats(path)
    assert set(declared) == {"1", "2", "3"}
    assert observed == {"1", "2"}
    assert stats == {"image_records": 1, "annotations": 3, "noteheads": 2,
                     "with_rel_position": 2, "noteheads_with_rel_position": 1,
                     "rel_position_range": {"all": [-3, 0], "noteheads": [-3, -3]}}
