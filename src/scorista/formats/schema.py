"""Field tables for the page stages and both versions of the score (docs/formats.md).

Each table lists the keys of one JSON object, in their order, and the checker of each value.
A file that passes its table is well formed; the checks across fields, objects and files
are in `scorista.formats.validate`. `FAMILIES` says which geometry and which staff position
the marks of each class family carry.
"""

from __future__ import annotations

from ._check import (
    BOOL,
    BOX,
    CLASS,
    COORD,
    COORD_NONNEG,
    COORD_POS,
    FRACTION,
    ID,
    INT,
    NONEMPTY,
    NORMALISED,
    NUM,
    OBJECT,
    POINT,
    POS,
    SHA256,
    STR,
    UNIT,
    const,
    enum,
    int_range,
    list_of,
    map_of,
    nullable,
    obj,
    tagged,
)

VERSION = 1
SCORE_WITH_SIGNS = 2
PAGE, LAYOUT, CELLS, SYMBOLS, TEXT, TRUTH, EVENTS, SCORE = (
    "scorista-page",
    "scorista-layout",
    "scorista-cells",
    "scorista-symbols",
    "scorista-text",
    "scorista-truth",
    "scorista-events",
    "scorista-score",
)
# file name of each kind inside a page folder (score.json sits in the score folder)
FILE_NAMES = {
    PAGE: "page.json",
    LAYOUT: "layout.json",
    CELLS: "cells.json",
    SYMBOLS: "symbols.json",
    TEXT: "text.json",
    TRUTH: "truth.json",
    EVENTS: "events.json",
    SCORE: "score.json",
}
IMAGE_NAME = "page.png"

KINDS = ("ground-truth", "prediction")
AGENT_KINDS = ("generator", "model", "rule", "person")
# producers allowed for a ground-truth file; a cutter applied to a ground-truth layout is a rule
GROUND_TRUTH_PRODUCERS = {CELLS: ("generator", "person", "rule")}
SPLITS = ("render_train", "render_validation", "real_validation", "real_test_sealed")
BARLINE_KINDS = (
    "start",
    "single",
    "double",
    "final",
    "repeat_start",
    "repeat_end",
    "repeat_both",
    "dashed",
    "dotted",
    "invisible",
)
GROUP_KINDS = ("brace", "bracket", "square", "line")
TEXT_ROLES = (
    "title",
    "composer",
    "tempo",
    "instrument_name",
    "dynamic",
    "direction",
    "lyric",
    "bar_number",
    "other",
)
CUT_KINDS = ("cell", "cell_margin", "window", "strip")
SIDES = ("left", "right")
STEPS = ("C", "D", "E", "F", "G", "A", "B")

# Class families (the part of a class name before the first dot) whose marks are strokes or
# curves, with the number of straight segments they have, and the families whose marks carry
# a staff position. Every other family is a glyph: geometry null, position null.
STROKE_FAMILIES = {"stem": (1, 1), "beam": (1, 1), "ledger": (1, 1), "hairpin": (1, 2)}
CURVE_FAMILIES = ("curve",)
POSITION_FAMILIES = ("notehead", "accidental", "clef")
# families whose position may be null: an accidental printed over or under an ornament names
# no line or space of the staff
OPTIONAL_POSITION_FAMILIES = ("accidental",)
MEASURED_FAMILIES = ("notehead",)  # ground-truth position measured at the box centre


def family(cls: str) -> str:
    return cls.split(".", 1)[0]


BY = enum(*AGENT_KINDS)
CONFIDENCE = nullable(UNIT)
NAME_VERSION = obj({"name": NONEMPTY, "version": NONEMPTY})
PRODUCER = obj({"kind": BY, "name": NONEMPTY, "version": NONEMPTY})
EDITOR = obj({"kind": BY, "name": NONEMPTY})


def versions(fmt: str) -> tuple[int, ...]:
    return (VERSION, SCORE_WITH_SIGNS) if fmt == SCORE else (VERSION,)


