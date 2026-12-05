"""The real check without data: edit-distance matching, expected positions from pitch and clef,
class mapping for both reader vocabularies, and the guard around the validation pages."""

import json
import sys
from pathlib import Path

import pytest
from PIL import Image

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts" / "real_check"))
import check  # noqa: E402
import classes  # noqa: E402
import expected  # noqa: E402
import fixed_set  # noqa: E402
import match  # noqa: E402
from fixed_set import realguard  # noqa: E402

# ------------------------------------------------------------------ matching


def counts(a, b):
    ops = match.edit_ops(a, b)
    return {k: sum(o == k for o, _, _ in ops) for k in "MSDI"}


@pytest.mark.parametrize(
    "exp, pred, want",
    [
        ([0, 2, 4], [0, 2, 4], dict(M=3, S=0, D=0, I=0)),
        ([0, 2, 4], [0, 4, 4], dict(M=2, S=1, D=0, I=0)),  # one note one step too high
        ([0, 2, 4], [0, 4], dict(M=2, S=0, D=1, I=0)),  # one missed
        ([0, 2], [0, 2, 2], dict(M=2, S=0, D=0, I=1)),  # a duplicate head
        ([], [1, 2], dict(M=0, S=0, D=0, I=2)),
        ([1, 2], [], dict(M=0, S=0, D=2, I=0)),
        ([-3, "above"], [-3, 12], dict(M=1, S=1, D=0, I=0)),
        # equally cheap: substitute twice or delete, match, insert; the diagonal is preferred
        ([1, 2], [2, 3], dict(M=0, S=2, D=0, I=0)),
    ],
)
def test_edit_distance(exp, pred, want):
    assert counts(exp, pred) == want


def head(x, token, score=0.9, w=10):
    return {
        "box": [x - w / 2, 0, x + w / 2, 10],
        "token": token,
        "score": score,
        "group": "notehead",
    }


def test_prediction_order_and_rates():
    # a chord printed top first comes out lowest first; heads 1 sp apart are two columns
    seq = match.pred_sequence([head(50, 4), head(10, 2), head(11, -1), head(12, "below")], 10.0)
    assert [s["token"] for s in seq] == ["below", -1, 2, 4]
    bar = {
        "reliable": True,
        "seq": [0, 2, 4, 6],
        "space": 10.0,
        "symbols": [head(10, 0), head(30, 4), head(30.5, 2, 0.5), head(50, 6, 0.2), head(70, 8)],
    }
    r = match.noteheads([bar, {**bar, "reliable": False}], 0.25)
    # predicted 0, (2, 4) in one column, 8; expected 0 2 4 6: 3 right, 6 -> 8 wrong by +2
    assert (r["bars"], r["notes"]) == (1, 4)
    assert (r["right_position"], r["wrong_position"], r["missed"], r["extra"]) == (0.75, 0.25, 0, 0)
    assert r["wrong_position_plus2_share"] == 1.0
    assert r["duplicates"] == 0.25  # the 0.5 head lies on the 0.9 head
    low = match.noteheads([bar], 0.1)
    assert low["extra"] == 0.25 and low["right_position"] == 1.0


# ------------------------------------------------------------------ expected positions


def quartet_xml(notes_per_part):
    """A one-bar quartet: violins in G, viola in C (alto), cello in F; notes as (step, octave)."""
    clefs = [("G", 2), ("G", 2), ("C", 3), ("F", 4)]
    parts = []
    for i, ((sign, line), notes) in enumerate(zip(clefs, notes_per_part, strict=True)):
        body = "".join(
            f'<note default-y="{dy}"><pitch><step>{s}</step><octave>{o}</octave></pitch>'
            "<duration>1</duration><voice>1</voice><type>quarter</type></note>"
            for s, o, dy in notes
        )
        parts.append(
            f'<part id="P{i}"><measure number="1"><attributes><key><fifths>-2</fifths></key>'
            f"<clef><sign>{sign}</sign><line>{line}</line></clef></attributes>{body}</measure></part>"
        )
    return f"<score-partwise>{''.join(parts)}</score-partwise>"


