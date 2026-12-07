"""One bar of a part, with the printed ink, the written pitches and the excerpt in agreement."""

from collections import defaultdict
from fractions import Fraction
from xml.etree import ElementTree

from scorista.export.musicxml import notated
from scorista.service.project import ProjectError

from . import score as engine
from .operations import TYPES

SEMITONES = {"C": 0, "D": 2, "E": 4, "F": 5, "G": 7, "A": 9, "B": 11}


def playback(view, part, first, last):
    score = view.stitched()
    parts = [p["id"] for p in score["parts"]]
    if not (0 <= first <= last < len(score["bars"])) or (part != "all" and part not in parts):
        raise ProjectError("Unknown part or range of bars")
    result = engine.helpers().play(score, parts if part == "all" else [part], first, last)
    notes = []
    for n in result["notes"]:
        source = score.sources.get(n.get("key"))
        key = None
        if source:
            pid = view.pages[source[0]][0]
            key = view.reading(pid).note_keys.get(source[1])
        notes.append({**n, "key": key})
    return {**result, "notes": notes}


def _signs(score, part, bar, count):
    clefs = [{"sign": "G", "line": 2, "octave": 0} for _ in range(count)]
    key, time = {"fifths": 0}, None
    for m in score["measures"]:
        if m["part"] != part or m["bar"] > bar:
            continue
        for c in m["changes"]:
            if m["bar"] == bar and Fraction(c["onset"]):
                continue
            if c["kind"] == "clef":
                clefs[c.get("staff", 1) - 1] = c["value"]
            elif c["kind"] == "key":
                key = c["value"]
            elif c["kind"] == "time":
                time = c["value"]
    return clefs, key, time


def _union(boxes):
    if boxes:
        return [
            min(b[0] for b in boxes),
            min(b[1] for b in boxes),
            max(b[2] for b in boxes),
            max(b[3] for b in boxes),
        ]
    return None


def bar_view(view, part, bar, context):
    cells = view.bar_cells(part, bar)
    score = view.stitched()
    first = max(0, bar - context)
    xml, order = engine.helpers().excerpt(score, part, first, bar)
    xml_notes = ElementTree.fromstring(xml).findall("./part/measure/note")
    indices = {}
    for i, nid in enumerate(order):
        indices.setdefault(nid, i)
    count = next(p["staves"] for p in view.parts if p["id"] == part)
    clef, key, time = _signs(score, part, bar, count)
    measure = next(m for m in score["measures"] if m["part"] == part and m["bar"] == bar)
    voices = defaultdict(list)
    for e in measure["events"]:
        src = score.sources.get(e["id"])
        if not src:
            continue
        r = view.reading(view.pages[src[0]][0])
        eid = src[1]
        if eid not in r.event_keys:
            continue
        raw = r.by_id[eid]
        legacy = r.links.get(eid, {})
        notes = []
        boxes = [
            r.marks[mid]["box"]
            for mid in raw.get("marks", legacy.get("marks", []))
            if mid in r.marks
        ]
        for n in e["notes"]:
            source = score.sources.get(n["id"])
            if not source or source[1] not in r.note_keys:
                continue
            nid = source[1]
            original = r.by_id[nid]
            nk = r.note_keys[nid]
            head = nk[2:] if nk.startswith("h:") else None
            mark = r.marks.get(head, {})
            if mark:
                boxes.append(mark["box"])
            octave = n["octave"]
            index = indices.get(n["id"])
            if index is not None:
                octave = int(xml_notes[index].findtext("pitch/octave", str(octave)))
            notes.append(
                dict(
                    key=nk,
                    step=n["step"],
                    alter=n["alter"],
                    octave=n["octave"],
                    midi=(octave + 1) * 12 + SEMITONES[n["step"]] + n["alter"],
                    position=original.get("position", mark.get("position", 0)),
                    accidental=original.get(
                        "accidental", r.links.get(nid, {}).get("accidental", n.get("accidental"))
                    ),
                    tie=bool(n.get("tie")),
                    head=head,
                    box=mark.get("box"),
                    by="user"
                    if nid in r.created or r.fields.get(nid) or mark.get("by") == "person"
                    else "model",
                )
            )
        rhythm = notated(Fraction(e["duration"]))
        index = indices.get(e["notes"][0]["id"] if e["notes"] else e["id"], -1)
        fields = r.fields.get(eid, set())
        note_type = raw.get("type", rhythm[0] if rhythm else None)
        voices[e.get("staff", 1), raw["voice"]].append(
            dict(
                key=r.event_keys[eid],
                kind=e["kind"],
                onset=e["onset"],
                duration=e["duration"],
                type=note_type if note_type in TYPES else None,
                dots=raw.get("dots", rhythm[1] if rhythm else 0),
                tuplet=raw.get("tuplet"),
                grace=e["grace"],
                articulations=e["articulations"],
                notes=notes,
                box=_union(boxes),
                by="user" if fields or any(n["by"] == "user" for n in notes) else "model",
                edited=sorted(fields),
                xml_index=index,
            )
        )
    lengths = [engine.helpers().duration_words(score, part, bar, st) for st in range(1, count + 1)]
    duration = max(lengths, key=lambda x: Fraction(x["total"]))
    unresolved = []
    for pid in dict.fromkeys(c["page"] for c in cells):
        selected = {c["cell"] for c in cells if c["page"] == pid}
        unresolved.extend(
            op for cid, op in view.reading(pid).unresolved if cid is None or cid in selected
        )
    return dict(
        revision=view.revision,
        part=part,
        bar=bar,
        number=view.bars[bar]["number"],
        cells=[{k: c[k] for k in ("page", "cell", "staff", "staff_id", "box")} for c in cells],
        musicxml=xml,
        previous=first < bar,
        clef=clef,
        key=key,
        time=time if duration["source"] != "unknown" else None,
        meter_source=duration["source"],
        total=duration["total"],
        expected=duration["expected"],
        words=duration["words"],
        voices=[
            dict(
                voice=v,
                staff=st,
                events=events,
                total=str(
                    max(
                        (
                            Fraction(e["onset"]) + Fraction(e["duration"])
                            for e in events
                            if not e["grace"]
                        ),
                        default=0,
                    )
                ),
            )
            for (st, v), events in sorted(voices.items())
        ],
        reasons=[why for c in cells for why in c["reasons"]],
        review=dict(
            checked=bool(cells) and all(c["checked"] for c in cells),
            expired=any(c["expired"] for c in cells),
        ),
        unresolved=unresolved,
    )