def stage_header(fmt: str, id_key: str = "page") -> dict:
    return {
        "format": const(fmt),
        "version": const(VERSION),
        id_key: NONEMPTY,
        "kind": enum(*KINDS),
        "producer": PRODUCER,
        "edited_by": list_of(EDITOR),
    }


# ---- page.json ----------------------------------------------------------------------------
RENDER = obj(
    {
        "generator": NAME_VERSION,
        "renderer": NAME_VERSION,
        "rasteriser": NAME_VERSION,
        "music_font": NONEMPTY,
        "text_font": NONEMPTY,
        "options": OBJECT,
        "zoom": POS,
        "grey_levels": int_range(2, 256),
        "seed": INT,
        "damage": nullable(OBJECT),
    }
)
PAGE_FILE = obj(
    {
        "format": const(PAGE),
        "version": const(VERSION),
        "id": NONEMPTY,
        "width": int_range(1),
        "height": int_range(1),
        "source": enum("render", "scan"),
        "score": nullable(obj({"id": NONEMPTY, "file": NONEMPTY, "sha256": SHA256})),
        "page_number": nullable(int_range(1)),
        "split": nullable(enum(*SPLITS)),
        "render": nullable(RENDER),
    }
)

# ---- layout.json --------------------------------------------------------------------------
STAFF = obj(
    {
        "id": ID,
        "part": nullable(ID),
        "lines": list_of(list_of(POINT, min_n=2), n=5),
        "staff_space": COORD_POS,
        "by": BY,
        "score": CONFIDENCE,
    }
)
BARLINE = obj(
    {
        "id": ID,
        "kind": enum(*BARLINE_KINDS),
        "crossings": list_of(obj({"staff": ID, "x": COORD}), min_n=1),
        "ink": list_of(list_of(COORD, n=2)),
        "width": COORD_NONNEG,
        "by": BY,
        "score": CONFIDENCE,
    }
)
GROUP = obj(
    {
        "id": ID,
        "kind": enum(*GROUP_KINDS),
        "staves": list_of(ID, min_n=1),
        "box": BOX,
        "by": BY,
        "score": CONFIDENCE,
    }
)
SYSTEM = obj(
    {
        "id": ID,
        "staves": list_of(STAFF, min_n=1),
        "barlines": list_of(BARLINE),
        "groups": list_of(GROUP),
        "by": BY,
        "score": CONFIDENCE,
        "flags": list_of(NONEMPTY, min_n=1),
        "left_line": obj({"staves": BOOL, "above": BOOL, "below": BOOL}),
    },
    optional=("flags", "left_line"),
)
CELL = obj(
    {
        "id": ID,
        "staff": ID,
        "left": nullable(ID),
        "right": nullable(ID),
        "bar": obj(
            {"number": nullable(STR), "index": nullable(int_range(0)), "count": int_range(1)}
        ),
    }
)
TEXT_BLOCK = obj(
    {
        "id": ID,
        "box": BOX,
        "role": enum(*TEXT_ROLES),
        "owner": nullable(ID),
        "by": BY,
        "score": CONFIDENCE,
    }
)
LAYOUT_FILE = obj(
    {
        **stage_header(LAYOUT),
        "systems": list_of(SYSTEM),
        "cells": list_of(CELL),
        "text_blocks": list_of(TEXT_BLOCK),
        "flags": list_of(NONEMPTY, min_n=1),
    },
    optional=("flags",),
)

# ---- cells.json (cuts) --------------------------------------------------------------------
CUT = obj(
    {
        "id": ID,
        "kind": enum(*CUT_KINDS),
        "staff": ID,
        "cells": list_of(ID, min_n=1),
        "width": int_range(1),
        "height": int_range(1),
        "to_page": list_of(list_of(NUM, n=3), n=2),
        "image": nullable(NONEMPTY),
    }
)
CELLS_FILE = obj({**stage_header(CELLS), "cuts": list_of(CUT)})

