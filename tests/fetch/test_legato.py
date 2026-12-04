"""Use the dependencies declared by either LEGATO entry point for these offline tests."""

import io
import json
import os
from dataclasses import replace
from types import SimpleNamespace

import legato as fetch
import pytest


@pytest.fixture(autouse=True)
def available_space(monkeypatch):
    monkeypatch.setattr(
        fetch.shutil, "disk_usage", lambda root: SimpleNamespace(free=100_000_000_000)
    )


@pytest.mark.parametrize(
    ("name", "repo", "revision"),
    [
        ("legato_lieder", "OpenScore-Lieder", "23aeec1819f459e22fc27e1950b19a8e5187fc33"),
        ("legato_quartets", "OpenScore-StringQuartets", "c5b16c487329bb5af9236b723d8a2a00389a3512"),
    ],
)
def test_pinned_url(name, repo, revision):
    dataset = fetch.DATASETS[name]
    assert dataset.file_url("data/a b.parquet") == (
        f"https://huggingface.co/datasets/guang-yang/{repo}/resolve/{revision}/data/a%20b.parquet"
    )
    for filename in ("/data/test.parquet", "../data.parquet", "README.md"):
        with pytest.raises(ValueError):
            dataset.file_url(filename)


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
    message = fetch.gated_message(fetch.DATASETS["legato_lieder"], 403)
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
    from huggingface_hub.errors import HfHubHTTPError
    from requests import Response

    response = Response()
    response.status_code = 403

    def deny(*args):
        raise HfHubHTTPError("forbidden", response=response)

    monkeypatch.setattr(fetch, "download", deny)
    dataset = fetch.DATASETS["legato_lieder"]
    with pytest.raises(SystemExit) as failure:
        fetch.fetch(dataset, tmp_path)
    assert str(failure.value) == fetch.gated_message(dataset, 403)
    report = json.loads((tmp_path / "FETCH_REPORT.json").read_text())
    assert report["status"] == "access_denied"
    assert report["http_status"] == 403
    assert report["date_fetched_utc"] is None
    assert report["bytes_on_disk"] == 0


def tiny_parquet(path, filename):
    import pyarrow as pa
    import pyarrow.parquet as pq
    from PIL import Image

    png = io.BytesIO()
    Image.new("L", (4, 3)).save(png, format="PNG")
    image = {"bytes": png.getvalue(), "path": None}
    row = {
        "filename": filename,
        "musicxml": "<score/>",
        "image_imslp": image,
        "image_mscore": image,
    }
    path.parent.mkdir(parents=True)
    pq.write_table(pa.Table.from_pylist([row]), path)
    return png.getvalue()


@pytest.mark.parametrize(
    ("name", "filename"),
    [
        ("legato_quartets", "IMSLP04047-Schubert_DeathAndTheMaiden 3"),
        ("legato_lieder", "song page 1"),
    ],
)
def test_complete_shard_unpacks_offline(tmp_path, monkeypatch, name, filename):
    archive = tmp_path / "archives" / fetch.SHARD
    png = tiny_parquet(archive, filename)
    dataset = replace(
        fetch.DATASETS[name], size=archive.stat().st_size, sha256=fetch.digest(archive)
    )
    monkeypatch.setattr(
        fetch, "download", lambda *a: pytest.fail("contacted Hub for complete shard")
    )
    monkeypatch.setattr(
        fetch.shutil, "disk_usage", lambda _: pytest.fail("space check for complete shard")
    )
    report_path = tmp_path / "FETCH_REPORT.json"
    old_date = "2024-01-02T03:04:05+00:00"
    report_path.write_text(json.dumps({"date_fetched_utc": old_date}))
    (tmp_path / ".fetch.lock").write_bytes(b"lock")
    fetch.fetch(dataset, tmp_path)
    os.utime(archive, (1, 1))
    fetch.fetch(dataset, tmp_path)
    report = json.loads(report_path.read_bytes())
    record = json.loads((tmp_path / "pages.jsonl").read_bytes())
    assert record["shard"] == archive.relative_to(tmp_path).as_posix()
    assert record["filename"] == filename
    assert (tmp_path / record["musicxml"]).read_bytes() == b"<score/>"
    assert (
        (tmp_path / record["image_imslp"]).read_bytes()
        == (tmp_path / record["image_mscore"]).read_bytes()
        == png
    )
    assert report["date_fetched_utc"] == old_date
    paths = [archive, tmp_path / "pages.jsonl", *(tmp_path / "pages").glob("*/*")]
    counts = {".jsonl": 1, ".musicxml": 1, ".parquet": 1, ".png": 2}
    if dataset.index_works:
        works = tmp_path / "works.tsv"
        assert works.read_text().splitlines() == [
            "filename\timslp_file_id\twork",
            filename + "\tIMSLP04047\tSchubert_DeathAndTheMaiden",
        ]
        paths.append(works)
        counts[".tsv"] = 1
    assert report["file_counts_by_type"] == counts
    assert report["bytes_on_disk"] == sum(p.stat().st_size for p in paths)


def test_hub_metadata_optional(monkeypatch, tmp_path):
    import huggingface_hub as hub
    from requests.exceptions import ConnectionError

    def unavailable(*a, **k):
        raise ConnectionError("offline")

    dataset = fetch.DATASETS["legato_lieder"]
    monkeypatch.setattr(hub, "HfApi", lambda: SimpleNamespace(dataset_info=unavailable))
    transfers = []
    monkeypatch.setattr(hub, "hf_hub_download", lambda *a, **k: transfers.append((a, k)))
    fetch.download(dataset, tmp_path)
    assert transfers == [
        (
            (dataset.repo, fetch.SHARD),
            {
                "repo_type": "dataset",
                "revision": dataset.revision,
                "local_dir": tmp_path,
                "force_download": False,
            },
        )
    ]