def test_positions_for_the_four_clefs_of_a_quartet():
    # middle-line notes: B4 (treble), C4 (alto), D3 (bass); bottom line E4 / F3 / G2
    xml = quartet_xml(
        [
            [("B", 4, -20), ("E", 4, -40), ("F", 5, 0)],
            [("C", 4, -50)],
            [("C", 4, -20), ("F", 3, -40), ("C", 5, 15)],
            [("D", 3, -20), ("G", 2, -40), ("D", 2, -55)],
        ]
    )
    e = expected.page_expect(xml)
    assert (e["n_systems"], e["n_parts"], e["bars_per_system"]) == (1, 4, [1])
    seqs = [b["seq"] for b in e["bars"]]
    assert seqs == [[0, -4, 4], [-6], [0, -4, 7], [0, -4, -7]]
    assert all(not b["unreliable"] for b in e["bars"])
    v2, viola = e["bars"][1]["counts"], e["bars"][2]["counts"]
    assert (
        v2["ledger"] == 1 and viola["ledger"] == 1
    )  # C4 below the treble staff, C5 above the alto staff
    assert v2["clef"] == 1 and v2["accidental"] == 2  # system-start clef and key signature
    assert classes.position_token(13) == "above" and classes.position_token(-13) == "below"


def test_default_y_disagreement_makes_a_bar_unreliable():
    xml = quartet_xml(
        [[("B", 4, -20), ("E", 4, -30)], [("B", 4, -20)], [("C", 4, -20)], [("D", 3, -20)]]
    )
    bars = expected.page_expect(xml)["bars"]
    assert bars[0]["unreliable"] == ["pos_mismatch"] and not bars[1]["unreliable"]


# ------------------------------------------------------------------ class mapping


def test_first_reader_vocabulary():
    names = [
        "noteheadBlack_p+03",
        "noteheadHalf_above",
        "noteheadBlack_otherStaff",
        "keySharp",
        "accidentalFlat",
        "tie",
        "slur",
        "ledgerLine",
        "augmentationDot",
        "stem",
        "rest8th",
        "articStaccatissimoAbove",
        "dynamicP",
        "flag16thDown",
        "clefCAlto",
        "brandNewThing",
    ]
    vocabulary, groups, unknown = classes.class_map(names)
    assert vocabulary == "deepscores" and unknown == ["brandNewThing"]
    assert groups["noteheadBlack_p+03"] == ("notehead", 3)
    assert groups["noteheadHalf_above"] == ("notehead", "above")
    assert groups["noteheadBlack_otherStaff"] == (None, None)
    assert groups["keySharp"][0] == groups["accidentalFlat"][0] == "accidental"
    assert groups["tie"][0] == groups["slur"][0] == "curve"
    assert [groups[n][0] for n in ("ledgerLine", "augmentationDot", "stem", "rest8th")] == [
        "ledger",
        "dot",
        None,
        "rest",
    ]
    assert groups["articStaccatissimoAbove"][0] == "staccato"
    assert groups["brandNewThing"][0] == classes.UNKNOWN


def test_glyph1_vocabulary():
    names = [
        "notehead.black_p-12",
        "notehead.half_below",
        "notehead.black.small_p+02",
        "accidental.sharp",
        "accidental.sharp.small",
        "curve",
        "dot",
        "ledger",
        "beam",
        "beam.tremolo",
        "artic.staccato",
        "artic.wedge.above",
        "clef.c.change",
        "rest.whole",
        "flag.8th.up",
        "timesig.common",
        "hairpin.dim",
        "mystery.glyph",
    ]
    vocabulary, groups, unknown = classes.class_map(names)
    assert vocabulary == "glyph-1" and unknown == ["mystery.glyph"]
    assert groups["notehead.black_p-12"] == ("notehead", -12)
    assert groups["notehead.half_below"] == ("notehead", "below")
    assert groups["notehead.black.small_p+02"] == (None, None)  # cue and grace heads
    assert groups["accidental.sharp"][0] == "accidental"
    assert groups["accidental.sharp.small"][0] is None
    want = {
        "curve": "curve",
        "dot": "dot",
        "ledger": "ledger",
        "beam": "beam",
        "beam.tremolo": None,
        "artic.staccato": "staccato",
        "artic.wedge.above": "staccato",
        "clef.c.change": "clef",
        "rest.whole": "rest",
        "flag.8th.up": "flag",
        "timesig.common": None,
        "hairpin.dim": None,
    }
    assert {n: groups[n][0] for n in want} == want


