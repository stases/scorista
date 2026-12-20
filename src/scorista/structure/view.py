"""Show the stitcher's row assignments and ask about unresolved orchestral rows."""

from collections import Counter

from .questions import _labels, _questions


def _box(points):
    xs, ys = zip(*points, strict=True)
    return [min(xs), min(ys), max(xs), max(ys)]


def structure_view(score, pages, settings, revision, *, pixels_of=None) -> dict:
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
        systems.append(
            dict(
                page=pages[k][0],
                system=system["system"],
                box=box,
                staves=staves,
                joined=system.get("joined"),
            )
        )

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
    # The person's system breaks, applied or not (a later correction can contradict one).
    breaks = [
        {**b, "page": pages[b["page"]][0]}
        for b in getattr(score, "breaks", ())
        if 0 <= b["page"] < len(pages)
    ]
    return dict(
        revision=revision,
        settings=settings,
        parts=parts,
        systems=systems,
        questions=_questions(score, pages, settings, labels, pixels_of),
        breaks=breaks,
    )


def joined_places(score) -> list[str]:
    """Each layout join or split once, even when both halves describe the split, in the
    window's words (the stitcher's own text names the page reader)."""
    places = Counter()
    for s in score.systems:
        if joined := s.get("joined"):
            places[s["page"], joined["kind"], tuple(joined["layout_systems"])] += 1
    return [
        f"Page {page + 1}: the app reads {n} systems."
        if kind == "split"
        else f"Page {page + 1}: the app reads separate system boxes as one system."
        for (page, kind, _), n in places.items()
    ]
