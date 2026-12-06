"""Which part each staff row of each system plays, for any ensemble (docs/stitch-parts.md).

The score's rows come from its fullest system: the one with the most staves. A brace over
exactly two staves of it makes one part of two staves (piano, harp) when the names or the
clefs say it is one instrument (`braced_pairs`); every other staff is a part of its own. A
system with as many staves is read in order from the top. A system with fewer staves is either
one that hides resting parts or a misread layout; its staves are matched to rows by `align`,
on printed names and clefs, and the match is uncertain (and flagged by the builder) when the
evidence allows more than one match, contradicts it, or the system looks like a misread
layout.

Before that, `join_split` puts back together a system the layout split into pieces (a system
box that stops short leaves the staves below it as systems of one staff each). Two systems
that are vertical neighbours on one page, not both as full as the fullest system, are one when
all of this holds, and every join is flagged:

- the staves of both start and end at the same x (`EDGE_SPACES`);
- their barlines stand at the same x (`COLUMN_SPACES`);
- the gap between them is no larger than the gaps between neighbouring staves inside the
  document's systems of several staves (`GAP_FACTOR` times the largest);
- notes that start at the same time in the same bar stand at the same x (`ONSET_SPACES`), for
  at least half of such onsets: a system aligns its staves' notes (a second in a chord or a
  misread mark moves a few), two systems of other music do not;
- and there is enough of it: two barlines inside the system, or a brace or bracket of the
  upper one that reaches into the lower, or one barline and two onsets that align.

On the rendered quartets (5,675 pages, 14,224 pairs of consecutive systems) the first two
alone pass 409 pairs of different systems; docs/stitch-parts.md has the rest.
"""

from __future__ import annotations

from itertools import pairwise

from ..formats import geometry as geo

EDGE_SPACES = 1.0  # staves of one system start and end within this many staff spaces
COLUMN_SPACES = 0.5  # barlines of one system stand within this many staff spaces
ONSET_SPACES = 1.0  # notes of one onset in one system stand within this many staff spaces
GAP_FACTOR = 1.0  # a gap inside a system is at most this times the largest one seen
RUN = 3  # neighbouring one-staff systems joined in a document without systems of several


def _space(system: dict) -> float:
    return sum(st["staff_space"] for st in system["staves"]) / len(system["staves"])


def _edges(system: dict) -> tuple[float, float]:
    ranges = [geo.staff_x_range(st) for st in system["staves"]]
    return min(r[0] for r in ranges), max(r[1] for r in ranges)


def _columns(system: dict) -> list[float]:
    """x of the system's barlines left to right, each position once (a barline drawn per group
    may be several objects at one x), without its start line and without a barline at the
    right end of the staves (every justified system has one there)."""
    right, tol = _edges(system)[1], EDGE_SPACES * _space(system)
    xs = []
    for b in system["barlines"]:
        if not b["crossings"]:
            continue
        x = sum(c["x"] for c in b["crossings"]) / len(b["crossings"])
        if b["kind"] != "start" and x < right - tol:
            xs.append(x)
    out: list = []
    for x in sorted(xs):
        if not out or x - out[-1] > COLUMN_SPACES * _space(system):
            out.append(x)
    return out


def _middle(staff: dict) -> float:
    x0, x1 = geo.staff_x_range(staff)
    return geo.line_y(staff["lines"][2], (x0 + x1) / 2)


def gap(upper: dict, lower: dict) -> float:
    """The gap between two staves, upper above lower, in staff spaces of the upper, measured
    from the bottom line of one to the top line of the other in the middle of their x range."""
    x0 = max(geo.staff_x_range(upper)[0], geo.staff_x_range(lower)[0])
    x1 = min(geo.staff_x_range(upper)[1], geo.staff_x_range(lower)[1])
    x = (x0 + x1) / 2
    return (geo.line_y(lower["lines"][0], x) - geo.line_y(upper["lines"][4], x)) / upper[
        "staff_space"
    ]


def largest_gap(systems: list) -> float | None:
    """The largest gap between neighbouring staves inside the systems of several staves, or
    None when every system has one staff."""
    gaps = [gap(a, b) for s in systems for a, b in pairwise(s["staves"])]
    return max(gaps, default=None)


def same_frame(upper: dict, lower: dict, resting: bool = False) -> bool:
    """Two systems whose staves start and end at the same x and whose barlines stand at the
    same x: the first two tests of `one_system`. A lower system that only rests (`resting`)
    may show fewer barlines, each at one of the upper's (a multi-bar rest spans several)."""
    space = max(_space(upper), _space(lower))
    if any(
        abs(a - b) > EDGE_SPACES * space for a, b in zip(_edges(upper), _edges(lower), strict=True)
    ):
        return False
    a, b = _columns(upper), _columns(lower)
    near = COLUMN_SPACES * space
    if resting and len(b) < len(a):
        return all(any(abs(x - y) <= near for x in a) for y in b)
    return len(a) == len(b) and all(abs(x - y) <= near for x, y in zip(a, b, strict=True))


