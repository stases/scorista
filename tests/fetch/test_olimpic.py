import io
import json
import os
import tarfile
from pathlib import Path
from urllib.error import HTTPError

import olimpic as fetch
import pytest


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


@pytest.mark.parametrize(("name", "kind", "error"), [
    ("../x", tarfile.REGTYPE, "Unsafe"),
    ("/x", tarfile.REGTYPE, "Unsafe"),
    ("link", tarfile.SYMTYPE, "Unsupported"),
    ("hardlink", tarfile.LNKTYPE, "Unsupported"),
    ("pipe", tarfile.FIFOTYPE, "Unsupported"),
])
def test_reject_unsafe_member(tmp_path, name, kind, error):
    archive = tmp_path / "test.tgz"
    with tarfile.open(archive, "w:gz") as tar:
        member = tarfile.TarInfo(name)
        member.type = kind
        if kind in (tarfile.SYMTYPE, tarfile.LNKTYPE):
            member.linkname = "../target"
        tar.addfile(member)
    with pytest.raises(ValueError, match=error):
        fetch.unpack(archive, tmp_path)


def test_complete_archives_offline(tmp_path, monkeypatch):
    monkeypatch.setattr(fetch, "space_for", lambda *args: None)
    monkeypatch.chdir(tmp_path)
    sizes, hashes = {}, {}
    for name in fetch.SIZES:
        path = Path(name)
        with tarfile.open(path, "w:gz") as tar:
            member = tarfile.TarInfo(name + ".txt")
            member.size = 3
            tar.addfile(member, io.BytesIO(b"abc"))
        sizes[name], hashes[name] = path.stat().st_size, fetch.digest(path)
        os.utime(path, (1, 1))

    def no_network(*a, **k):
        pytest.fail("contacted network for a complete archive")

    monkeypatch.setattr(fetch, "urlopen", no_network)
    monkeypatch.setattr(fetch.subprocess, "run", no_network)
    monkeypatch.setattr(fetch, "SIZES", sizes)
    monkeypatch.setattr(fetch, "SHA256", hashes)
    monkeypatch.setattr(fetch, "survey", lambda root: {"file_counts_by_type": {".txt": 2}, "system_triplets": 0})
    report_path = Path("FETCH_REPORT.json")
    date = "2024-02-01T10:00:00+00:00"
    report_path.write_text(json.dumps({"date_fetched_utc": date}))
    Path(".fetch.lock").write_bytes(b"lock")
    fetch.fetch(Path("."))
    report = json.loads(report_path.read_bytes())
    assert all((Path("unpacked") / (name + ".txt")).read_bytes() == b"abc" for name in sizes)
    assert report["date_fetched_utc"] == date
    assert report["bytes_on_disk"] == sum(sizes.values()) + 6
    assert report["file_counts_by_type"] == {".txt": 2, ".tar.gz": 1, ".tar.gz.tgz": 1}


def test_rate_limited_metadata_is_optional(monkeypatch):
    def rate_limited(url, timeout):
        raise HTTPError(url, 403, "rate limited", {}, None)

    monkeypatch.setattr(fetch, "urlopen", rate_limited)
    assert fetch.release_assets() == {}
