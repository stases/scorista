import importlib.util
from pathlib import Path

import pytest

spec = importlib.util.spec_from_file_location(
    "legato_quartets", Path(__file__).resolve().parents[2] / "scripts/fetch/legato_quartets.py"
)
fetch = importlib.util.module_from_spec(spec)
spec.loader.exec_module(fetch)


def test_pinned_url():
    assert fetch.file_url("data/a b.parquet") == (
        "https://huggingface.co/datasets/guang-yang/OpenScore-StringQuartets/resolve/"
        "c5b16c487329bb5af9236b723d8a2a00389a3512/data/a%20b.parquet"
    )
    for name in ("/data/test.parquet", "../data.parquet", "README.md"):
        with pytest.raises(ValueError):
            fetch.file_url(name)


def test_size_guard():
    fetch.check_size([1, fetch.LIMIT - 1])
    for sizes in ([2, fetch.LIMIT - 1], [], [None], [0]):
        with pytest.raises(ValueError):
            fetch.check_size(sizes)


def test_skip_requires_verified_shard(tmp_path):
    path = tmp_path / "train.parquet"
    sha = "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"
    assert not fetch.complete(path, 3, sha)
    path.write_bytes(b"ab")
    assert not fetch.complete(path, 3, sha)
    path.write_bytes(b"abd")
    assert not fetch.complete(path, 3, sha)
    path.write_bytes(b"abc")
    assert fetch.complete(path, 3, sha)


def test_both_gate_pages():
    message = fetch.gated_message(403)
    assert "HTTP 403" in message
    for page in ("OpenScore-Lieder", "OpenScore-StringQuartets"):
        assert "https://huggingface.co/datasets/guang-yang/" + page in message


def test_repeated_unpack_write(tmp_path):
    path = tmp_path / "score.musicxml"
    fetch.write_bytes(path, b"<score/>")
    mtime = path.stat().st_mtime_ns
    fetch.write_bytes(path, b"<score/>")
    assert path.stat().st_mtime_ns == mtime
    fetch.write_bytes(path, b"<new/>")
    assert path.read_bytes() == b"<new/>"


def test_denied_writes_blocked_report(tmp_path, monkeypatch):
    import json
    import sys
    from types import ModuleType, SimpleNamespace

    class Denied(Exception):
        response = SimpleNamespace(status_code=403)

    shard = SimpleNamespace(rfilename="train.parquet", size=1, lfs=SimpleNamespace(sha256="0" * 64))
    info = SimpleNamespace(siblings=[shard], card_data=SimpleNamespace(license="cc-by-4.0"))
    hub = ModuleType("huggingface_hub")
    hub.HfApi = lambda: SimpleNamespace(dataset_info=lambda *args, **kwargs: info)

    def deny(url):
        raise Denied()

    hub.get_hf_file_metadata = deny
    hub.hf_hub_download = lambda *a, **k: pytest.fail("downloaded after denial")
    errors = ModuleType("huggingface_hub.errors")
    errors.HfHubHTTPError = Denied
    monkeypatch.setitem(sys.modules, "huggingface_hub", hub)
    monkeypatch.setitem(sys.modules, "huggingface_hub.errors", errors)
    with pytest.raises(SystemExit) as failure:
        fetch.fetch(tmp_path)
    assert str(failure.value) == fetch.gated_message(403)
    report = json.loads((tmp_path / "FETCH_REPORT.json").read_text())
    assert report["status"] == "access_denied"
    assert report["http_status"] == 403
    assert report["date_fetched_utc"] is None
    assert report["bytes_on_disk"] == 0
