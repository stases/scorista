"""Validate the editor wire types before a request can enter the journal."""

import hashlib
import json
import re

from scorista.formats import _check as c
from scorista.formats.schema import ACCIDENTAL_NAMES
from scorista.service.project import ProjectError


def fields(optional=(), **members):
    """JSON request objects are unordered. Stage file objects have a separate schema."""
    required = members.keys() - optional

    def check(value, where, errors):
        if not isinstance(value, dict) or value.keys() - members or required - value.keys():
            errors.append(
                f"{where} needs {', '.join(k for k in members if k in required)}"
                + (f" (optional: {', '.join(optional)})" if optional else "")
            )
            return False
        return all(members[k](v, f"{where}.{k}", errors) for k, v in value.items())

    check.ordered = lambda value: {
        k: ordered(test, value[k]) for k, test in members.items() if k in value
    }
    return check


def ordered(check, value):
    """Use the field table's order on disk regardless of the window's JSON key order."""
    return check.ordered(value) if hasattr(check, "ordered") else value


def items(check, **limits):
    validate_items = c.list_of(check, **limits)
    validate_items.ordered = lambda values: [ordered(check, v) for v in values]
    return validate_items


def variants(tag, schemas):
    check = c.tagged(tag, schemas)
    check.ordered = lambda value: ordered(schemas[value[tag]], value)
    return check


def pattern(regex):
    return c.typed(lambda v: isinstance(v, str) and re.fullmatch(regex, v), regex)


PAGE = pattern(r"[0-9]{4}")
NOTE = pattern(r"[hu]:[A-Za-z0-9][A-Za-z0-9_.-]{0,63}")
EVENT = pattern(r"[hru]:[A-Za-z0-9][A-Za-z0-9_.-]{0,63}")
NEW = pattern(r"u[0-9a-fA-F]{8}")
POSITION = c.int_range(-20, 20)
BOX = c.typed(
    lambda v: (
        isinstance(v, list)
        and len(v) == 4
        and all(map(c.is_num, v))
        and v[0] < v[2]
        and v[1] < v[3]
    ),
    "a box with positive width and height",
)
ACC = c.nullable(c.enum(*ACCIDENTAL_NAMES))
TYPES = ("whole", "half", "quarter", "eighth", "16th", "32nd", "64th")
TYPE = c.enum(*TYPES)
DOTS = c.int_range(0, 3)
NOTE_VALUE = fields(id=NEW, position=POSITION, accidental=ACC)
CELL = fields(page=PAGE, cell=c.ID)
STAFF = fields(page=PAGE, staff=c.ID)
SETTING = fields(instrument_rows=c.enum("ask", "auto"))
CURSOR_FIELDS = {"order": c.enum("part", "system"), "staff": c.int_range(1, 2)}
CURSOR = fields(optional=("staff",), part=c.ID, bar=c.int_range(0), **CURSOR_FIELDS)
CHANGES = {
    "clef": fields(
        sign=c.enum("G", "F", "C", "percussion"), line=c.int_range(1, 5), octave=c.int_range(-2, 2)
    ),
    "key": fields(fifths=c.int_range(-7, 7)),
    "time": fields(beats=c.int_range(1), beat_type=c.int_range(1)),
}


def operation(name, **members):
    return fields(op=c.const(name), **members)


