"""Plan one reversible command. The caller publishes this plan with one project journal."""

from datetime import UTC, datetime

from scorista.service.project import ProjectError

from .document import ref
from .operations import digest, history_version, pages_of, stored_op


class Conflict(ProjectError):
    def __init__(self, message, revision):
        super().__init__(message, status=409)
        self.revision = revision


def receipt(log, action, body):
    signature = digest([action, body])
    for r in reversed(log["receipts"]):
        if r["request"] == body.get("request"):
            if r["digest"] != signature:
                raise Conflict("The request id was used for another command", log["revision"])
            return r["result"]
    if body.get("base_revision", log["revision"]) != log["revision"]:
        raise Conflict("The document has changed", log["revision"])
    return None


def _anchors(view, ops):
    for op in ops:
        if pages_of(op) - view.base.keys():
            raise ProjectError("A correction names a page without a current reading")
        kind = op["op"]
        if kind in ("score.change", "part.name", "review.set", "structure.break"):
            target = op["target"]
            idx = view.reading(target["page"]).idx
            if (target.get("staff") or target.get("cell")) not in (
                idx.staves if kind in ("part.name", "structure.break") else idx.cells
            ):
                raise ProjectError("Unknown staff or cell")
        if kind == "structure.assign":
            for st in op["value"]["staves"]:
                for anchor in (st, st["part_of"]):
                    if anchor["staff"] not in view.reading(anchor["page"]).idx.staves:
                        raise ProjectError("Unknown staff")
        if kind in ("cell.restore", "event.insert"):
            cell = op["target"] if kind == "cell.restore" else op["value"]["cell"]
            if cell not in view.reading(op["page"]).idx.cells:
                raise ProjectError("Unknown cell")


def _refused_breaks(view, ops):
    """A system break of this command that the stitched score cannot apply is refused with
    the stitcher's reason, so that the journal never takes it."""
    wanted = {
        (op["target"]["page"], op["target"]["staff"]) for op in ops if op["op"] == "structure.break"
    }
    if not wanted:
        return
    pages = list(view.effective)
    for b in getattr(view.stitched(), "breaks", ()):
        if not b["applied"] and 0 <= b["page"] < len(pages):
            if (pages[b["page"]], b["staff"]) in wanted:
                raise ProjectError(f"This system change cannot be made. {b['reason']}")


def _differences(old, new):
    writes = {}
    for pid, files in new.effective.items():
        if files is old.effective[pid]:
            continue
        for stage in ("layout", "symbols", "events", "flags"):
            value = files[stage]
            if value != old.effective[pid][stage]:
                writes[pid, stage] = None if value == old.base[pid][stage] else value
    return writes


def _cell_changes(old, new):
    before = {(c["page"], c["cell"]): c for c in old.cells}
    changed, reopened = [], []
    for c in new.cells:
        prev = before.get((c["page"], c["cell"]))
        pid, cid = c["page"], c["cell"]
        if (
            c != prev
            or old.reading(pid).cells.get(cid) != new.reading(pid).cells.get(cid)
            or old.cell_digest(pid, cid) != new.cell_digest(pid, cid)
        ):
            changed.append(ref(c))
        if prev and prev["checked"] and c["expired"]:
            reopened.append(ref(c))
    return changed, reopened


