"""Which part each staff row of each system plays, for any ensemble (docs/stitch-parts.md).

The fullest system seeds the rows. Later named entries extend the ordered roster. A brace over
exactly two staves of it makes one part of two staves (piano, harp) when the names or the
clefs say it is one instrument (`braced_pairs`); every other staff is a part of its own. A
system with as many staves is read in order from the top. A system with fewer staves is either
one that hides resting parts or a misread layout; its staves are matched to rows by `align`,
on names, groups, clefs and key signatures. The builder flags uncertainty when the evidence
admits close alternatives, contradicts the assignment, or suggests a misread layout.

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

from collections import Counter
from functools import lru_cache
from itertools import groupby, pairwise

from ..formats import geometry as geo

EDGE_SPACES = 1.0  # staves of one system start and end within this many staff spaces
COLUMN_SPACES = 0.5  # barlines of one system stand within this many staff spaces
ONSET_SPACES = 1.0  # notes of one onset in one system stand within this many staff spaces
GAP_FACTOR = 1.0  # a gap inside a system is at most this times the largest one seen
NAME_WEIGHT = 16
GROUP_WEIGHT = 4
CLOSE_MARGIN = 1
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


def bar_grid(page, staff_id: str) -> tuple[int, dict[int, float]]:
    """Each printed border indexed by how many bars precede it, including counted rests."""
    idx = page.idx
    cells = idx.staff_cells.get(staff_id, [])
    lo, hi = geo.staff_x_range(idx.staves[staff_id])
    borders = {}
    count = 0
    for cid in cells:
        x0, x1 = idx.cell_x_range(cid)
        if not borders:
            borders[0] = lo if x0 is None else x0
        count += page.rest_count(cid) or idx.cells[cid]["bar"]["count"]
        borders[count] = hi if x1 is None else x1
    return count, borders


def same_grid(upper, lower, space: float, resting=(False, False)) -> bool:
    """Matching bar counts and positions. Only a resting row can omit interior lines.
    A two-bar rest has to end at the second barline, not just at any barline.
    """
    (bars_a, a), (bars_b, b) = upper, lower
    if not a or not b or bars_a != bars_b:
        return False
    if a.keys() != b.keys() and not (
        resting[0] and a.keys() < b.keys() or resting[1] and b.keys() < a.keys()
    ):
        return False
    return all(abs(a[i] - b[i]) <= EDGE_SPACES * space for i in a.keys() & b.keys())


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


# form_systems stores the same break flag on both resulting systems. Older saved
# layouts have the original wording. General doubts about grouping prove no change.
_LAYOUT_BREAKS = {
    "A divider suggests these staves belong to separate systems.",
    "Check the system break. These staves have barlines that do not line up.",
    "Check the system break. The left line stops here and the gap widens.",
    "the layout model joined two systems; a system divider stands between them",
    "the layout model joined staves that no line joins and whose barlines do not align; split",
    "the left line stops between these staves and the gap is wider than inside the system; "
    "the layout model joined two systems; split",
}
_LAYOUT_JOINS = {
    "Check the system grouping. A line or bracket joins these staves.",
    "the layout model split a system that a line or bracket joins",
}


def _layout_changes(layouts, number):
    """Report the layout reader's recorded decisions using its surviving system IDs."""
    changes = {}
    breaks = []
    for i, system in enumerate(layouts, 1):
        flags = system.get("flags", ())
        if _LAYOUT_JOINS.intersection(flags):
            sid = system["id"]
            changes[sid] = dict(
                kind="joined",
                layout_systems=[sid],
                text=f"On page {number}, the app joined separate system boxes "
                f"at the line or bracket in system {i}.",
            )
        breaks.append(Counter(f for f in flags if f in _LAYOUT_BREAKS))
    start = 0
    for i in range(len(layouts)):
        common = breaks[i] & breaks[i + 1] if i + 1 < len(layouts) else {}
        if common:
            breaks[i + 1].subtract(common)
            continue
        if start < i:
            ids = [s["id"] for s in layouts[start : i + 1]]
            change = dict(
                kind="split",
                layout_systems=ids,
                text=f"On page {number}, the page reader split one system into "
                f"systems {start + 1} to {i + 1}.",
            )
            changes.update(dict.fromkeys(ids, change))
        start = i + 1
    return changes