def test_class_names_of_no_known_vocabulary_are_refused():
    with pytest.raises(ValueError):
        classes.class_map(["a", "b", "c"])


# ------------------------------------------------------------------ the guard


def make_data(root: Path, sealed_row=False, sealed_xml=False):
    """A small SCORISTA_DATA: one validation page per work with its LEGATO MusicXML."""
    val = root / "real_pages/validation"
    rows = []
    for work, imslp in (("Haydn_Op76No2", "IMSLP28078"), ("Dvorak_Op51", "IMSLP407265")):
        (val / work).mkdir(parents=True)
        Image.new("L", (40, 30), 255).save(val / work / "page-001.png")
        rows.append(
            [work, imslp, f"{imslp}_{work} 1", "1", f"real_pages/validation/{work}/page-001.png"]
        )
    if sealed_row:
        rows.append(
            [
                "Elgar_Op83",
                "IMSLP17231",
                "IMSLP17231_Elgar 1",
                "1",
                "real_pages/sealed_test/Elgar_Op83/page-001.png",
            ]
        )
    cols = ["work", "imslp_file", "legato_file", "pdf_page", "image"]
    (val / "pages.tsv").write_text("\n".join("\t".join(r) for r in [cols, *rows]) + "\n")
    leg = root / "legato_quartets"
    works, entries = ["filename\timslp_file_id"], []
    for i, r in enumerate(rows[:2]):
        (leg / f"pages/{i:06d}").mkdir(parents=True)
        Image.new("L", (10, 8), 255).save(leg / f"pages/{i:06d}/image_imslp.png")
        (leg / f"pages/{i:06d}/score.musicxml").write_text(quartet_xml([[("B", 4, -20)]] * 4))
        xml = f"pages/{i:06d}/score.musicxml"
        if sealed_xml and i == 0:
            xml = "../real_pages/sealed_test/Elgar_Op83/page-001.png"
        works.append(f"{r[2]}\t{r[1]}")
        entries.append(
            {"filename": r[2], "image_imslp": f"pages/{i:06d}/image_imslp.png", "musicxml": xml}
        )
    (leg / "works.tsv").write_text("\n".join(works) + "\n")
    (leg / "pages.jsonl").write_text("".join(json.dumps(e) + "\n" for e in entries))
    return root


def test_only_the_validation_pages_and_their_musicxml(tmp_path):
    data = make_data(tmp_path)
    pages = fixed_set.validation_pages(data)
    assert sorted(pages) == ["Dvorak_Op51_p001", "Haydn_Op76No2_p001"]
    e = fixed_set.expected_for(data, pages, "Haydn_Op76No2_p001")
    assert e["bars"][0]["seq"] == [0]
    assert (data / "derived/real_check/expected/Haydn_Op76No2_p001.json").exists()


def test_the_check_refuses_anything_else(tmp_path):
    with pytest.raises(realguard.SealedAccess):
        fixed_set.validation_pages(make_data(tmp_path / "a", sealed_row=True))
    with pytest.raises(realguard.SealedAccess):
        fixed_set.validation_pages(make_data(tmp_path / "b", sealed_xml=True))
    data = make_data(tmp_path / "c")
    pages = fixed_set.validation_pages(data)
    sealed = data / "real_pages/sealed_test/Elgar_Op83/page-001.png"
    opened = []
    with pytest.raises(realguard.SealedAccess):
        realguard.read_real(sealed, pages, opened.append)
    assert not opened
    # a fixed-set layout that names a page outside the manifest is refused
    folder = data / "derived/real_check/layout"
    folder.mkdir(parents=True)
    (folder / "index.json").write_text("{}")
    for name, p in pages.items():
        (folder / f"{name}.json").write_text(
            json.dumps({"page": name, "image": str(p.full), "rows": []})
        )
    assert sorted(fixed_set.load_layout(data, pages)) == sorted(pages)
    (folder / "Dvorak_Op51_p001.json").write_text(json.dumps({"image": str(sealed), "rows": []}))
    with pytest.raises(realguard.SealedAccess):
        fixed_set.load_layout(data, pages)