def _command(old, log, body):
    ops = [stored_op(op) for op in body["ops"]]
    _anchors(old, ops)
    tx = dict(
        id=f"t{log['revision']}",
        time=datetime.now(UTC).isoformat(timespec="seconds"),
        request=body["request"],
        label=body["label"],
        ops=ops,
    )
    log["transactions"].append(tx)
    pids = {p for op in ops for p in pages_of(op)}
    new = old.after(log, {op["page"] for op in ops if "page" in op}, tx)
    _refused_breaks(new, ops)
    for op in ops:
        if op["op"] == "event.tremolo" or (
            op["op"] == "event.duration" and "partner" in op["value"]
        ):
            # Reject an invalid new command. Keep previously saved choices dormant if
            # a later mark change has separated the original two anchors.
            for _, issue in new.reading(op["page"]).unresolved:
                if issue["transaction"] == tx["id"] and ops[issue["op"]] is op:
                    raise ProjectError(issue["text"])
    for op in ops:
        if op["op"] == "review.set":
            t = op["target"]
            op["digest"] = new.cell_digest(t["page"], t["cell"]) if op["value"]["checked"] else None
    writes = _differences(old, new)
    pids.update(pid for pid, _ in writes)
    checked = any(new.reviews.get(key) != old.reviews.get(key) for key in new.reviews)
    released = any(
        op["op"] == "cell.restore"
        and (
            old.reading(op["page"]).unresolved != new.reading(op["page"]).unresolved
            or old.reading(op["page"]).fields != new.reading(op["page"]).fields
        )
        for op in ops
    )
    changed = bool(
        writes
        or new.overrides != old.overrides
        or new.answers != old.answers
        or checked
        or released
    )
    if changed:
        log["undone"] = []
        # Undo and redo move transactions without dropping any. Only a new
        # command changes which operations the reader must understand.
        log["version"] = history_version(log)
        cells, reopened = _cell_changes(old, new)
        pids.update(c["page"] for c in cells)
        created = [
            v
            for op in ops
            if op["op"] in ("note.add", "event.insert", "mark.add")
            for v in [op["value"]["id"], *(n["id"] for n in op["value"].get("notes", []))]
            if v in new.reading(op["page"]).created
        ]
    else:
        log["transactions"].pop()
        new = old.after(log, set())
        cells, reopened, created = [], [], []
    result = dict(
        revision=log["revision"],
        transaction=tx["id"] if changed else None,
        label=tx["label"],
        pages=sorted(pids) if changed else [],
        cells=cells,
        reopened=reopened,
        created=created,
    )
    return new, writes, result


def plan(old, action, body):
    log = {
        **old.log,
        "transactions": list(old.log["transactions"]),
        "undone": list(old.log["undone"]),
    }
    if action == "cursor":
        cells = old.bar_cells(body["part"], body["bar"])
        if not cells:
            raise ProjectError("This bar has no cell for a cursor")
        part = next(p for p in old.parts if p["id"] == body["part"])
        cell = cells[0]
        if "staff" in body:
            cell = next((c for c in cells if c["staff"] == body["staff"]), None)
            if cell is None:
                raise ProjectError("This bar has no such staff")
        log["cursor"] = dict(part_anchor=part["anchor"], cell=ref(cell), order=body["order"])
        if "staff" in body:
            log["cursor"]["staff"] = body["staff"]
        new, writes, result = old.after(log, set()), {}, {}
        new._score = old.stitched()
    else:
        log["revision"] += 1
        if action == "commands":
            new, writes, result = _command(old, log, body)
        elif action == "settings":
            log["settings"] = dict(body["settings"])
            new = old.after(log, set())
            writes = _differences(old, new)
            result = {"revision": log["revision"]}
        else:
            active, undone = log["transactions"], log["undone"]
            source, dest = (active, undone) if action == "undo" else (undone, active)
            if not source:
                raise Conflict(f"Nothing to {action}", old.revision)
            tx = source.pop()
            dest.append(tx)
            pids = {p for op in tx["ops"] for p in pages_of(op)}
            new = old.after(log, {op["page"] for op in tx["ops"] if "page" in op})
            writes = _differences(old, new)
            pids.update(pid for pid, _ in writes)
            result = dict(
                revision=log["revision"],
                transaction=tx["id"],
                label=tx["label"],
                pages=sorted(pids & old.base.keys()),
            )
        if "request" in body:
            log["receipts"] = [
                *log["receipts"][-199:],
                dict(request=body["request"], digest=digest([action, body]), result=result),
            ]
    return new, writes, result
