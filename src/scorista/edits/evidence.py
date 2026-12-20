"""Editor findings that need the surviving notes and the marks behind them.

A filled and an open reading of the same ink can produce two unison notes
on one stem. Keep the original reading. Only the player decides whether that
is a double stop or an extra note. The same applies to faint performance signs.
"""

from collections import defaultdict

from scorista.pipeline.layout import iou

HEADS = ("notehead.black", "notehead.half", "notehead.whole")
# An overlap of 0.5 is already ambiguous to assembly. Here require nearly
# identical boxes, a shared event, a shared position and competing shapes.
SAME_INK = 0.90


def competing_heads(reading, events):
    for event in events:
        if len(event["notes"]) < 2 or event["grace"]:
            continue
        groups = defaultdict(list)
        for n in event["notes"]:
            groups[n.get("position")].append(n)
        for position, group in groups.items():
            if position is None or len(group) != 2:
                continue
            marks = [reading.marks.get(n.get("head"), {}) for n in group]
            if any(
                m.get("by") != "model" or m.get("cls") not in HEADS or m.get("position") != position
                for m in marks
            ):
                continue
            a, b = marks
            if a["cls"] != b["cls"] and iou(a["box"], b["box"]) >= SAME_INK:
                yield group


def sign_finding(reading, flag):
    """Reuse the page's confidence checks, including old projects with low_score."""
    if flag["kind"] not in ("low_score", "weak_beam") or len(flag["marks"]) != 1:
        return flag
    mid = flag["marks"][0]
    cls = reading.marks.get(mid, {}).get("cls", "")
    if cls.startswith("tremolo.") or cls == "beam.tremolo":
        field, text = "tremolo", "Check the tremolo strokes against the scan."
    elif cls.startswith("fermata."):
        field, text = "fermata", "Check the fermata against the scan."
    else:
        return flag
    for e in reading.cells.get(flag["cell"], {}).get("events", []):
        if mid not in e.get("marks", ()):
            continue
        present = e.get("tremolo") if field == "tremolo" else field in e.get("notations", ())
        if present and field not in reading.fields.get(e["id"], ()):
            return {**flag, "kind": "weak_" + field, "text": text}
        return None  # The player changed or removed this sign.
    return flag  # Keep a weak beam even if it did not attach.


def single_copy(view, cells):
    """Offer to remove a duplicate tone. This cannot shorten or remove the event."""
    if len(cells) != 1:
        return None
    page, cid = cells[0]["page"], cells[0]["cell"]
    r = view.reading(page)
    if cid in r.edited:
        return None
    events = r.cells.get(cid, {}).get("events", ())
    pairs = list(competing_heads(r, events))
    if not pairs or len({e["voice"] for e in events}) != 1:
        return None

    score = view.stitched()
    k = list(view.effective).index(page)
    part, _, bar, count = score.cells[k, cid]
    if count != 1 or len(view.bar_cells(part, bar)) != 1:
        return None
    notes = {
        score.sources[n["id"]]: n
        for e in score._measures[part, bar]["events"]
        for n in e["notes"]
        if n["id"] in score.sources
    }
    linked = {
        span[side]
        for c in r.cells.values()
        for span in c.get("spans", ())
        for side in ("start", "end")
    }
    ops = []
    for pair in pairs:
        printed = [notes.get((k, n["id"])) for n in pair]
        if not all(printed) or len({(n["step"], n["alter"], n["octave"]) for n in printed}) != 1:
            return None
        # A tie from the previous page or a slur owned by a different cell
        # can end here. Never remove the note carrying that information.
        spare = [
            n
            for n, note in zip(pair, printed, strict=True)
            if n["id"] not in linked
            and note["id"] not in score._incoming
            and not (n.get("tie") or note["tie"] or note.get("accidental") or n.get("accidental"))
        ]
        if not spare:
            return None
        # The assembler uses the shortest value of the competing shapes.
        drop = max(spare, key=lambda n: HEADS.index(r.marks[n["head"]]["cls"]))
        ops.append(dict(op="note.delete", page=page, target=r.note_keys[drop["id"]]))
    return dict(
        label="Keep one copy of the note" if len(ops) == 1 else f"Remove {len(ops)} extra copies",
        reason=(
            "The same ink was read twice at one pitch. "
            if len(ops) == 1
            else f"The same ink was read twice in {len(ops)} places. "
        )
        + "Apply only if each spot shows one note. The rhythm stays the same.",
        ops=ops,
    )
