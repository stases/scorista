import hashlib
import io
import json
import os
from datetime import UTC, datetime
from urllib.error import URLError

import _common as common
import layout_detector_weights as weights
import pytest

PAYLOAD = b"example release asset"
ASSET = common.Asset("model.pt", len(PAYLOAD), hashlib.sha256(PAYLOAD).hexdigest(), 123)
ARGS = b"model: test\n"
ARGS_ASSET = common.Asset("args.yaml", len(ARGS), hashlib.sha256(ARGS).hexdigest())


def stream(body, status=200, **headers):
    response = io.BytesIO(body)
    response.status = status
    response.headers = headers
    return response


def test_skip_requires_size_and_checksum(tmp_path):
    path = tmp_path / ASSET.name
    assert not common.is_complete(path, ASSET.size, ASSET.sha256)
    path.write_bytes(b"x" * ASSET.size)
    assert not common.is_complete(path, ASSET.size, ASSET.sha256)
    path.write_bytes(PAYLOAD)
    assert not common.is_complete(path, ASSET.size + 1, ASSET.sha256)
    assert common.is_complete(path, ASSET.size, ASSET.sha256)


@pytest.mark.parametrize("ranges_supported", [True, False])
def test_resume(tmp_path, monkeypatch, ranges_supported):
    path = tmp_path / ASSET.name
    partial = tmp_path / "model.pt.part"
    partial.write_bytes(PAYLOAD[:4])

    def response(request, timeout):
        assert request.get_header("Range") == "bytes=4-"
        if ranges_supported:
            return stream(
                PAYLOAD[4:], 206, **{"Content-Range": f"bytes 4-{ASSET.size - 1}/{ASSET.size}"}
            )
        return stream(PAYLOAD)

    monkeypatch.setattr(common, "urlopen", response)
    common.download(path, partial, "https://example.org/model.pt", ASSET)
    assert path.read_bytes() == PAYLOAD
    assert not partial.exists()


@pytest.mark.parametrize(
    ("body", "status", "headers", "error"),
    [
        (b"x" * ASSET.size, 200, {}, "SHA-256 mismatch"),
        (PAYLOAD, 206, {"Content-Range": "bytes 5-7/8"}, "Unexpected byte range"),
        (PAYLOAD, 200, {"Content-Length": "999"}, "Response size differs"),
        (PAYLOAD + b"x", 200, {}, "exceeded advertised size"),
        (PAYLOAD[:-1], 200, {}, "Incomplete download"),
    ],
)
def test_invalid_response_is_never_promoted(tmp_path, monkeypatch, body, status, headers, error):
    monkeypatch.setattr(common, "urlopen", lambda *a, **k: stream(body, status, **headers))
    path = tmp_path / ASSET.name
    with pytest.raises(ValueError, match=error):
        common.download(path, tmp_path / "model.pt.part", "https://example.org/model.pt", ASSET)
    assert not path.exists()


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("size", 3),
        ("browser_download_url", "wrong"),
        ("id", 1),
        ("digest", "sha256:wrong"),
    ],
)
def test_fetch_rejects_changed_metadata(tmp_path, monkeypatch, field, value):
    url = f"https://github.com/{weights.REPO}/releases/download/{weights.TAG}/{ASSET.name}"
    entry = dict(name=ASSET.name, size=ASSET.size, id=ASSET.asset_id, browser_download_url=url)
    entry[field] = value

    def metadata_only(request, timeout):
        assert isinstance(request, str)
        return stream(json.dumps({"assets": [entry]}).encode())

    monkeypatch.setattr(weights, "CHECKPOINT", ASSET)
    monkeypatch.setattr(common, "urlopen", metadata_only)
    with pytest.raises(ValueError, match="pin"):
        weights.fetch(tmp_path)
    assert not (tmp_path / ASSET.name).exists()


def test_fetch_missing_args_then_offline(tmp_path, monkeypatch):
    monkeypatch.setenv("SCORISTA_DATA", str(tmp_path))
    monkeypatch.setattr(weights, "CHECKPOINT", ASSET)
    monkeypatch.setattr(weights, "TRAINING_ARGS", ARGS_ASSET)
    root = tmp_path / weights.DATASET
    root.mkdir()
    (root / ASSET.name).write_bytes(PAYLOAD)
    date = "2024-01-02T03:04:05+00:00"
    report = root / "FETCH_REPORT.json"
    report.write_text(json.dumps({"sha256": {ASSET.name: ASSET.sha256}, "date_fetched_utc": date}))

    def only_args(request, timeout):
        if isinstance(request, str):
            raise URLError("rate limited")
        assert (
            request.full_url
            == f"https://github.com/{weights.REPO}/releases/download/{weights.TAG}/args.yaml"
        )
        return stream(ARGS)

    monkeypatch.setattr(common, "urlopen", only_args)
    start = datetime.now(UTC)
    weights.main()
    first = json.loads(report.read_bytes())
    assert first["date_fetched_utc"] == first["asset_fetch_dates_utc"][ASSET.name] == date
    assert (
        start
        <= datetime.fromisoformat(first["asset_fetch_dates_utc"][ARGS_ASSET.name])
        <= datetime.now(UTC)
    )
    assert first["sha256"] == {ASSET.name: ASSET.sha256, ARGS_ASSET.name: ARGS_ASSET.sha256}
    assert (
        root / "SHA256SUMS"
    ).read_text() == f"{ASSET.sha256}  model.pt\n{ARGS_ASSET.sha256}  args.yaml\n"
    assert first["file_counts_per_type"] == {".pt": 1, ".yaml": 1}
    assert first["downloaded_bytes"] == first["bytes_on_disk"] == len(PAYLOAD) + len(ARGS)

    os.utime(root / ARGS_ASSET.name, (1, 1))
    monkeypatch.setattr(common, "urlopen", lambda *a, **k: pytest.fail("unexpected network call"))
    weights.main()
    assert json.loads(report.read_bytes()) == first


def test_release_url():
    assert (
        f"https://github.com/{weights.REPO}/releases/download/{weights.TAG}/{weights.CHECKPOINT.name}"
        == "https://github.com/v-dvorak/omr-layout-analysis/releases/download/ola-v1.0/ola-layout-analysis-1.0-2024-10-10.pt"
    )


def test_unknown_date_is_filled_on_first_witnessed_download(tmp_path, monkeypatch):
    path = tmp_path / ASSET.name
    path.write_bytes(PAYLOAD)
    monkeypatch.setattr(common, "urlopen", lambda *a, **k: pytest.fail("unexpected network call"))
    first = common.fetch_assets(tmp_path, weights.REPO, weights.TAG, [ASSET])
    assert first["date_fetched_utc"] is None

    path.write_bytes(b"bad")
    monkeypatch.setattr(common, "release_metadata", lambda url: None)
    monkeypatch.setattr(common, "urlopen", lambda *a, **k: stream(PAYLOAD))
    start = datetime.now(UTC)
    repaired = common.fetch_assets(tmp_path, weights.REPO, weights.TAG, [ASSET])
    assert start <= datetime.fromisoformat(repaired["date_fetched_utc"]) <= datetime.now(UTC)
