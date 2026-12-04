"""The field tables of every stage file, format version 1 (docs/formats.md).

Each table lists the keys of one JSON object and the checker of each value. A file that
passes its table is well formed; the checks across fields, objects and files are in
`scorista.formats.validate`.
"""

from __future__ import annotations

from ._check import (
    BOOL,
    BOX,
    CLASS,
    FRACTION,
    ID,
    INT,
    NONEMPTY,
    NONNEG,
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

BY = enum(*AGENT_KINDS)
CONFIDENCE = nullable(UNIT)
NAME_VERSION = obj({"name": NONEMPTY, "version": NONEMPTY})
PRODUCER = obj({"kind": BY, "name": NONEMPTY, "version": NONEMPTY})
EDITOR = obj({"kind": BY, "name": NONEMPTY})


def stage_header(fmt: str, page_level: bool = True) -> dict:
    head = {"format": const(fmt), "version": const(VERSION)}
    if page_level:
        head["page"] = NONEMPTY
    head.update({"kind": enum(*KINDS), "producer": PRODUCER, "edited_by": list_of(EDITOR)})
    return head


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
        "split": nullable(NONEMPTY),
        "render": nullable(RENDER),
    }
)

# ---- layout.json --------------------------------------------------------------------------
STAFF = obj(
    {
        "id": ID,
        "part": nullable(ID),
        "lines": list_of(list_of(POINT, min_n=2), n=5),
        "staff_space": POS,
        "by": BY,
        "score": CONFIDENCE,
    }
)
BARLINE = obj(
    {
        "id": ID,
        "kind": enum(*BARLINE_KINDS),
        "crossings": list_of(obj({"staff": ID, "x": NUM}), min_n=1),
        "ink": list_of(list_of(NUM, n=2)),
        "width": NONNEG,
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
    }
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
    }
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
                "width": POS,
            }
        ),
        "curve": obj({"kind": const("curve"), "points": list_of(POINT, n=4), "width": POS}),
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
                    "string": STR,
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
NOTE = obj(
    {
        "id": ID,
        "step": enum(*STEPS),
        "alter": int_range(-3, 3),
        "octave": int_range(-1, 10),
        "tie": BOOL,
    }
)
EVENT = obj(
    {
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
)
EVENTS_FILE = obj(
    {**stage_header(EVENTS), "cells": list_of(obj({"cell": ID, "events": list_of(EVENT)}))}
)
CHANGE = tagged(
    "kind",
    {
        "clef": obj(
            {
                "onset": FRACTION,
                "kind": const("clef"),
                "value": obj(
                    {
                        "sign": enum("G", "F", "C", "percussion"),
                        "line": int_range(1, 5),
                        "octave": int_range(-2, 2),
                    }
                ),
            }
        ),
        "key": obj(
            {"onset": FRACTION, "kind": const("key"), "value": obj({"fifths": int_range(-7, 7)})}
        ),
        "time": obj(
            {
                "onset": FRACTION,
                "kind": const("time"),
                "value": obj({"beats": int_range(1), "beat_type": int_range(1)}),
            }
        ),
    },
)
SCORE_FILE = obj(
    {
        **stage_header(SCORE, page_level=False),
        "score": NONEMPTY,
        "parts": list_of(obj({"id": ID, "name": nullable(STR)}), min_n=1),
        "bars": list_of(obj({"index": int_range(0), "number": nullable(STR)})),
        "measures": list_of(
            obj(
                {
                    "part": ID,
                    "bar": int_range(0),
                    "changes": list_of(CHANGE),
                    "events": list_of(EVENT),
                }
            )
        ),
    }
)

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
