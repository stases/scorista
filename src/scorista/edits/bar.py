"""One bar of a part, with the printed ink, the written pitches and the excerpt in agreement."""

from collections import defaultdict
from fractions import Fraction
from xml.etree import ElementTree

from scorista.export.musicxml import notated
from scorista.service.project import ProjectError

from . import score as engine
from .operations import TYPES
from .reasons import EMPTY, unique_reasons
from .replay import partner_key
from .suggestions import suggestions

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


def _union(boxes):
    if boxes:
        return [
            min(b[0] for b in boxes),
            min(b[1] for b in boxes),
            max(b[2] for b in boxes),
            max(b[3] for b in boxes),
        ]
    return None


def _ink(view, cell):
    reading = view.reading(cell["page"])
    cid = cell["cell"]
    edges = {}
    for side in ("left", "right"):
        edge = reading.idx.barlines.get(reading.idx.cells[cid][side])
        edges[side] = edge if edge and edge["kind"] != "invisible" else None
    return {
        **{k: cell[k] for k in ("page", "cell", "staff", "staff_id", "box")},
        "lines": reading.idx.staves[cell["staff_id"]]["lines"],
        "marks": [
            {
                "id": m["id"],
                "cls": m["cls"],
                "box": m["box"],
                "by": "user" if m["by"] == "person" else "model",
            }
            for m in reading.marks.values()
            if m["cell"] == cid
        ],
        "edges": edges,
    }


def _contents(view, part, bar, context, staff):
    cells = view.bar_cells(part, bar)
    score = view.stitched()
    first = max(0, bar - context)
    xml, order = engine.helpers().excerpt(score, part, first, bar)
    xml_notes = ElementTree.fromstring(xml).findall("./part/measure/note")
    indices = {}
    for i, nid in enumerate(order):
        indices.setdefault(nid, i)
    clef, key, _ = engine.signs(score, part, bar, staff or 1)
    count = len(clef)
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
        paired = (raw.get("tremolo") or {}).get("type") in ("start", "stop")
        rhythm = notated(Fraction(e["duration"]) * (2 if paired else 1))
        index = indices.get(e["notes"][0]["id"] if e["notes"] else e["id"], -1)
        fields = r.fields.get(eid, set())
        note_type = raw.get("type", rhythm[0] if rhythm else None)
        if paired and rhythm and note_type is None:
            note_type = rhythm[0]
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
                fermata="fermata" in e.get("notations", ()),
                tremolo=(
                    {**raw["tremolo"], "partner": partner_key(r, eid)}
                    if raw.get("tremolo")
                    else None
                ),
                notes=notes,
                box=_union(boxes),
                by="user" if fields or any(n["by"] == "user" for n in notes) else "model",
                edited=sorted(fields),
                xml_index=index,
            )
        )
    shown = [c for c in cells if not staff or c["staff"] == min(staff, count)]
    # Only an entirely empty part-bar gets the empty reason in the combined view.
    populated = [c for c in shown if not any(r["text"] == EMPTY for r in c["reasons"])]
    shown = populated or shown
    lengths = {
        st: engine.helpers().bar_duration(score, part, bar, st)
        for st in sorted({c["staff"] for c in shown} or {min(staff or 1, count)})
    }
    duration, length_reason = max(lengths.values(), key=lambda item: Fraction(item[0]["total"]))
    reasons = unique_reasons(
        r
        for c in shown
        for r in c["reasons"]
        if r["kind"] != "bar_duration"
        or r["text"] != lengths[c["staff"]][1]
        or r["text"] == length_reason
    )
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
        cells=[_ink(view, c) for c in cells],
        next_change=engine.helpers().next_change(score, part, bar, min(staff or 1, count)),
        musicxml=xml,
        previous=first < bar,
        clef=clef,
        key=key,
        time=duration["meter"],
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
        reasons=reasons,
        review=dict(
            checked=bool(cells) and all(c["checked"] for c in cells),
            expired=any(c["expired"] for c in cells),
        ),
        unresolved=unresolved,
    )


def _reading_value(bar):
    # Compare one bar without its check, edit provenance, or regenerated XML ids.
    xml = ElementTree.fromstring(bar["musicxml"])
    for note in xml.iter("note"):
        note.attrib.pop("id", None)
    # The writer chooses divisions for the entire score. A new sixteenth in a
    # different bar can rescale every tick in this otherwise identical excerpt.
    divisions = xml.find(".//divisions")
    if divisions is not None:
        unit = int(divisions.text)
        divisions.text = "1"
        for duration in xml.iter("duration"):
            duration.text = str(Fraction(int(duration.text), unit))
        for offset in xml.iter("offset"):
            offset.text = str(Fraction(int(offset.text), unit))
    cells = []
    for cell in bar["cells"]:
        marks = [(m["id"], m["cls"], m["box"]) for m in cell["marks"]]
        edges = {
            k: {f: v for f, v in e.items() if f not in ("by", "score")} if e else None
            for k, e in cell["edges"].items()
        }
        cells.append({**cell, "marks": marks, "edges": edges})
    events = [
        (
            v["staff"],
            v["voice"],
            e["type"],
            e["dots"],
            e["tuplet"],
            [(n["key"], n["position"], n["accidental"]) for n in e["notes"]],
        )
        for v in bar["voices"]
        for e in v["events"]
    ]
    return ElementTree.tostring(xml), cells, events, bar["time"], bar["expected"]


def bar_view(view, part, bar, context, original=False):
    shown = _bar_view(view, part, bar, context, original)
    if (
        not original
        and shown["reasons"]
        and not shown["review"]["checked"]
        and not shown["unresolved"]
    ):
        proposals = suggestions(view, shown["cells"])
        if proposals:
            shown["suggestions"] = proposals
    return shown


def _bar_view(view, part, bar, context, original):
    cursor = view.cursor() or {}
    staff = cursor.get("staff") if cursor.get("part") == part else None
    baseline = view.original
    if not view.log["transactions"]:
        return {**_contents(view, part, bar, context, staff), "changed": False}
    current = _contents(view, part, bar, 0, staff)
    # A split, join or reassignment can leave both indices valid but put different
    # music there. Use the printed cell, preserving the offset in a multi-bar rest.
    source_part, source_bar, source_staff = part, bar, staff
    for cell in current["cells"]:
        if staff and cell["staff"] != staff:
            continue
        key = list(baseline.base).index(cell["page"]), cell["cell"]
        location = baseline.stitched().cells.get(key)
        if location:
            source_part, row, start, count = location
            offset = bar - view.stitched().cells[key][2]
            source_bar = start + min(offset, count - 1)
            source_staff = row if staff else None
            break
    else:
        if part not in {p["id"] for p in baseline.parts} or bar >= len(baseline.bars):
            if original:
                raise ProjectError("This bar has no original reading")
            return {
                **(_contents(view, part, bar, context, staff) if context else current),
                "changed": True,
            }
    source = _contents(baseline, source_part, source_bar, 0, source_staff)
    changed = _reading_value(current) != _reading_value(source)
    shown = source if original else current
    if context:
        shown = (
            _contents(baseline, source_part, source_bar, context, source_staff)
            if original
            else _contents(view, part, bar, context, staff)
        )
    return {**shown, "revision": view.revision, "changed": changed}