def test_flat_numbers_for_wandb():
    r = {
        "noteheads": {"right_position": 0.6, "bars": 3},
        "count_ratio": {"rest": None},
        "checkpoint": {"vocabulary": "glyph-1"},
        "set": {"pages": 68},
    }
    assert check.flat(r, "real") == {
        "real/noteheads/right_position": 0.6,
        "real/noteheads/bars": 3,
        "real/set/pages": 68,
    }


def test_results_wait_for_the_trainer(tmp_path):
    from scorista.reader import real_results

    result = {"noteheads": {"right_position": 0.6}, "checkpoint": {"sha256": "x"}}
    path = check.write_for_trainer(result, tmp_path, "abc123", 10)
    assert path == tmp_path / "derived/real_check/to_log/abc123/epoch_010.json"
    [(f, metrics)] = real_results.pending(tmp_path, "abc123")
    assert metrics == {"real/epoch": 10, "real/noteheads/right_position": 0.6}
    real_results.mark_logged(f)
    assert real_results.pending(tmp_path, "abc123") == []
    assert real_results.pending(tmp_path, "other") == []
    check.write_for_trainer({"new": 1}, tmp_path, "abc123", 10)
    assert not path.exists()
    assert real_results.pending(tmp_path, "abc123") == []
    path.write_text(real_results.receipt(path).read_text())  # an older job republishes
    assert real_results.pending(tmp_path, "abc123") == []


@pytest.mark.parametrize("sign,octave,change", [("F", 3, 0), ("G", 5, 1), ("G", 3, -1)])
def test_default_clef_line_and_octave_change(sign, octave, change):
    step = "D" if sign == "F" else "B"
    xml = f"""<score-partwise><part><measure>
        <attributes><clef><sign>{sign}</sign>
        <clef-octave-change>{change}</clef-octave-change></clef></attributes>
        <note><pitch><step>{step}</step><octave>{octave}</octave></pitch></note>
        </measure></part></score-partwise>"""
    [bar] = expected.page_expect(xml)["bars"]
    assert bar["seq"] == [0] and not bar["unreliable"]


def test_key_in_force_at_system_entry():
    def key(fifths):
        return f"<attributes><key><fifths>{fifths}</fifths></key></attributes>"

    note = "<note><pitch><step>C</step><octave>4</octave></pitch></note>"
    body = (
        f"<measure>{key(-1)}{note}</measure>"
        f'<measure><print new-system="yes"/>{note}{key(2)}{note}</measure>'
        f'<measure><print new-system="yes"/>{key(0)}{note}</measure>'
    )
    bars = expected.page_expect(f"<score-partwise><part>{body}</part></score-partwise>")["bars"]
    assert [b["counts"].get("accidental", 0) for b in bars] == [1, 4, 0]


def test_dots_of_visible_rests():
    xml = """<score-partwise><part><measure>
        <note><rest/><duration>3</duration><dot/><dot/></note>
        <note print-object="no"><rest/><duration>3</duration><dot/></note>
        </measure></part></score-partwise>"""
    [bar] = expected.page_expect(xml)["bars"]
    assert bar["counts"]["rest"] == 1 and bar["counts"]["dot"] == 2


def test_noteheads_within_outer_edges_only():
    layout = {
        "page": "p",
        "rows": [
            dict(system=0, part=0, bars_expected=2, space=10, read_staves=[0], edges=[10, 50, 90])
        ],
    }
    bars = [dict(system=0, part=0, bar=i, counts={}, unreliable=[], seq=[]) for i in range(2)]
    symbols = [dict(head(x, x), staff=0) for x in (9, 10, 50, 51, 90, 91)]
    _, framed = match.frame_page(layout, {"bars": bars}, symbols)
    assert [[s["token"] for s in bar["symbols"]] for bar in framed] == [[10, 50], [51, 90]]