def one_system(
    upper: dict, lower: dict, joined: dict, gap_limit, onset_x, resting: bool = False
) -> bool:
    """Two neighbouring systems are one (see the module's text). `joined` is what the upper
    one belongs to so far; `onset_x(staff)` gives, per bar of the staff, {onset: x} of its
    notes and rests (empty when the page has no marks); `resting` as for `same_frame`."""
    if not same_frame(upper, lower, resting):
        return False
    space = max(_space(upper), _space(lower))
    a = _columns(upper)
    if gap_limit is None or gap(upper["staves"][-1], lower["staves"][0]) > GAP_FACTOR * gap_limit:
        return False
    above, below = onset_x(upper["staves"][-1]), onset_x(lower["staves"][0])
    dx = [
        abs(bar_a[onset] - bar_b[onset])
        for bar_a, bar_b in zip(above, below, strict=False)
        for onset in bar_a.keys() & bar_b.keys()
        if onset > 0
    ]
    aligned = sum(d <= ONSET_SPACES * space for d in dx)
    if 2 * aligned < len(dx):
        return False
    middle = _middle(lower["staves"][0])
    bridged = any(g["box"][3] >= middle for g in joined["groups"])
    return len(a) >= 2 or bridged or (len(a) == 1 and aligned >= 2)


def _joined(pieces: list) -> dict:
    """One system of neighbouring pieces, top to bottom: the first one's id."""
    return {
        **pieces[0],
        "staves": [st for x in pieces for st in x["staves"]],
        "barlines": [b for x in pieces for b in x["barlines"]],
        "groups": [g for x in pieces for g in x["groups"]],
    }


def join_split(systems: list, gap_limit, onset_x, allowed, resting) -> list:
    """The systems of one page with split ones joined: a list of (system, ids of the systems
    it was made of). `gap_limit` and `onset_x` as for `one_system`; `allowed(joined, upper,
    lower)` is the caller's other evidence (sizes, names, clefs, printed bar numbers, the page
    reader's own doubts), `resting(system)` whether a system only rests.

    Where every system of the document has one staff (`gap_limit` None: no gap inside a
    system to compare with), the document is a solo part or a layout that found no system at
    all. Then only runs of at least `RUN` neighbouring systems that pass `one_system` without
    the gap are joined: in a solo part two neighbours share their barlines by chance (2.9% of
    neighbouring quartet systems do), three in a row less often (0.66%)."""
    if gap_limit is None:
        links = [
            allowed(a, a, b) and one_system(a, b, a, float("inf"), onset_x, resting(b))
            for a, b in pairwise(systems)
        ]
        out, k = [], 0
        while k < len(systems):
            end = k
            while end < len(links) and links[end]:
                end += 1
            run = systems[k : end + 1]
            if len(run) >= RUN:
                out.append((_joined(run), [x["id"] for x in run]))
            else:
                out += [(x, [x["id"]]) for x in run]
            k = end + 1
        return out
    out: list = []
    for k, s in enumerate(systems):
        if out:
            prev, ids = out[-1]
            above = systems[k - 1]  # the neighbour: the last piece of what is joined so far
            if allowed(prev, above, s) and one_system(
                above, s, prev, gap_limit, onset_x, resting(s)
            ):
                out[-1] = (_joined([prev, s]), ids + [s["id"]])
                continue
        out.append((s, [s["id"]]))
    return out


def braced_pairs(system: dict, clefs: list, name_boxes: set) -> list[int]:
    """Indices i of the system's staves where a brace joins staff i and i + 1 into one part on
    two staves (piano, harp, celesta), not two instruments (a brace also joins violins I and
    II, or two horns). A brace over exactly those two staves; when the system's staves carry
    instrument-name boxes (`name_boxes`: the staff ids that own one), one of the two has one
    (an instrument on two staves has one name); without names, the lower staff starts in a bass
    clef and the upper does not (`clefs`: start clef of each staff, or None)."""
    index = {st["id"]: k for k, st in enumerate(system["staves"])}
    named = any(st["id"] in name_boxes for st in system["staves"])
    out = []
    for g in system["groups"]:
        if g["kind"] != "brace" or len(g["staves"]) != 2:
            continue
        i, j = (index.get(s) for s in g["staves"])
        if i is None or j != i + 1:
            continue
        if named:
            one = sum(s in name_boxes for s in g["staves"]) == 1
        else:
            signs = [(c or {}).get("sign") for c in (clefs[i], clefs[j])]
            one = signs[1] == "F" and signs[0] in ("G", "C")
        if one:
            out.append(i)
    return sorted(out)


def align(n_rows: int, n_template: int, score, pairs: set, template_pairs: set) -> tuple:
    """The best order-keeping match of a system's rows 0..n_rows-1 to the score's rows
    0..n_template-1, every system row to one score row: (total score, number of matches with
    that score, the match as a list of score rows). `score(i, j)` is the evidence that system
    row i is score row j. Rows i, i + 1 of a brace pair (i in `pairs`) go together to a
    score part of two staves (j in `template_pairs`). Of equal matches the one higher on the
    page is taken."""
    memo: dict = {}

    def best(i: int, j: int) -> tuple:
        if i == n_rows:
            return 0, 1, []
        if n_template - j < n_rows - i:
            return None
        if (i, j) in memo:
            return memo[(i, j)]
        options = []
        if i in pairs:
            nxt = best(i + 2, j + 2) if j in template_pairs else None
            if nxt is not None:
                options.append(
                    (score(i, j) + score(i + 1, j + 1) + nxt[0], nxt[1], [j, j + 1] + nxt[2])
                )
        else:
            nxt = best(i + 1, j + 1)
            if nxt is not None:
                options.append((score(i, j) + nxt[0], nxt[1], [j] + nxt[2]))
        skip = best(i, j + 1)
        if skip is not None:
            options.append(skip)
        if not options:
            memo[(i, j)] = None
            return None
        top = max(o[0] for o in options)
        count = sum(o[1] for o in options if o[0] == top)
        first = next(o for o in options if o[0] == top)
        memo[(i, j)] = (top, count, first[2])
        return memo[(i, j)]

    found = best(0, 0)
    return found if found is not None else (0, 0, [])