def system_changes(systems):
    """Compare final staff membership to the saved layout, after all joins and splits."""
    changes = {}
    for page, entries in groupby(systems, key=lambda ps: ps[0]):
        layouts = page.layout["systems"]
        number = page.k + 1
        layout_changes = _layout_changes(layouts, number)
        positions = {s["id"]: i for i, s in enumerate(layouts, 1)}
        origins = {
            s["id"]: list(dict.fromkeys(page.idx.staff_system[st["id"]] for st in s["staves"]))
            for _, s in entries
        }
        counts = Counter(sid for ids in origins.values() for sid in ids)
        for sid, ids in origins.items():
            divided = [src for src in ids if counts[src] > 1]
            if divided:
                src = divided[0]
                text = (
                    f"On page {number}, the app reads system {positions[src]} "
                    f"as {counts[src]} systems."
                )
                change = dict(kind="split", layout_systems=ids, text=text)
            elif len(ids) > 1:
                first, last = positions[ids[0]], positions[ids[-1]]
                text = f"On page {number}, the app reads systems {first} to {last} as one."
                change = dict(kind="joined", layout_systems=ids, text=text)
            else:
                change = layout_changes.get(ids[0]) if ids else None
            if change:
                changes[page.k, sid] = change
    return changes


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


def roster_cuts(system, anchors, size):
    """Boundaries between successive ordered reductions inside an oversized box.
    Adjacent runs must repeat two distinct identified instruments. Never cut a bracket."""
    rows = system["staves"]
    resets = [k for k in range(1, len(anchors)) if anchors[k][1] < anchors[k - 1][1]]
    if not resets:
        return []
    runs = [{j for _, j in anchors[a:b]} for a, b in pairwise([0, *resets, len(anchors)])]
    if any(len(a & b) < 2 for a, b in pairwise(runs)):
        return []
    groups = group_rows(system)
    cuts = [0]
    for k in resets:
        choices = [
            i
            for i in range(anchors[k - 1][0] + 1, anchors[k][0] + 1)
            if i - cuts[-1] <= size and not any(g[0] < i <= g[-1] for _, g in groups if g)
        ]
        if not choices:
            return []
        cuts.append(max(choices, key=lambda i: gap(rows[i - 1], rows[i])))
    return cuts[1:] if len(rows) - cuts[-1] <= size else []


def repeated_end_group(reference, opening, signs, system):
    """Boundaries certified by repeated copies of the opening's last bracketed section."""
    groups = group_rows(system)
    for kind, members in group_rows(opening):
        if not members or members[0] == 0 or members[-1] != len(reference) - 1:
            continue
        signature = tuple(reference[i] for i in members)
        if None in signature or len(set(signature)) < 2:
            continue  # a row of identical treble clefs is not a distinctive section
        if sum(k == kind for k, g in group_rows(opening) if g) != 1:
            continue  # another family with this same symbol could end inside one system
        ends = set()
        for k, g in groups:
            if k != kind or len(g) < 2:
                continue
            observed = [signs[i] for i in g]
            if None in observed or len(set(observed)) < 2:
                continue
            # A reduction can omit bracket members. Bass instruments can switch to
            # tenor clef. For a partial match also require a visible inter-system gap.
            remaining = iter(signature)
            if not all(
                any(c == sign or (sign == ("C", 4, 0) and c == ("F", 4, 0)) for c in remaining)
                for sign in observed
            ):
                continue
            end = g[-1] + 1
            if end < len(signs) and tuple(observed) != signature:
                st = system["staves"]
                if gap(st[end - 1], st[end]) <= max(gap(st[i], st[j]) for i, j in pairwise(g)):
                    continue
            ends.add(end)
        ends = sorted(ends)
        if len(ends) < 2 or ends[-1] != len(signs):
            continue
        if any(b - a > len(reference) for a, b in pairwise([0, *ends])):
            continue
        if not any(g[0] < end <= g[-1] for end in ends[:-1] for _, g in groups if g):
            return ends[:-1]
    return []


