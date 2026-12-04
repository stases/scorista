import hashlib
import importlib.util
import io
from pathlib import Path

import pytest


SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "fetch" / "layout_detector_weights.py"
spec = importlib.util.spec_from_file_location("layout_detector_weights", SCRIPT)
fetch = importlib.util.module_from_spec(spec)
spec.loader.exec_module(fetch)

PAYLOAD = b"example release asset"
DIGEST = hashlib.sha256(PAYLOAD).hexdigest()


def test_release_url():
    assert fetch.asset_url() == "https://github.com/v-dvorak/omr-layout-analysis/releases/download/ola-v1.0/ola-layout-analysis-1.0-2024-10-10.pt"


@pytest.mark.parametrize("size", [0, -1, None, 10_000_000_001])
def test_size_guard(size):
    with pytest.raises(ValueError):
        fetch.check_size(size)


def test_size_limit_inclusive():
    fetch.check_size(10_000_000_000)


def test_skip_requires_size_and_checksum(tmp_path, monkeypatch):
    path = tmp_path / "asset"
    assert not fetch.is_complete(path, len(PAYLOAD), DIGEST)
    path.write_bytes(b"x" * len(PAYLOAD))
    assert not fetch.is_complete(path, len(PAYLOAD), DIGEST)
    path.write_bytes(PAYLOAD)
    assert not fetch.is_complete(path, len(PAYLOAD) + 1, DIGEST)
    monkeypatch.setattr(fetch, "urlopen", lambda *a, **k: pytest.fail("unnecessary GET"))
    assert fetch.download(path, len(PAYLOAD), DIGEST) == DIGEST


@pytest.mark.parametrize("ranges_supported", [True, False])
def test_resume(tmp_path, monkeypatch, ranges_supported):
    path = tmp_path / "asset"
    partial = path.with_suffix(".part")
    partial.write_bytes(PAYLOAD[:4])

    def response(request, timeout):
        assert request.get_header("Range") == "bytes=4-"
        stream = io.BytesIO(PAYLOAD[4:] if ranges_supported else PAYLOAD)
        stream.status = 206 if ranges_supported else 200
        stream.headers = {"Content-Range": f"bytes 4-{len(PAYLOAD) - 1}/{len(PAYLOAD)}"}
        return stream

    monkeypatch.setattr(fetch, "urlopen", response)
    assert fetch.download(path, len(PAYLOAD), DIGEST) == DIGEST
    assert path.read_bytes() == PAYLOAD
    assert not partial.exists()


def test_corrupt_response_is_never_promoted(tmp_path, monkeypatch):
    stream = io.BytesIO(b"x" * len(PAYLOAD))
    stream.status = 200
    stream.headers = {}
    monkeypatch.setattr(fetch, "urlopen", lambda *a, **k: stream)
    path = tmp_path / "asset"
    with pytest.raises(ValueError, match="SHA-256 mismatch"):
        fetch.download(path, len(PAYLOAD), DIGEST)
    assert not path.exists()
