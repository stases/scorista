"""Boundary with the stitcher and excerpt writer. Source ids are local to a page."""

from scorista.pipeline import downstream
from scorista.pipeline.edit import stitch_pages as build  # noqa: F401


def overrides(pages, reading, log, answers):
    indices = {pid: i for i, pid in enumerate(pages)}
    ties, changes, names = {}, [], {}
    for tx in log["transactions"]:
        for op in tx["ops"]:
            kind, v = op["op"], op.get("value")
            target = op.get("target")
            if kind == "note.tie" and op["page"] in indices:
                pid = op["page"]
                found = reading(pid).keys.get(target)
                if found and found[2]:
                    note = found[2]["id"]
                    ties[pid, note] = {"page": indices[pid], "note": note, "on": v}
            elif kind in ("part.name", "score.change") and target["page"] in indices:
                page = indices[target["page"]]
                if kind == "part.name":
                    names[page, target["staff"]] = {**target, "page": page, "name": v}
                elif target["cell"] in reading(target["page"]).idx.cells:
                    change = {**target, "page": page, **v}
                    if not changes or changes[-1] != change:
                        changes.append(change)
    result = {k: list(vals.values()) for k, vals in (("ties", ties), ("names", names)) if vals}
    if answers and log["settings"]["instrument_rows"] == "ask":
        result["staff_map"] = [
            {"page": indices[pid], "staff": staff, "part_of": {**ref, "page": indices[ref["page"]]}}
            for (pid, staff), ref in answers.items()
            if pid in indices and ref["page"] in indices
        ]
    if changes:
        result["changes"] = changes
    return result


def xml(score, review):
    return downstream.musicxml(score, review=review) if review else downstream.musicxml(score)


def helpers():
    from scorista.export import excerpt

    return excerpt