def test_positioned_diamond():
    assert classes.group_of("notehead.diamond.half_p-07", "glyph-1") == ("notehead", -7)


@pytest.mark.parametrize(
    "role,other",
    [
        ("musicxml", "pages/000001/score.musicxml"),
        ("musicxml", "pages/000000/image_imslp.png"),
        ("image_imslp", "pages/000001/image_imslp.png"),
        ("image_imslp", "pages/000000/image_mscore.png"),
    ],
)
def test_legato_paths_belong_to_page_and_role(tmp_path, role, other):
    data = make_data(tmp_path)
    index = data / "legato_quartets/pages.jsonl"
    entries = [json.loads(line) for line in index.read_text().splitlines()]
    entries[0][role] = other
    index.write_text("".join(json.dumps(e) + "\n" for e in entries))
    with pytest.raises(realguard.SealedAccess):
        fixed_set.validation_pages(data)


@pytest.mark.parametrize("root", ["real_pages/validation", "legato_quartets/pages"])
def test_canonical_roots(tmp_path, root):
    data = make_data(tmp_path)
    path = data / root
    path.rename(tmp_path / "elsewhere")
    path.symlink_to(tmp_path / "elsewhere", target_is_directory=True)
    with pytest.raises(realguard.SealedAccess):
        fixed_set.validation_pages(data)


@pytest.mark.parametrize("kind", ["symlink", "hardlink"])
def test_two_pages_linked_to_one_image(tmp_path, kind):
    data = make_data(tmp_path)
    pages = fixed_set.validation_pages(data)
    a, b = [p.full for p in pages.values()]
    a.rename(a.with_suffix(".original"))
    if kind == "symlink":
        a.symlink_to(b)
    else:
        a.hardlink_to(b)
    with pytest.raises(realguard.SealedAccess):
        fixed_set.validation_pages(data)


@pytest.mark.parametrize("field", ["image", "page"])
def test_layout_belongs_to_requested_page(tmp_path, field):
    pages = fixed_set.validation_pages(make_data(tmp_path))
    folder = tmp_path / fixed_set.FOLDER / "layout"
    fixed_set.write_json(folder / "index.json", {})
    name, other = sorted(pages)
    for n, p in pages.items():
        record = {"image": str(p.full), "page": n}
        if n == name:
            record[field] = other if field == "page" else str(pages[other].full)
        fixed_set.write_json(folder / f"{n}.json", record)
    with pytest.raises(realguard.SealedAccess):
        fixed_set.load_layout(tmp_path, pages)


@pytest.mark.parametrize("kind", ["layout", "expected"])
def test_linked_cache_refused_before_read(tmp_path, kind):
    pages = fixed_set.validation_pages(make_data(tmp_path))
    folder = tmp_path / fixed_set.FOLDER / kind
    fixed_set.write_json(folder / "index.json", {})
    name = min(pages)
    target = tmp_path / "invalid-json"
    target.write_text("this file must never be parsed")
    (folder / f"{name}.json").symlink_to(target)
    with pytest.raises(realguard.SealedAccess):
        if kind == "layout":
            fixed_set.load_layout(tmp_path, pages)
        else:
            fixed_set.expected_for(tmp_path, pages, name)


def test_expected_cache_identity_and_xml_rechecked_before_open(tmp_path):
    pages = fixed_set.validation_pages(make_data(tmp_path))
    name, other = sorted(pages)
    wrong = fixed_set.expected_for(tmp_path, pages, other)
    cache = tmp_path / fixed_set.FOLDER / "expected" / f"{name}.json"
    fixed_set.write_json(cache, wrong)  # both pages have identical XML hashes
    with pytest.raises(realguard.SealedAccess):
        fixed_set.expected_for(tmp_path, pages, name)
    fixed_set.write_json(cache, {**wrong, "page": name, "musicxml": str(pages[name].xml)})
    xml = pages[name].xml
    xml.rename(xml.with_suffix(".original"))
    xml.symlink_to(pages[other].xml)
    with pytest.raises(realguard.SealedAccess):
        fixed_set.expected_for(tmp_path, pages, name)


