"""Boundary with the stitcher and excerpt writer. Source ids are local to a page."""

from fractions import Fraction

from scorista.pipeline import downstream
from scorista.pipeline.edit import stitch_pages as build  # noqa: F401


def signs(score, part, bar, staff):
    """The clefs and the selected staff's key and time at the opening of a bar."""
    count = next(p.get("staves", 1) for p in score["parts"] if p["id"] == part)
    staff = min(staff, count)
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
            elif c.get("staff", staff) != staff:
                continue
            elif c["kind"] == "key":
                key = c["value"]
            elif c["kind"] == "time":
                time = c["value"]
    return clefs, key, time


def staff_answers(log):
    return {
        (st["page"], st["staff"]): st["part_of"]
        for tx in log["transactions"]
        for op in tx["ops"]
        if op["op"] == "structure.assign"
        for st in op["value"]["staves"]
    }


def overrides(pages, reading, log, answers=None):
    if answers is None:
        answers = staff_answers(log)
    indices = {pid: i for i, pid in enumerate(pages)}
    changes, names, breaks = [], {}, {}
    tie_pages = set()
    for tx in log["transactions"]:
        for op in tx["ops"]:
            kind, v = op["op"], op.get("value")
            target = op.get("target")
            if kind == "note.tie" and op["page"] in indices:
                tie_pages.add(op["page"])
            elif kind == "structure.break" and target["page"] in indices:
                # One choice per boundary (the staff that starts or continues a system).
                breaks.pop((target["page"], target["staff"]), None)
                breaks[target["page"], target["staff"]] = v
            elif kind in ("part.name", "score.change") and target["page"] in indices:
                page = indices[target["page"]]
                if kind == "part.name":
                    names[page, target["staff"]] = {**target, "page": page, "name": v}
                elif target["cell"] in reading(target["page"]).idx.cells:
                    change = {**target, "page": page, **v}
                    if not changes or changes[-1] != change:
                        changes.append(change)
    result = {"names": list(names.values())} if names else {}
    ties = [
        {"page": indices[pid], "note": note, "on": on}
        for pid in pages
        if pid in tie_pages
        for note, on in reading(pid).ties.items()
    ]
    if ties:
        result["ties"] = ties
    if answers and log["settings"]["instrument_rows"] == "ask":
        result["staff_map"] = [
            {"page": indices[pid], "staff": staff, "part_of": {**ref, "page": indices[ref["page"]]}}
            for (pid, staff), ref in answers.items()
            if pid in indices and ref["page"] in indices
        ]
    if changes:
        result["changes"] = changes
    if breaks:
        # System breaks are a layout correction: they hold under both instrument-row settings.
        result["breaks"] = [
            {"page": indices[pid], "staff": staff, "value": value}
            for (pid, staff), value in breaks.items()
        ]
    return result


def xml(score, review):
    return downstream.musicxml(score, review=review) if review else downstream.musicxml(score)


def helpers():
    from scorista.export import excerpt

    return excerpt
