import hashlib
import importlib.util
import io
import zipfile
from pathlib import Path

import pytest


SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "fetch" / "audiolabs_v2.py"
spec = importlib.util.spec_from_file_location("audiolabs_v2", SCRIPT)
fetch = importlib.util.module_from_spec(spec)
spec.loader.exec_module(fetch)

PAYLOAD = b"example release asset"
DIGEST = hashlib.sha256(PAYLOAD).hexdigest()


def test_release_url():
    assert fetch.asset_url() == "https://github.com/apacha/OMR-Datasets/releases/download/datasets/AudioLabs_v2.zip"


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


def test_unpack_repairs_corrupt_member_and_skips_intact_member(tmp_path):
    archive = tmp_path / "release.zip"
    dest = tmp_path / "unpacked"
    with zipfile.ZipFile(archive, "w") as z:
        z.writestr("a/score", b"score")
        z.writestr("b/boxes", b"boxes")
    fetch.unpack(archive, dest)
    stamp = (dest / "a/score").stat().st_mtime_ns
    (dest / "b/boxes").write_bytes(b"wrong")
    fetch.unpack(archive, dest)
    assert (dest / "b/boxes").read_bytes() == b"boxes"
    assert (dest / "a/score").stat().st_mtime_ns == stamp


def test_annotation_inventory_counts_each_coco_box_once(tmp_path):
    import json

    coco = tmp_path / "coco"
    coco.mkdir()
    img = tmp_path / "score/img"
    img.mkdir(parents=True)
    (img / "page.png").touch()
    (coco / "all_annotations.json").write_text(json.dumps({
        "info": {"version": "2.2"},
        "images": [{"id": 3, "file_name": "page.png", "license": 2}],
        "categories": [{"id": "1", "name": "stave"}],
        "licenses": [{"id": "2", "name": "test license"}],
        "annotations": [{"image_id": 3, "category_id": 1}] * 2,
    }))
    inventory = fetch.annotation_inventory(tmp_path)
    assert inventory["page_images"] == inventory["pages_with_boxes"] == 1
    assert inventory["boxes_per_class"] == {"stave": 2}
    assert inventory["image_counts_by_license_id"] == {2: 1}
    (img / "extra.png").touch()
    with pytest.raises(ValueError, match="Page images"):
        fetch.annotation_inventory(tmp_path)
