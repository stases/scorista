"""Contract doubles used only when the two neighbouring packages are absent."""

from copy import deepcopy
from fractions import Fraction
from types import SimpleNamespace
from xml.etree import ElementTree

import pytest

from scorista.edits import score as engine
from scorista.edits.operations import digest
from scorista.export import musicxml
from scorista.stitch.build import Page, _Builder


def _build(pages, overrides):
    pages = [Page(k, *deepcopy(p)) for k, p in enumerate(pages)]
    for p in pages:
        for c in p.events["cells"]:
            for event in c["events"]:
                for n in event["notes"]:
                    if n.get("head") and n.get("position") is not None:
                        p.marks[n["head"]]["position"] = n["position"]
    builder = _Builder(pages, "document")
    result = builder.run()
    result.cells = {}
    for page in pages:
        for c in page.layout["cells"]:
            anchor = page.k, c["id"]
            row = builder.staff_part[page.k, c["staff"]]
            result.cells[anchor] = (
                builder.score_part[row],
                builder.score_staff[row],
                *builder.cell_bar[anchor],
            )
    result.sources = {}
    for e in builder.events:
        if ":" in e.id:
            result.sources[e.e["id"]] = e.page, e.id.split(":", 1)[1]
            for n in e.notes:
                result.sources[n.id] = e.page, n.src
    for v in overrides.get("names", []):
        row = builder.staff_part[v["page"], v["staff"]]
        next(p for p in result["parts"] if p["id"] == builder.score_part[row])["name"] = v["name"]
    return result


def _measure(s, p, b):
    return next(m for m in s["measures"] if m["part"] == p and m["bar"] == b)


def _excerpt(score, p, first, last):
    part = next(p_ for p_ in score["parts"] if p_["id"] == p)
    measures = [dict(_measure(score, p, b), bar=b - first) for b in range(first, last + 1)]
    bars = [dict(score["bars"][b], index=b - first) for b in range(first, last + 1)]
    result = deepcopy(score)
    result.update(parts=[part], measures=measures, bars=bars, spans=[])
    if first:
        measures[0]["changes"] = _measure(score, p, 0)["changes"]
    order = [n["id"] for m in measures for e in m["events"] for n in (e["notes"] or [e])]
    return musicxml(result), order


def _digest(score, part, bar, staff):
    return digest(
        [
            (
                e["onset"],
                e["duration"],
                e["grace"],
                [(n["step"], n["alter"], n["octave"], n["tie"]) for n in e["notes"]],
            )
            for e in _measure(score, part, bar)["events"]
            if e.get("staff", 1) == staff
        ]
    )


def _words(score, part, bar, staff):
    total = max(
        (
            Fraction(e["onset"]) + Fraction(e["duration"])
            for e in _measure(score, part, bar)["events"]
            if e.get("staff", 1) == staff
        ),
        default=0,
    )
    return dict(total=str(total), expected=None, source="unknown", meter=None, words="Time unknown")


def _xml(score, review):
    xml = musicxml(score)
    if review is None:
        return xml
    root = ElementTree.fromstring(xml)
    meta = ElementTree.SubElement(root, "identification")
    ElementTree.SubElement(meta, "miscellaneous-field", name="scorista-review").text = digest(
        review
    )
    return ElementTree.tostring(root, encoding="unicode")


def _structure(s):
    parts = []
    for p in s.stitched()["parts"]:
        cell = next(c for c in s.cells if c["part"] == p["id"])
        parts.append(
            dict(
                id=p["id"],
                name=p["name"],
                staves=p.get("staves", 1),
                anchor=dict(page=cell["page"], staff=cell["staff_id"]),
            )
        )
    return dict(revision=s.revision, settings=s.settings, parts=parts, systems=[], questions=[])


@pytest.fixture
def editor_packages(monkeypatch):
    import importlib.util
    import sys

    if importlib.util.find_spec("scorista.export.excerpt") is None:
        monkeypatch.setattr(engine, "build", _build)
        monkeypatch.setattr(engine, "xml", _xml)
        monkeypatch.setattr(
            engine,
            "helpers",
            lambda: SimpleNamespace(
                digest=_digest,
                duration_words=_words,
                excerpt=_excerpt,
                play=lambda *args: dict(notes=[], tempo=84, tempo_source="assumed", length="1"),
            ),
        )
    if importlib.util.find_spec("scorista.service.structure") is None:
        monkeypatch.setitem(
            sys.modules,
            "scorista.service.structure",
            SimpleNamespace(
                structure_view=_structure,
                match=lambda service, page, block: [],
            ),
        )
