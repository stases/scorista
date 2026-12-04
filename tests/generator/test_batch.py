"""The batch renderer: split guard, selection, variant names, set containment, the checks of
corpus bytes and the restart rules."""

import json

import pytest

from scorista.generator import batch

TABLE = batch.split_table()


def ids(split):
    return sorted(i for i, (s, _) in TABLE.items() if s == split)


@pytest.mark.parametrize("split", ["real_test_sealed", "excluded"])
def test_never_rendered_whatever_the_list_says(tmp_path, split):
    sid = ids(split)[0]
    for listed in (split, "render_train"):
        with pytest.raises(PermissionError):
            batch.guard([(sid, listed)], tmp_path / "set", True, TABLE)
    assert not (tmp_path / "set").exists()


def test_real_validation_only_with_the_flag_and_alone(tmp_path):
    real, train = ids("real_validation")[0], ids("render_train")[0]
    with pytest.raises(PermissionError):
        batch.guard([(real, "real_validation")], tmp_path / "a", False, TABLE)
    with pytest.raises(PermissionError):
        batch.guard(
            [(real, "real_validation"), (train, "render_train")], tmp_path / "b", True, TABLE
        )
    batch.guard([(train, "render_train")], tmp_path / "c", False, TABLE)
    with pytest.raises(PermissionError):  # a training set never gets real_validation scores
        batch.guard([(real, "real_validation")], tmp_path / "c", True, TABLE)
    batch.guard([(real, "real_validation")], tmp_path / "d", True, TABLE)
    assert json.loads((tmp_path / "d" / "set.json").read_text()) == {"splits": ["real_validation"]}
    with pytest.raises(PermissionError):  # nor the other way round
        batch.guard([(train, "render_train")], tmp_path / "d", True, TABLE)


def test_selection_is_fixed_and_from_the_split():
    a = batch.select(2026, {"render_train": 20, "render_validation": 4}, TABLE)
    assert a == batch.select(2026, {"render_train": 20, "render_validation": 4}, TABLE)
    assert len(a) == len(set(a)) == 24
    assert all(TABLE[sid][0] == split for sid, split in a)
    assert a != batch.select(2027, {"render_train": 20, "render_validation": 4}, TABLE)


def test_variants():
    v = batch.variants("sq1", 7, 2, ["scan_full"])
    assert [n for n, _, _ in v] == [
        f"s{v[0][1]}",
        f"s{v[0][1]}-scan_full",
        f"s{v[2][1]}",
        f"s{v[2][1]}-scan_full",
    ]
    assert v[0][1] != v[2][1] and v == batch.variants("sq1", 7, 2, ["scan_full"])


# ---- the reviewer's bypasses (2026-12-04), each refused ---------------------------------------
def fake_corpus(tmp_path, monkeypatch, sid="sqfake", data=None):
    """A corpus of one score (the song fixture as .mxl) with its pinned SHA256SUMS."""
    import hashlib
    import zipfile
    from pathlib import Path

    root = tmp_path / "data"
    folder = root / "openscore" / "StringQuartets" / "scores" / "X"
    folder.mkdir(parents=True)
    mxl = folder / f"{sid}.mxl"
    xml = data or (Path(__file__).parents[1] / "data" / "layout_song.musicxml").read_bytes()
    with zipfile.ZipFile(mxl, "w") as z:
        z.writestr(
            "META-INF/container.xml",
            '<container><rootfiles><rootfile full-path="score.xml"/></rootfiles></container>',
        )
        z.writestr("score.xml", xml)
    digest = hashlib.sha256(mxl.read_bytes()).hexdigest()
    rel = f"StringQuartets/scores/X/{sid}.mxl"
    (root / "openscore" / "SHA256SUMS").write_text(f"{digest}  {rel}\n")
    monkeypatch.setenv("SCORISTA_DATA", str(root))
    return root, mxl, {sid: ("render_train", "X")}


def test_substituted_corpus_file_is_refused(tmp_path, monkeypatch):
    root, mxl, table = fake_corpus(tmp_path, monkeypatch)
    out = tmp_path / "score"
    out.mkdir()
    assert batch.corpus_file("sqfake", table, out).read_bytes() == mxl.read_bytes()
    other = tmp_path / "other.mxl"
    other.write_bytes(mxl.read_bytes() + b"\0")
    mxl.unlink()
    mxl.symlink_to(other)  # the corpus path now points at other bytes
    with pytest.raises(PermissionError):
        batch.corpus_file("sqfake", table, out)