# ---- symbols.json -------------------------------------------------------------------------
GEOMETRY = tagged(
    "kind",
    {
        "segments": obj(
            {
                "kind": const("segments"),
                "segments": list_of(list_of(POINT, n=2), min_n=1),
                "offset": POINT,
            }
        ),
        "curve": obj({"kind": const("curve"), "points": list_of(POINT, n=4), "width": COORD_POS}),
    },
)
MARK = obj(
    {
        "id": ID,
        "cls": CLASS,
        "box": BOX,
        "geometry": nullable(GEOMETRY),
        "open": list_of(enum(*SIDES)),
        "staff": nullable(ID),
        "cell": nullable(ID),
        "position": nullable(INT),
        "by": BY,
        "score": CONFIDENCE,
    }
)
SYMBOLS_FILE = obj({**stage_header(SYMBOLS), "vocabulary": NONEMPTY, "marks": list_of(MARK)})

# ---- text.json ----------------------------------------------------------------------------
TEXT_FILE = obj(
    {
        **stage_header(TEXT),
        "blocks": list_of(
            obj(
                {
                    "block": ID,
                    "string": NORMALISED,
                    "role": enum(*TEXT_ROLES),
                    "by": BY,
                    "score": CONFIDENCE,
                }
            )
        ),
    }
)

# ---- truth.json (evaluator only) ----------------------------------------------------------
TRUTH_MARK = obj(
    {
        "source": nullable(NONEMPTY),
        "events": list_of(ID),
        "fragment": nullable(int_range(0)),
        "level": nullable(int_range(1)),
        "position_from_pitch": nullable(INT),
    }
)
ATTRIBUTES = obj(
    {
        "classes": map_of(CLASS, int_range(1)),
        "noteheads": int_range(0),
        "position_min": nullable(INT),
        "position_max": nullable(INT),
        "ledger_lines_max": int_range(0),
        "chord": BOOL,
        "second_voice": BOOL,
        "clefs": list_of(NONEMPTY),
        "key": nullable(int_range(-7, 7)),
        "font": nullable(NONEMPTY),
    }
)
TRUTH_FILE = obj(
    {
        **stage_header(TRUTH),
        "marks": map_of(ID, TRUTH_MARK),
        "sources": map_of(ID, NONEMPTY),
        "hidden": list_of(obj({"source": NONEMPTY, "element": NONEMPTY, "cell": nullable(ID)})),
        "cells": map_of(ID, ATTRIBUTES),
    }
)

