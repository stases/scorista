"""Two checks of an exported MusicXML: the MusicXML 4.0 schema (the XSD files in
tests/data/musicxml-4.0, read without network), and Verovio, the generator's engraver:
whether it loads the file, and how many bars and notes per bar and part it reads."""

from __future__ import annotations

from collections import Counter
from pathlib import Path

import verovio
from lxml import etree

XSD = Path(__file__).parents[2] / "tests" / "data" / "musicxml-4.0"
MEI = "{http://www.music-encoding.org/ns/mei}"
_SCHEMA = None


def schema() -> etree.XMLSchema:
    """The MusicXML 4.0 schema with its two imports pointed at the local copies."""
    global _SCHEMA
    if _SCHEMA is None:
        text = (XSD / "musicxml.xsd").read_text(encoding="utf-8")
        for name in ("xml.xsd", "xlink.xsd"):
            text = text.replace(f"http://www.musicxml.org/xsd/{name}", (XSD / name).as_uri())
        parser = etree.XMLParser(no_network=True, resolve_entities=False)
        _SCHEMA = etree.XMLSchema(etree.fromstring(text.encode(), parser, base_url=XSD.as_uri()))
    return _SCHEMA


def xsd_problems(xml: str) -> list:
    parser = etree.XMLParser(no_network=True, resolve_entities=False, load_dtd=False)
    doc = etree.fromstring(xml.encode(), parser)
    s = schema()
    return [] if s.validate(doc) else [str(e) for e in s.error_log]


def verovio_counts(xml: str) -> tuple[int, Counter]:
    """Bars Verovio reads, and notes per (bar position, staff number) in its MEI."""
    tk = verovio.toolkit()
    tk.setOptions({"xmlIdSeed": 1})
    if not tk.loadData(xml):
        raise RuntimeError(f"Verovio could not load the export: {tk.getLog()}")
    root = etree.fromstring(tk.getMEI().encode())
    measures = list(root.iter(f"{MEI}measure"))
    notes = Counter()
    for k, m in enumerate(measures):
        for staff in m.iter(f"{MEI}staff"):
            notes[(k, int(staff.get("n")))] += sum(1 for _ in staff.iter(f"{MEI}note"))
    return len(measures), notes


def score_counts(score: dict) -> tuple[int, Counter]:
    """The same counts from score.json: bars, and notes per (bar, part number from 1). Verovio
    reads the bars of a multi-bar rest that every part has as one, so they count as one here
    too."""
    parts = [p["id"] for p in score["parts"]]
    position, skip = {}, 0
    for b in range(len(score["bars"])):
        position[b] = b - skip
        rests = [m.get("multirest") or 1 for m in score["measures"] if m["bar"] == b]
        skip += min(rests) - 1
    notes = Counter()
    for m in score["measures"]:
        key = (position[m["bar"]], parts.index(m["part"]) + 1)
        notes[key] += sum(len(e["notes"]) for e in m["events"])
    return len(score["bars"]) - skip, notes