def test_reader_and_digest_use_the_private_copy(tmp_path, monkeypatch):
    from scorista.reader import predict

    live = tmp_path / "last.pt"
    live.write_bytes(b"epoch ten")
    copyfile = check.shutil.copyfile

    def snapshot(src, dst):
        copyfile(src, dst)
        live.write_bytes(b"epoch eleven")

    monkeypatch.setattr(check.shutil, "copyfile", snapshot)
    monkeypatch.setattr(predict, "Reader", lambda path: Path(path).read_bytes())
    reader, digest = check.read_checkpoint(live)
    assert reader == b"epoch ten"
    assert digest == fixed_set.sha256(b"epoch ten")


def test_checkpoint_epoch_and_results_per_run(tmp_path, monkeypatch):
    from types import SimpleNamespace

    monkeypatch.setenv("SCORISTA_DATA", str(tmp_path))
    reader = SimpleNamespace(epoch=19, names={0: "restQuarter"})
    monkeypatch.setattr(check, "read_checkpoint", lambda path: (reader, "digest"))
    monkeypatch.setattr(fixed_set, "validation_pages", lambda data: {})
    monkeypatch.setattr(fixed_set, "load_layout", lambda *args: {})
    ckpt = str(tmp_path / "weights" / "last.pt")
    with pytest.raises(ValueError, match="epoch 20"):
        check.main([ckpt, "--run-id", "first", "--epoch", "10"])
    assert not (tmp_path / fixed_set.FOLDER).exists()
    for run, epoch in [("first", 20), ("second", 20), ("first", 30)]:
        reader.epoch = epoch - 1
        check.main([ckpt, "--run-id", run, "--epoch", str(epoch)])
    results = list((tmp_path / fixed_set.FOLDER / "results").rglob("*.json"))
    assert sorted(json.loads(f.read_text())["epoch"] for f in results) == [20, 20, 30]


def test_anonymous_results_with_the_same_epoch_and_stripped_weights(tmp_path, monkeypatch):
    from types import SimpleNamespace

    monkeypatch.setenv("SCORISTA_DATA", str(tmp_path))
    reader = SimpleNamespace(epoch=-1, names={0: "restQuarter"})
    monkeypatch.setattr(fixed_set, "validation_pages", lambda data: {})
    monkeypatch.setattr(fixed_set, "load_layout", lambda *args: {})
    monkeypatch.setattr(check, "read_checkpoint", lambda path: (reader, path.read_text()))
    for run in ("first", "second"):
        path = tmp_path / run / "last.pt"
        path.parent.mkdir()
        path.write_text(run)
        check.main([str(path), "--run-id", "-", "--epoch", "10"])
    results = (tmp_path / fixed_set.FOLDER / "results").rglob("*.json")
    assert {json.loads(f.read_text())["checkpoint"]["sha256"] for f in results} == {
        "first",
        "second",
    }


def test_republish_during_legacy_acknowledgment(tmp_path, monkeypatch):
    from scorista.reader import real_results

    pending = check.write_for_trainer({"n": 1}, tmp_path, "run", 10)
    receipt = real_results.receipt(pending)
    exists = Path.exists

    def acknowledge_after_check(path):
        present = exists(path)
        if path in (pending, receipt) and exists(pending):
            pending.rename(receipt)
        return present

    monkeypatch.setattr(Path, "exists", acknowledge_after_check)
    check.write_for_trainer({"n": 2}, tmp_path, "run", 10)
    assert not exists(pending)
    assert json.loads(receipt.read_text())["metrics"]["real/n"] == 1


def test_atomic_publication(tmp_path, monkeypatch):
    from scorista.reader import real_results

    replace = fixed_set.os.replace
    observed = []

    def before_rename(source, dest):
        observed.append(real_results.pending(tmp_path, "run"))
        assert json.loads(Path(source).read_text())["metrics"]["real/epoch"] == 10
        replace(source, dest)

    monkeypatch.setattr(fixed_set.os, "replace", before_rename)
    check.write_for_trainer({"n": 123}, tmp_path, "run", 10)
    assert observed == [[]]
    [(_, metrics)] = real_results.pending(tmp_path, "run")
    assert metrics == {"real/n": 123, "real/epoch": 10}