def align(n_rows: int, n_template: int, score, pairs: set, template_pairs: set, fixed=None) -> list:
    """The two highest-scoring distinct ordered assignments. Ties take the higher rows.

    A suffix either skips template row j or takes it (two consecutive rows for a brace).
    These branches are disjoint. Only the two leaders per suffix can reach the final two.
    """

    @lru_cache(None)
    def best(i, j):
        if i == n_rows:
            return [(0, ())]
        if n_template - j < n_rows - i:
            return []
        options = best(i, j + 1).copy()
        width = 2 if i in pairs else 1
        allowed = not fixed or all(
            i + k not in fixed or j + k in fixed[i + k] for k in range(width)
        )
        if allowed and (width == 1 or j in template_pairs):
            taken = tuple(range(j, j + width))
            weight = sum(score(i + k, col) for k, col in enumerate(taken))
            options.extend((weight + v, taken + tail) for v, tail in best(i + width, j + width))
        return sorted(options, key=lambda a: (-a[0], a[1]))[:2]

    return best(0, 0)


def disputed_slots(weights, match, pairs, template_pairs, cutoff):
    """Slots whose occupant or absence differs on any path scoring at least cutoff."""
    rows, slots = len(match), len(weights[0])

    def edges(i, j):
        if j >= slots or slots - j < rows - i:
            return
        yield i, j + 1, 0
        width = 2 if i in pairs else 1
        if i < rows and j + width <= slots and (width == 1 or j in template_pairs):
            yield i + width, j + width, sum(weights[i + k][j + k] for k in range(width))

    @lru_cache(None)
    def suffix(i, j):
        if i == rows:
            return 0
        return max((w + suffix(a, b) for a, b, w in edges(i, j)), default=float("-inf"))

    occupied = {j: i for i, j in enumerate(match)}
    disputed = set()
    prefix = {(0, 0): 0}
    for j in range(slots):
        for i in range(rows + 1):
            if (i, j) not in prefix:
                continue
            for a, b, w in edges(i, j):
                total = prefix[i, j] + w
                if total + suffix(a, b) < cutoff:
                    continue
                prefix[a, b] = max(prefix.get((a, b), float("-inf")), total)
                for k in range(b - j):
                    occupant = i + k if a > i else None
                    if occupied.get(j + k) != occupant:
                        disputed.add(j + k)
    return disputed


def group_rows(system):
    """The ordered row indices in each bracket or brace drawn around a family."""
    rows = {st["id"]: i for i, st in enumerate(system["staves"])}
    return [
        (g["kind"], tuple(sorted(rows[s] for s in g["staves"] if s in rows)))
        for g in system["groups"]
        if g["kind"] in ("brace", "bracket")
    ]


def group_evidence(system, template_groups, names):
    """Possible template slots for each grouped row, using labelled peers to locate its family."""
    evidence = {}
    for kind, members in group_rows(system):
        if not members:
            continue
        compatible = [g for k, g in template_groups if k == kind and len(g) >= len(members)]
        if not compatible:
            continue

        def support(group, members=members):
            return sum(any(names(i, j) > 0 for j in group) for i in members)

        top = max(map(support, compatible))
        groups = [g for g in compatible if support(g) == top]
        for k, i in enumerate(members):
            # Leave enough slots for the preceding and following members of this group.
            slots = {j for g in groups for j in g[k : len(g) - len(members) + k + 1]}
            evidence.setdefault(i, []).append(slots)
    return evidence
