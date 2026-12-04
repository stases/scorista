import json
import stat
import zipfile

import _common as common
import audiolabs_v2 as fetch
import pytest


def test_release_url():
    assert (
        f"https://github.com/{fetch.REPO}/releases/download/{fetch.TAG}/{fetch.ARCHIVE.name}"
        == "https://github.com/apacha/OMR-Datasets/releases/download/datasets/AudioLabs_v2.zip"
    )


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
    coco = tmp_path / "coco"
    coco.mkdir()
    img = tmp_path / "score/img"
    img.mkdir(parents=True)
    (img / "page.png").touch()
    (coco / "all_annotations.json").write_text(
        json.dumps(
            {
                "info": {"version": "2.2"},
                "images": [{"id": 3, "file_name": "page.png", "license": 2}],
                "categories": [{"id": "1", "name": "stave"}],
                "licenses": [{"id": "2", "name": "test license"}],
                "annotations": [{"image_id": 3, "category_id": 1, "bbox": [1, 2, 3, 4]}] * 2,
            }
        )
    )
    inventory = fetch.annotation_inventory(tmp_path)
    assert inventory["page_images"] == inventory["pages_with_boxes"] == 1
    assert inventory["boxes_per_class"] == {"stave": 2}
    assert inventory["unique_boxes_per_class"] == {"stave": 1}
    assert inventory["duplicate_boxes"] == inventory["pages_with_duplicate_boxes"] == 1
    assert inventory["image_counts_by_license_id"] == {2: 1}
    (img / "extra.png").touch()
    with pytest.raises(ValueError, match="Page images"):
        fetch.annotation_inventory(tmp_path)


@pytest.mark.parametrize(
    ("name", "mode"),
    [
        ("../x", stat.S_IFREG),
        ("a/../x", stat.S_IFREG),
        ("absolute", stat.S_IFREG),
        ("symlink", stat.S_IFLNK),
        ("fifo", stat.S_IFIFO),
        ("device", stat.S_IFCHR),
    ],
)
def test_reject_unsafe_members(tmp_path, name, mode):
    archive = tmp_path / "release.zip"
    dest = tmp_path / "unpacked"
    # This absolute path is inside dest, so a containment-only check would pass.
    member = zipfile.ZipInfo(str(dest / "x") if name == "absolute" else name)
    member.create_system = 3
    member.external_attr = mode << 16
    with zipfile.ZipFile(archive, "w") as source:
        source.writestr(member, "../x")
    with pytest.raises(ValueError, match="Unsafe archive entry"):
        fetch.unpack(archive, dest)
    assert not dest.exists()
    assert not (tmp_path / "x").exists()


def test_complete_archive_fetch_is_offline(tmp_path, monkeypatch):
    monkeypatch.setenv("SCORISTA_DATA", str(tmp_path))
    root = tmp_path / fetch.DATASET
    root.mkdir()
    archive = root / fetch.ARCHIVE.name
    inventory = json.dumps(
        {
            "info": {"version": "2.2"},
            "images": [],
            "categories": [],
            "annotations": [],
            "licenses": [],
        }
    ).encode()
    with zipfile.ZipFile(archive, "w") as source:
        source.writestr("coco/all_annotations.json", inventory)
    asset = common.Asset(archive.name, archive.stat().st_size, common.digest(archive))
    monkeypatch.setattr(fetch, "ARCHIVE", asset)
    monkeypatch.setattr(common, "urlopen", lambda *a, **k: pytest.fail("unexpected network call"))
    fetch.main()
    report = json.loads((root / "FETCH_REPORT.json").read_bytes())
    assert report["bytes_on_disk"] == asset.size + len(inventory)
    assert report["file_counts_per_type"] == {".zip": 1, ".json": 1}
