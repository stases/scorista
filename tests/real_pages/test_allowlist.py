import json

import pytest
from allowlist import SEALED, VALIDATION, WORKS, Allowed, Refused, find_pdf, legato_pages, resolve

VALID = ["IMSLP28078", "IMSLP407265"]
SEALED_WORKS = sorted(w for w, (_, part) in WORKS.items() if part == SEALED)


def test_split_matches_decision():
    assert sorted(w for w, (_, part) in WORKS.items() if part == VALIDATION) == sorted(VALID)
    assert len(SEALED_WORKS) == 5


def test_validation_works_allowed():
    allowed = resolve(VALID, sealed_run=False)
    assert allowed == Allowed(VALIDATION, tuple(VALID))


@pytest.mark.parametrize("work", SEALED_WORKS)
def test_sealed_work_refused(work):
    with pytest.raises(Refused, match="sealed"):
        resolve([work], sealed_run=False)
    with pytest.raises(Refused):
        resolve([*VALID, work], sealed_run=False)


def test_sealed_run_takes_only_sealed_works():
    assert resolve(SEALED_WORKS, sealed_run=True).split == SEALED
    with pytest.raises(Refused):
        resolve(VALID, sealed_run=True)
    with pytest.raises(Refused):
        resolve([SEALED_WORKS[0], VALID[0]], sealed_run=True)


@pytest.mark.parametrize("works", [[], ["IMSLP99999"], ["28078"], ["imslp28078"]])
def test_unknown_or_missing_refused(works):
    with pytest.raises(Refused):
        resolve(works, sealed_run=False)


def test_legato_page_checks():
    allowed = resolve(VALID, sealed_run=False)
    index = {
        "IMSLP28078_Haydn_Op76No2 3": "IMSLP28078",
        "IMSLP17231_Elgar_Op83 1": "IMSLP17231",
        "IMSLP28078_Haydn_Op76No2 4": "IMSLP17231",
    }
    assert allowed.check_legato("IMSLP28078_Haydn_Op76No2 3", index) == ("IMSLP28078", 3)
    with pytest.raises(Refused):
        allowed.check_legato("IMSLP17231_Elgar_Op83 1", index)
    with pytest.raises(Refused):  # works index and file name disagree
        allowed.check_legato("IMSLP28078_Haydn_Op76No2 4", index)
    with pytest.raises(Refused):
        allowed.check_legato("IMSLP28078_Haydn_Op76No2", index)


def test_pdf_checks(tmp_path):
    allowed = resolve(VALID, sealed_run=False)
    for part, name in [(VALIDATION, "IMSLP28078-PMLP1-x.pdf"), (SEALED, "IMSLP17231-PMLP2-y.pdf")]:
        (tmp_path / part).mkdir(exist_ok=True)
        (tmp_path / part / name).write_bytes(b"%PDF")
    assert find_pdf(allowed, tmp_path, "IMSLP28078").name == "IMSLP28078-PMLP1-x.pdf"
    with pytest.raises(Refused):
        find_pdf(allowed, tmp_path, "IMSLP17231")
    with pytest.raises(Refused):
        allowed.check_pdf(tmp_path / SEALED / "IMSLP17231-PMLP2-y.pdf", tmp_path, "IMSLP28078")
    with pytest.raises(Refused):  # right ID prefix, wrong folder
        (tmp_path / SEALED / "IMSLP28078-z.pdf").write_bytes(b"%PDF")
        allowed.check_pdf(tmp_path / SEALED / "IMSLP28078-z.pdf", tmp_path, "IMSLP28078")
    with pytest.raises(Refused):  # missing PDF
        find_pdf(allowed, tmp_path, "IMSLP407265")


def test_legato_pages_only_index_of_allowed_works(tmp_path):
    rows = [
        ("IMSLP28078_Haydn_Op76No2 2", "IMSLP28078", "Haydn_Op76No2"),
        ("IMSLP17231_Elgar_Op83 1", "IMSLP17231", "Elgar_Op83"),
        ("IMSLP28078_Haydn_Op76No2 1", "IMSLP28078", "Haydn_Op76No2"),
        ("IMSLP407265_Dvorak_Op51 1", "IMSLP407265", "Dvorak_Op51"),
    ]
    (tmp_path / "works.tsv").write_text(
        "filename\timslp_file_id\twork\n" + "".join("\t".join(r) + "\n" for r in rows)
    )
    with open(tmp_path / "pages.jsonl", "w") as f:
        for i, (name, _, _) in enumerate(rows):
            f.write(
                json.dumps({"filename": name, "image_imslp": f"pages/{i}/image_imslp.png"}) + "\n"
            )
    pages = legato_pages(resolve(VALID, sealed_run=False), tmp_path)
    assert [e["page"] for e in pages["IMSLP28078"]] == [1, 2]
    assert [e["filename"] for e in pages["IMSLP407265"]] == ["IMSLP407265_Dvorak_Op51 1"]
    assert all("Elgar" not in e["filename"] for v in pages.values() for e in v)