PAGE_OPS = {
    "note.position": (NOTE, c.INT),
    "note.accidental": (NOTE, ACC),
    "note.add": (EVENT, NOTE_VALUE),
    "note.delete": (NOTE, None),
    "note.tie": (NOTE, c.BOOL),
    "event.duration": (
        EVENT,
        fields(optional=("partner",), type=TYPE, dots=DOTS, partner=c.nullable(EVENT)),
    ),
    "event.fermata": (EVENT, c.BOOL),
    "event.tremolo": (EVENT, fields(strokes=c.int_range(0, 8), partner=c.nullable(EVENT))),
    "event.articulation": (EVENT, fields(name=c.enum("accent", "staccato", "tenuto"), on=c.BOOL)),
    "event.rest": (EVENT, None),
    "event.insert": (
        None,
        fields(
            optional=("whole_bar",),
            id=NEW,
            cell=c.ID,
            voice=c.int_range(1),
            before=c.nullable(EVENT),
            kind=c.enum("note", "rest"),
            type=TYPE,
            dots=DOTS,
            notes=items(NOTE_VALUE),
            whole_bar=c.BOOL,
        ),
    ),
    "event.delete": (EVENT, None),
    "cell.restore": (c.ID, None),
    "mark.add": (None, fields(id=c.ID, staff=c.ID, cls=c.CLASS, box=BOX)),
    "mark.class": (c.ID, c.CLASS),
    "mark.move": (c.ID, fields(box=BOX)),
    "mark.delete": (c.ID, None),
    "barline.move": (c.ID, fields(crossings=items(fields(staff=c.ID, x=c.NUM), min_n=1))),
}
OPS = {
    k: operation(
        k, page=PAGE, **({"target": key} if key else {}), **({"value": val} if val else {})
    )
    for k, (key, val) in PAGE_OPS.items()
}
OPS.update(
    {
        "score.change": operation(
            "score.change",
            target=CELL,
            value=variants(
                "kind",
                {
                    k: fields(kind=c.const(k), value=v, through=c.enum("next", "end"))
                    for k, v in CHANGES.items()
                },
            ),
        ),
        "part.name": operation("part.name", target=STAFF, value=c.NONEMPTY),
        "structure.assign": operation(
            "structure.assign",
            value=fields(staves=items(fields(page=PAGE, staff=c.ID, part_of=STAFF), min_n=1)),
        ),
        # True: a new system starts at this staff. False: this staff's system continues the
        # one just above it on the page.
        "structure.break": operation("structure.break", target=STAFF, value=c.BOOL),
        "review.set": operation(
            "review.set", target=CELL, value=fields(layer=c.const("notes"), checked=c.BOOL)
        ),
    }
)
BASE = {"request": c.NONEMPTY, "base_revision": c.int_range(0)}
BODIES = {
    "commands": fields(**BASE, label=c.NONEMPTY, ops=c.list_of(c.tagged("op", OPS))),
    "undo": fields(**BASE),
    "redo": fields(**BASE),
    "settings": fields(base_revision=c.int_range(0), settings=SETTING),
    "cursor": CURSOR,
    "match": fields(page=PAGE, block=c.ID),
}


def validate(action, body):
    check = BODIES[action]
    if action == "settings" and isinstance(body, dict) and "request" in body:
        check = fields(**BASE, settings=SETTING)
    problems = []
    if not check(body, action, problems):
        raise ProjectError("Invalid editor request", problems)
    for op in body.get("ops", []):
        if op["op"] == "event.insert":
            value = op["value"]
            if bool(value["notes"]) != (value["kind"] == "note"):
                raise ProjectError("An inserted note needs tones. A rest has none.")
            if value.get("whole_bar") and value["kind"] != "rest":
                raise ProjectError("Only a rest can fill the whole bar this way")


def stored_op(op):
    result = ordered(OPS[op["op"]], op)
    if op["op"] in ("mark.add", "mark.move"):
        result["value"]["box"] = [round(x, 2) for x in op["value"]["box"]]
    elif op["op"] == "barline.move":
        for crossing in result["value"]["crossings"]:
            crossing["x"] = round(crossing["x"], 2)
    return result


def history_version(log):
    """The oldest reader that can replay the active history and its redo stack."""
    for stack in ("transactions", "undone"):
        for tx in log[stack]:
            for op in tx["ops"]:
                if op["op"] in ("structure.break", "event.fermata", "event.tremolo") or (
                    op["op"] == "event.duration" and "partner" in op["value"]
                ):
                    return 2
    return 1


def validate_log(log):
    stored = {
        **OPS,
        "review.set": operation(
            "review.set",
            target=CELL,
            value=fields(layer=c.const("notes"), checked=c.BOOL),
            digest=c.nullable(c.SHA256),
        ),
    }
    transactions = c.list_of(
        fields(
            id=pattern(r"t[1-9][0-9]*"),
            time=c.NONEMPTY,
            request=c.NONEMPTY,
            label=c.NONEMPTY,
            ops=c.list_of(c.tagged("op", stored)),
        )
    )
    schema = fields(
        format=c.const("scorista-corrections"),
        version=c.int_range(1, 2),
        revision=c.int_range(0),
        settings=SETTING,
        transactions=transactions,
        undone=transactions,
        receipts=c.list_of(fields(request=c.NONEMPTY, digest=c.SHA256, result=c.OBJECT), max_n=200),
        cursor=c.nullable(
            fields(optional=("staff",), part_anchor=STAFF, cell=CELL, **CURSOR_FIELDS)
        ),
    )
    errors = []
    if not schema(log, "corrections.json", errors):
        raise ProjectError("Invalid correction history", errors)
    if log["version"] < history_version(log):
        raise ProjectError("These edits require correction history version 2")


def digest(value):
    data = json.dumps(
        value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False
    )
    return hashlib.sha256(data.encode()).hexdigest()


def pages_of(op):
    if op["op"] == "structure.assign":
        return {p for st in op["value"]["staves"] for p in (st["page"], st["part_of"]["page"])}
    return {op["page"] if "page" in op else op["target"]["page"]}
