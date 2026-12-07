"""Show the stitcher's row assignments and ask about unresolved orchestral rows."""

from scorista.stitch.build import TRANSPOSING_ENSEMBLE
from scorista.stitch.instruments import instrument


def _labels(layout, text):
    strings = {t["block"]: t["string"] for t in (text or {}).get("blocks", [])}
    labels = {}
    for b in layout["text_blocks"]:
        if b["role"] == "instrument_name":
            label = dict(block=b["id"], box=b["box"], text=strings.get(b["id"]) or None)
            # If several blocks belong to a row, prefer a readable instrument name.
            owner = b["owner"]
            if owner not in labels or (
                instrument(label["text"]) and not instrument(labels[owner]["text"])
            ):
                labels[owner] = label
    return labels


def _system_questions(system, page, labels, total):
    rows = system["staves"]
    sid = system["system"]
    staves = [r["staff_id"] for r in rows]
    undecided = [r["staff_id"] for r in rows if r["decided"] == "clefs"]

    def question(kind, text, staves, options, suffix=""):
        return dict(
            id=f"{page}/{sid}/{kind}{suffix}",
            page=page,
            system=sid,
            kind=kind,
            text=text,
            staves=staves,
            options=options,
        )

    if all(r["decided"] == "user" for r in rows):
        return []
    options = system["options"]
    if len(options) == 2 and options[0] != options[1]:
        return [
            question(
                "two_fits",
                "Which of these two instrument orders fits this system?",
                staves,
                options,
            )
        ]

    unread = [
        question(
            "unread_label",
            "Which instrument does this staff label name?",
            [staff],
            [],
            f"/{labels[staff]['block']}",
        )
        for staff in undecided
        if staff in labels and not instrument(labels[staff]["text"])
    ]
    if unread:
        return unread
    count = len({r["part"] for r in rows})
    if len(undecided) == len(rows) and count < total:
        text = f"Which {count} of the {total} instruments appear here, in staff order?"
        return [question("fewer_staves", text, staves, [])]
    return []


def _questions(score, pages, settings, labels):
    if (
        settings.get("instrument_rows", "ask") == "auto"
        or max((len(s["staves"]) for s in score.systems), default=0) < TRANSPOSING_ENSEMBLE
    ):
        return []
    out = []
    for system in score.systems:
        k = system["page"]
        out.extend(_system_questions(system, pages[k][0], labels[k], len(score["parts"])))
    return out


def questions(score, pages, settings) -> list[dict]:
    """Open questions, in score order. Alternatives come only from the stitcher."""
    return _questions(
        score, pages, settings, [_labels(layout, text) for _, layout, _, text, _ in pages]
    )


def _box(points):
    xs, ys = zip(*points, strict=True)
    return [min(xs), min(ys), max(xs), max(ys)]


def structure_view(score, pages, settings, revision) -> dict:
    """Join stitched systems to the original page coordinates through their staff ids."""
    labels = [_labels(layout, text) for _, layout, _, text, _ in pages]
    geometry = [
        {
            st["id"]: _box(pt for line in st["lines"] for pt in line)
            for s in layout["systems"]
            for st in s["staves"]
        }
        for _, layout, *_ in pages
    ]
    systems = []
    for system in score.systems:
        k = system["page"]
        staves = [
            {**r, "box": geometry[k][r["staff_id"]], "label": labels[k].get(r["staff_id"])}
            for r in system["staves"]
        ]
        box = _box(corner for st in staves for corner in (st["box"][:2], st["box"][2:]))
        systems.append(dict(page=pages[k][0], system=system["system"], box=box, staves=staves))

    # The stitcher seeds the roster on the first fullest system. A braced part uses
    # its upper staff. An instrument first seen later can have no staff on that system.
    anchors = {}
    for s in sorted(systems, key=lambda s: -len(s["staves"])):
        for row in s["staves"]:
            anchors.setdefault(row["part"], dict(page=s["page"], staff=row["staff_id"]))
    parts = [
        dict(id=p["id"], name=p["name"], staves=p.get("staves", 1), anchor=anchors[p["id"]])
        for p in score["parts"]
    ]
    return dict(
        revision=revision,
        settings=settings,
        parts=parts,
        systems=systems,
        questions=_questions(score, pages, settings, labels),
    )
