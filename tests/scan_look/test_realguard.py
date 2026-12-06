"""Every route to a real page goes through the manifest of the two validation works, and
each bypass the review named is refused (also under python -O)."""

import json
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

SCRIPTS = Path(__file__).resolve().parents[2] / "scripts" / "scan_look"
sys.path.insert(0, str(SCRIPTS))
import realguard  # noqa: E402

COLUMNS = ["work", "imslp_file", "legato_file", "pdf_page", "image", "scale_x"]


def make_data(root: Path, extra_row=None, legato_work=None, image_override=None):
    """A small SCORISTA_DATA: one validation page per work, and the LEGATO index."""
    val = root / "real_pages/validation"
    rows = []
    for work, imslp in (("Haydn_Op76No2", "IMSLP28078"), ("Dvorak_Op51", "IMSLP407265")):
        (val / work).mkdir(parents=True, exist_ok=True)
        Image.new("L", (40, 30), 255).save(val / work / "page-001.png")
        rows.append(
            [
                work,
                imslp,
                f"{imslp}_{work} 1",
                "1",
                f"real_pages/validation/{work}/page-001.png",
                "4.7",
            ]
        )
    if image_override:
        rows[0][4] = image_override
    if extra_row:
        rows.append(extra_row)
    (val / "pages.tsv").write_text(
        "\t".join(COLUMNS) + "\n" + "".join("\t".join(r) + "\n" for r in rows)
    )
    leg = root / "legato_quartets"
    works = ["filename\timslp_file_id\twork"]
    entries = []
    for i, r in enumerate(rows[:2]):
        imslp = legato_work if (legato_work and i == 0) else r[1]
        works.append(f"{r[2]}\t{imslp}\tx")
        (leg / f"pages/{i:06d}").mkdir(parents=True, exist_ok=True)
        if imslp in realguard.ALLOWED:
            Image.new("L", (10, 8), 255).save(leg / f"pages/{i:06d}/image_imslp.png")
            (leg / f"pages/{i:06d}/score.musicxml").write_text("<score-partwise/>")
        entries.append(
            {
                "filename": r[2],
                "image_imslp": f"pages/{i:06d}/image_imslp.png",
                "musicxml": f"pages/{i:06d}/score.musicxml",
            }
        )
    (leg / "works.tsv").write_text("\n".join(works) + "\n")
    (leg / "pages.jsonl").write_text("".join(json.dumps(e) + "\n" for e in entries))
    return root


def test_manifest_and_reads(tmp_path):
    data = make_data(tmp_path)
    pages = realguard.manifest(data)
    assert sorted(pages) == [("Dvorak_Op51", 1), ("Haydn_Op76No2", 1)]
    p = pages[("Haydn_Op76No2", 1)]
    assert realguard.read_real(p.full, pages, lambda q: Path(q).name) == "page-001.png"
    assert realguard.read_real(p.low, pages, lambda q: Path(q).name) == "image_imslp.png"
    assert realguard.read_real(p.xml, pages, lambda q: Path(q).name) == "score.musicxml"


def test_sealed_row_in_pages_tsv_stops_the_manifest(tmp_path):
    row = [
        "Elgar_Op83",
        "IMSLP17231",
        "IMSLP17231_Elgar 1",
        "1",
        "real_pages/sealed_test/Elgar_Op83/page-001.png",
        "4.7",
    ]
    with pytest.raises(realguard.SealedAccess):
        realguard.manifest(make_data(tmp_path, extra_row=row))


def test_allowed_work_pointing_at_a_sealed_image_stops_it(tmp_path):
    data = make_data(tmp_path, image_override="real_pages/sealed_test/Elgar_Op83/page-001.png")
    with pytest.raises(realguard.SealedAccess):
        realguard.manifest(data)


def test_legato_page_of_another_work_stops_it(tmp_path):
    with pytest.raises(realguard.SealedAccess):
        realguard.manifest(make_data(tmp_path, legato_work="IMSLP17231"))


def test_reads_outside_the_manifest_are_refused(tmp_path):
    data = make_data(tmp_path)
    pages = realguard.manifest(data)
    sealed = data / "real_pages/sealed_test/Elgar_Op83/page-001.png"
    opened = []
    with pytest.raises(realguard.SealedAccess):
        realguard.read_real(sealed, pages, opened.append)
    link = data / "real_pages/validation/Haydn_Op76No2/page-002.png"
    link.symlink_to(sealed)  # a link inside a validation folder resolves to the sealed page
    with pytest.raises(realguard.SealedAccess):
        realguard.read_real(link, pages, opened.append)
    assert not opened


def test_changed_image_is_refused_after_manifest(tmp_path):
    pages = realguard.manifest(make_data(tmp_path))
    a, b = [p.full for p in pages.values()]
    a.rename(a.with_suffix(".original"))
    a.symlink_to(b)
    with pytest.raises(realguard.SealedAccess):
        realguard.check_cache([a], pages)
    with pytest.raises(realguard.SealedAccess):
        realguard.read_real(a, pages, lambda _: pytest.fail("opened the wrong page"))


def test_render_inputs_and_stale_caches(tmp_path):
    data = make_data(tmp_path)
    pages = realguard.manifest(data)
    root = data / realguard.RENDERS
    (root / "clean").mkdir(parents=True)
    good = root / "clean/a.png"
    Image.new("L", (5, 5), 255).save(good)
    assert realguard.check_render(good, root) == good.resolve()
    for bad in (
        data / "real_pages/sealed_test/Elgar_Op83/page-001.png",
        root / "../../../real_pages/sealed_test/Elgar_Op83/page-001.png",
        pages[("Haydn_Op76No2", 1)].full,
    ):
        with pytest.raises(realguard.SealedAccess):
            realguard.check_render(bad, root)
    realguard.check_cache([str(p.full) for p in pages.values()], pages)
    with pytest.raises(realguard.SealedAccess):
        realguard.check_cache([str(data / "real_pages/sealed_test/Elgar_Op83/page-001.png")], pages)


def test_guards_hold_under_python_O(tmp_path):
    data = make_data(
        tmp_path,
        extra_row=[
            "Elgar_Op83",
            "IMSLP17231",
            "IMSLP17231_Elgar 1",
            "1",
            "real_pages/sealed_test/Elgar_Op83/page-001.png",
            "1",
        ],
    )
    code = (
        f"import sys; sys.path.insert(0, {str(SCRIPTS)!r}); import realguard; "
        f"realguard.manifest({str(data)!r})"
    )
    run = subprocess.run([sys.executable, "-O", "-c", code], capture_output=True, text=True)
    assert run.returncode != 0 and "SealedAccess" in run.stderr


def test_measure_cli_refuses_other_inputs(tmp_path, monkeypatch):
    import measure

    data = make_data(tmp_path)
    monkeypatch.setenv("SCORISTA_DATA", str(data))
    sealed = data / "real_pages/sealed_test/Elgar_Op83/page-001.png"
    with pytest.raises(realguard.SealedAccess):
        measure.main([str(tmp_path / "out.npy"), str(sealed)])
    with pytest.raises(SystemExit):
        measure.main([str(tmp_path / "out.npy"), "--real", str(sealed)])
    with pytest.raises(realguard.SealedAccess):
        measure.read_page(str(sealed), data, True)
    assert not (tmp_path / "out.npy").exists()
    assert np.asarray(
        measure.read_page(str(realguard.manifest(data)[("Dvorak_Op51", 1)].full), data, True)
    ).shape == (30, 40)