def test_populated_set_without_metadata_is_refused(tmp_path):
    train = ids("render_train")[0]
    batch.guard([(train, "render_train")], tmp_path / "s", False, TABLE)
    (tmp_path / "s" / train).mkdir()
    (tmp_path / "s" / "set.json").unlink()
    with pytest.raises(PermissionError):
        batch.guard([(ids("real_validation")[0], "real_validation")], tmp_path / "s", True, TABLE)
    with pytest.raises(PermissionError):
        batch.guard([(train, "render_train")], tmp_path / "s", False, TABLE)


def test_first_writers_are_serialised(tmp_path):
    """Two first writers of one set, one training and one real validation: one wins, the
    other is refused, whichever comes first."""
    import concurrent.futures

    rows = [
        [(ids("render_train")[0], "render_train")],
        [(ids("real_validation")[0], "real_validation")],
    ]
    with concurrent.futures.ProcessPoolExecutor(2) as pool:
        futures = [pool.submit(batch.guard, r, tmp_path / "s", True, TABLE) for r in rows]
        errors = [f.exception() for f in futures]
    assert sum(isinstance(e, PermissionError) for e in errors) == 1, errors
    assert len(json.loads((tmp_path / "s" / "set.json").read_text())["splits"]) == 1


@pytest.mark.parametrize("name", ["/abs", "../up", "a/b", ".hidden", ""])
def test_set_names_stay_under_rendered(tmp_path, name):
    with pytest.raises(PermissionError):
        batch.set_folder(name, tmp_path)


def test_set_folder_that_is_a_link_is_refused(tmp_path):
    (tmp_path / "elsewhere").mkdir()
    (tmp_path / "rendered").mkdir()
    (tmp_path / "rendered" / "s").symlink_to(tmp_path / "elsewhere")
    with pytest.raises(PermissionError):
        batch.set_folder("s", tmp_path / "rendered")


def test_renamed_corpus_file_keeps_its_split(tmp_path, monkeypatch):
    """The standalone writer knows a corpus file by its bytes: a copy under another name keeps
    its score's split, and a changed file under a corpus name is refused."""
    from scorista.generator import write

    root, mxl, _ = fake_corpus(tmp_path, monkeypatch, sid=ids("real_test_sealed")[0])
    renamed = tmp_path / "innocent.mxl"
    renamed.write_bytes(mxl.read_bytes())
    sid, split = write.split_of_file(renamed)
    assert split == "real_test_sealed"
    with pytest.raises(PermissionError):
        write.check_split(split, True)
    changed = tmp_path / f"{ids('render_train')[0]}.mxl"
    changed.write_bytes(b"not the score")
    with pytest.raises(PermissionError):
        write.split_of_file(changed)
    assert write.split_of_file(tmp_path / "innocent.mxl")[1] == "real_test_sealed"


def test_restart_rebuilds_what_is_incomplete(tmp_path, monkeypatch):
    root, mxl, table = fake_corpus(tmp_path, monkeypatch)
    set_dir = tmp_path / "set"
    rec = batch.render_score("sqfake", "render_train", set_dir, 1, 1, [], False, table)
    (name,) = rec["variants"]
    folder = set_dir / "sqfake" / name
    assert batch.complete(folder, rec["variants"][name])
    (folder / "pages" / "0001" / "events.json").unlink()  # a file lost
    (set_dir / "sqfake" / f".{name}.tmp-1").mkdir()  # an abandoned temporary folder
    assert not batch.complete(folder, rec["variants"][name])
    rec = batch.render_score("sqfake", "render_train", set_dir, 1, 1, [], False, table)
    assert batch.complete(folder, rec["variants"][name])
    assert not list((set_dir / "sqfake").glob(".*.tmp-*"))
    (set_dir / "sqfake" / "record.json").unlink()  # the record lost
    rec = batch.render_score("sqfake", "render_train", set_dir, 1, 1, [], False, table)
    assert batch.complete(folder, rec["variants"][name])
    batch.manifest(set_dir)
    lines = [json.loads(x) for x in (set_dir / "manifest.jsonl").read_text().splitlines()]
    assert [x["done"] for x in lines] == [True]
