import importlib.util
import io
import tarfile
from pathlib import Path

import pytest

spec = importlib.util.spec_from_file_location(
    "olimpic", Path(__file__).resolve().parents[2] / "scripts/fetch/olimpic.py"
)
fetch = importlib.util.module_from_spec(spec)
spec.loader.exec_module(fetch)


def test_published_urls():
    assert fetch.asset_url(fetch.SOURCES).endswith(
        "/releases/download/datasets/olimpic-1.0-sources-for-scanned.2024-02-12.tar.gz.tgz"
    )
    with pytest.raises(ValueError):
        fetch.asset_url("unexpected")


def test_size_guard():
    fetch.check_size([1, fetch.LIMIT - 1])
    for sizes in ([2, fetch.LIMIT - 1], [], [None], [0]):
        with pytest.raises(ValueError):
            fetch.check_size(sizes)


def test_skip_requires_size_and_checksum(tmp_path, monkeypatch):
    path = tmp_path / fetch.SCANNED
    path.write_bytes(b"abc")
    checks = {"md5": "900150983cd24fb0d6963f7d28e17f72"}
    assert fetch.complete(path, 3, checks)
    assert not fetch.complete(path, 4, checks)
    assert not fetch.complete(path, 3, {"md5": "0" * 32})
    monkeypatch.setattr(fetch.subprocess, "run", lambda *a, **k: pytest.fail("downloaded again"))
    fetch.download(path, 3, checks)


def test_resume_partial(tmp_path, monkeypatch):
    path = tmp_path / fetch.SCANNED
    part = path.with_name(path.name + ".part")
    part.write_bytes(b"a")

    def resume(args, check):
        assert args[args.index("--continue-at") + 1] == "-"
        with part.open("ab") as out:
            out.write(b"bc")

    monkeypatch.setattr(fetch.subprocess, "run", resume)
    fetch.download(path, 3, {"md5": "900150983cd24fb0d6963f7d28e17f72"})
    assert path.read_bytes() == b"abc"


def test_reject_unsafe_member(tmp_path):
    archive = tmp_path / "test.tgz"
    with tarfile.open(archive, "w:gz") as tar:
        tar.addfile(tarfile.TarInfo("../outside"), io.BytesIO())
    with pytest.raises(ValueError, match="Unsafe"):
        fetch.unpack(archive, tmp_path)