# ---- events.json and score.json -----------------------------------------------------------
CLEF_VALUE = obj(
    {
        "sign": enum("G", "F", "C", "percussion"),
        "line": int_range(1, 5),
        "octave": int_range(-2, 2),
    }
)
KEY_VALUE = obj({"fifths": int_range(-7, 7)})
TIME_VALUE = obj({"beats": int_range(1), "beat_type": int_range(1)})
NOTE_TYPES = ("breve", "whole", "half", "quarter", "eighth", "16th", "32nd", "64th", "128th")
BEAM_VALUES = ("begin", "continue", "end", "forward hook", "backward hook")
ACCIDENTAL_NAMES = ("sharp", "flat", "natural", "double-sharp", "flat-flat")
NOTE_FIELDS = {
    "id": ID,
    "step": enum(*STEPS),
    "alter": int_range(-3, 3),
    "octave": int_range(-1, 10),
    "tie": BOOL,
}
NOTE = obj(NOTE_FIELDS)
EVENT_FIELDS = {
    "id": ID,
    "kind": enum("note", "rest"),
    "onset": FRACTION,
    "duration": FRACTION,
    "voice": int_range(1),
    "grace": BOOL,
    "visible": BOOL,
    "notes": list_of(NOTE),
    "articulations": list_of(NONEMPTY),
}
EVENT = obj(EVENT_FIELDS)
# events.json: the events of score.json, read from the marks of one cell. Before the score
# stage a note has its staff position and printed accidental but no pitch (step, alter and
# octave null); the fields after `articulations` and `tie` were added in milestone M2 and are
# absent from ground truth written before it (docs/formats.md, section 10).
READ_NOTE = obj(
    {
        "id": ID,
        "step": nullable(enum(*STEPS)),
        "alter": nullable(int_range(-3, 3)),
        "octave": nullable(int_range(-1, 10)),
        "tie": BOOL,
        "position": nullable(INT),
        "accidental": nullable(enum(*ACCIDENTAL_NAMES)),
        "head": nullable(ID),
    },
    optional=("position", "accidental", "head"),
)
READ_FIELDS = (
    "type",
    "dots",
    "tuplet",
    "whole_bars",
    "stem",
    "beams",
    "tremolo",
    "notations",
    "marks",
)
READ_EVENT = obj(
    {
        "id": ID,
        "kind": enum("note", "rest"),
        "onset": FRACTION,
        "duration": FRACTION,
        "voice": int_range(1),
        "grace": BOOL,
        "visible": BOOL,
        "notes": list_of(READ_NOTE),
        "articulations": list_of(NONEMPTY),
        "type": nullable(enum(*NOTE_TYPES)),
        "dots": int_range(0),
        "tuplet": nullable(obj({"actual": int_range(1), "normal": int_range(1)})),
        "whole_bars": nullable(int_range(1)),
        "stem": nullable(enum("up", "down")),
        "beams": list_of(obj({"level": int_range(1), "value": enum(*BEAM_VALUES)})),
        "tremolo": nullable(
            obj({"type": enum("single", "start", "stop"), "strokes": int_range(1)})
        ),
        "notations": list_of(NONEMPTY),
        "marks": list_of(ID),
    },
    optional=READ_FIELDS,
)
SIGN = tagged(
    "kind",
    {
        "clef": obj(
            {"kind": const("clef"), "onset": FRACTION, "value": CLEF_VALUE, "marks": list_of(ID)}
        ),
        "key": obj(
            {"kind": const("key"), "onset": FRACTION, "value": KEY_VALUE, "marks": list_of(ID)}
        ),
        "time": obj(
            {"kind": const("time"), "onset": FRACTION, "value": TIME_VALUE, "marks": list_of(ID)}
        ),
    },
)
SPAN = obj(
    {
        "mark": ID,
        "kind": enum("tie", "slur"),
        "start": nullable(ID),
        "end": nullable(ID),
        "open": list_of(enum(*SIDES), max_n=2),
    }
)
EVENTS_FILE = obj(
    {
        **stage_header(EVENTS),
        "cells": list_of(
            obj(
                {
                    "cell": ID,
                    "length": nullable(FRACTION),
                    "events": list_of(READ_EVENT),
                    "signs": list_of(SIGN),
                    "spans": list_of(SPAN),
                },
                optional=("length", "signs", "spans"),
            )
        ),
    }
)
# the staff of a part on two staves that a change, direction, event or line belongs to
STAFF = {"staff": int_range(1, 2)}
CHANGE = tagged(
    "kind",
    {
        "clef": obj(
            {"onset": FRACTION, "kind": const("clef"), "value": CLEF_VALUE}, optional=STAFF
        ),
        "key": obj({"onset": FRACTION, "kind": const("key"), "value": KEY_VALUE}, optional=STAFF),
        "time": obj(
            {
                "onset": FRACTION,
                "kind": const("time"),
                "value": obj(
                    {"beats": int_range(1), "beat_type": int_range(1)},
                    optional={"symbol": enum("common", "cut")},
                ),
            },
            optional=STAFF,
        ),
    },
)
# Fields added to score.json in milestone M2 (docs/formats.md, section 11). They are optional
# keys, all of an object's or none: the stitcher writes them, ground truth written before M2
# has none.
ACCIDENTALS = ACCIDENTAL_NAMES  # MusicXML names
SPAN_KINDS = ("slur", "cresc", "dim", "8va", "8vb")
RIGHT_BARLINES = ("single", "double", "final", "repeat_end", "dashed", "dotted", "invisible")
DIRECTION_KINDS = ("dynamic", "tempo", "words")
SCORE_NOTE = obj(
    NOTE_FIELDS, optional={"tie_to": nullable(ID), "accidental": nullable(enum(*ACCIDENTALS))}
)
# Signs of a score event beyond its articulations: a tremolo (the stroke count of a single
# note's tremolo, or one note of a fingered tremolo between two notes, whose duration is then
# half its written value; MusicXML writes 1 to 8 strokes), and the notations of
# SCORE_NOTATIONS. Each key is present only when the event carries the sign.
TREMOLO_TYPES = ("single", "start", "stop")
TREMOLO_STROKES = (1, 8)
SCORE_NOTATIONS = ("fermata",)
# `beams` (M2), `staff` (parts on two staves), `tremolo` and `notations` may each be absent:
# score.json written before `staff` existed has `beams` alone, and an event without the sign
# has no `tremolo` or `notations` key
SCORE_EVENT = obj(
    {
        **EVENT_FIELDS,
        "notes": list_of(SCORE_NOTE),
        "beams": list_of(obj({"level": int_range(1, 8), "value": enum(*BEAM_VALUES)})),
        **STAFF,
        "tremolo": obj({"type": enum(*TREMOLO_TYPES), "strokes": int_range(*TREMOLO_STROKES)}),
        "notations": list_of(enum(*SCORE_NOTATIONS), min_n=1, max_n=len(SCORE_NOTATIONS)),
    },
    optional=("beams", "staff", "tremolo", "notations"),
)
DIRECTION = obj(
    {
        "onset": FRACTION,
        "kind": enum(*DIRECTION_KINDS),
        "text": NONEMPTY,
        "placement": enum("above", "below"),
        "block": nullable(ID),
    },
    optional=STAFF,
)
SPAN_END = obj({"bar": int_range(0), "onset": FRACTION, "note": nullable(ID)})
_SCORE_FIELDS = obj(
    {
        **stage_header(SCORE, id_key="score"),
        "version": int_range(VERSION, SCORE_WITH_SIGNS),
        "parts": list_of(
            obj({"id": ID, "name": nullable(STR)}, optional={"staves": int_range(1, 2)}),
            min_n=1,
        ),
        "bars": list_of(
            obj(
                {"index": int_range(0), "number": nullable(STR)},
                optional={
                    "repeat_start": BOOL,
                    "right": nullable(enum(*RIGHT_BARLINES)),
                    "break": nullable(enum("system", "page")),
                },
            )
        ),
        "measures": list_of(
            obj(
                {
                    "part": ID,
                    "bar": int_range(0),
                    "changes": list_of(CHANGE),
                    "events": list_of(SCORE_EVENT),
                },
                optional={"multirest": nullable(int_range(2)), "directions": list_of(DIRECTION)},
            )
        ),
    },
    optional={
        "spans": list_of(
            obj(
                {
                    "id": ID,
                    "kind": enum(*SPAN_KINDS),
                    "part": ID,
                    "start": SPAN_END,
                    "end": nullable(SPAN_END),
                },
                optional=STAFF,
            )
        ),
        "endings": list_of(
            obj(
                {
                    "numbers": list_of(int_range(1)),
                    "text": STR,
                    "first": int_range(0),
                    "last": int_range(0),
                }
            )
        ),
        "flags": list_of(
            obj(
                {
                    "kind": NONEMPTY,
                    "part": nullable(ID),
                    "bar": nullable(int_range(0)),
                    "detail": STR,
                }
            )
        ),
    },
)


def score_version(measures: list[dict]) -> int:
    """Use the beta format unless a measure needs a field the beta cannot read."""
    for m in measures:
        if any("tremolo" in e or "notations" in e for e in m["events"]):
            return SCORE_WITH_SIGNS
    return VERSION


def _score_file(value, where, problems):
    if not _SCORE_FIELDS(value, where, problems):
        return False
    if value["version"] < score_version(value["measures"]):
        problems.append(f"{where}: tremolo and fermata fields require score version 2")
        return False
    return True


SCORE_FILE = _score_file
SCHEMAS = {
    PAGE: PAGE_FILE,
    LAYOUT: LAYOUT_FILE,
    CELLS: CELLS_FILE,
    SYMBOLS: SYMBOLS_FILE,
    TEXT: TEXT_FILE,
    TRUTH: TRUTH_FILE,
    EVENTS: EVENTS_FILE,
    SCORE: SCORE_FILE,
}
