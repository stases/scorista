"""Consistency checks that flag cells for review (docs/assembly.md, "Checks").

`flags(layout, symbols, events)` lists, per cell, what is doubtful and why: a bar whose
events do not fill its length, a notehead without the stem its value needs, a mark that
attaches to nothing, a reading the rules had to choose, and marks the reader scored low.
`events` may be the assembler's output or a version a person edited; the duration checks
use it as given, the attachment checks read the marks again.
"""

from __future__ import annotations

from fractions import Fraction

from scorista.assemble import read_page
from scorista.assemble.page import bars
from scorista.formats.schema import family

from .rhythm import staff_onsets

LOW_SCORE = 0.5
# Preview operating point measured on quartet pages (docs/editor/flags.md).
REVIEW_SCORES = {"notehead": 0.50, "beam": 0.35}
# families whose marks must be part of an event, a sign or a span
ATTACHED = (
    "notehead",
    "rest",
    "stem",
    "beam",
    "flag",
    "dot",
    "accidental",
    "artic",
    "fermata",
    "ornament",
    "tuplet",
    "tremolo",
    "curve",
    "clef",
    "timesig",
    "slash",
    "breath",
    "caesura",
)
KIND_ORDER = (
    "layout",
    "bar_duration",
    "overlap",
    "no_stem",
    "no_head",
    "position",
    "unattached",
    "ambiguous",
    "repaired",
    "unknown",
    "low_score",
    "empty",
    "staff_onset",
    "unused_note_mark",
    "weak_notehead",
    "weak_beam",
)


def flags(layout: dict, symbols: dict, events: dict) -> list:
    """Flags of a page: dicts {cell, kind, marks, text}, `cell` null for a mark outside every
    cell. Kinds: bar_duration, overlap, no_stem, no_head (a stem whose notehead end has
    none), position (a notehead between line and space), unattached, ambiguous, repaired (a
    reading chosen because it makes the bar add up), unknown, low_score, empty; and layout (a
    system the page reader doubts: its `flags`, on the first cell of its top staff; and the
    page's `flags`, without a cell). The preview also uses staff_onset, unused_note_mark,
    weak_notehead and weak_beam (docs/editor/flags.md)."""
    page = read_page(layout, symbols)
    out = []
    firsts = {}
    for c in layout["cells"]:
        firsts.setdefault(c["staff"], c["id"])
    for s in layout["systems"]:
        if s.get("flags"):
            cell = firsts.get(s["staves"][0]["id"])
            out.append(_flag(cell, "layout", [], "; ".join(s["flags"])))
    for text in layout.get("flags", []):
        out.append(_flag(None, "layout", [], text))
    by_cell = {c["cell"]: c for c in events["cells"]}
    ends: dict = {}
    for c in layout["cells"]:
        entry = by_cell.get(c["id"])
        evs = entry["events"] if entry else []
        if not evs:
            out.append(_flag(c["id"], "empty", [], "no notes or rests read in this bar"))
            continue
        ends[c["id"]] = _voice_ends(evs, c["id"], out)
    # bar lengths: the time signature, or what the other staves of the column agree on
    marked = {c["cell"]: c["events"] for c in page.events["cells"]}
    for c in layout["cells"]:
        if c["id"] not in ends:
            continue
        target = page.lengths[c["id"]][0]
        if target is not None:
            target *= bars(c)
        end = max(ends[c["id"]].values())
        # a voice that ends elsewhere than the marks make it end (an edit) and not at the bar
        read = _voice_ends(marked.get(c["id"], []), c["id"], [])
        for v, e in ends[c["id"]].items():
            if v in read and e != read[v] and e != target and marked.get(c["id"]):
                out.append(
                    _flag(
                        c["id"],
                        "bar_duration",
                        [],
                        f"voice {v} ends at {e} of a whole note; its marks end it at {read[v]}",
                    )
                )
        if target is not None and end != target:
            out.append(
                _flag(
                    c["id"],
                    "bar_duration",
                    [],
                    f"the bar lasts {end} of a whole note, its time signature or the other "
                    f"staves {target}",
                )
            )
        for v, e in ends[c["id"]].items():
            if target is not None and e > target and e != end:
                out.append(_flag(c["id"], "bar_duration", [], f"voice {v} runs past the bar"))
    used = set()
    for entry in events["cells"]:
        for e in entry["events"]:
            used |= set(e.get("marks", []))
            used |= {n["head"] for n in e["notes"] if n.get("head")}
        for sg in entry.get("signs", []):
            used |= set(sg["marks"])
        for sp in entry.get("spans", []):
            used.add(sp["mark"])
    for entry in events["cells"]:
        for sp in entry.get("spans", []):
            sides = (("start", "left"), ("end", "right"))
            lost = [e for e, side in sides if sp[e] is None and side not in sp["open"]]
            if lost:
                out.append(
                    _flag(
                        entry["cell"],
                        "unattached",
                        [sp["mark"]],
                        f"a {sp['kind']} whose {' and '.join(lost)} touches no note",
                    )
                )
    used |= {i for r in page.readings.values() for i in r.copies}  # read with their twin
    loose = {m["id"]: why for r in page.readings.values() for m, why in r.loose}
    for m in symbols["marks"]:
        if m["staff"] is None or m["id"] in used or family(m["cls"]) not in ATTACHED:
            continue
        if m["cell"] is None and family(m["cls"]) in ("clef", "timesig", "accidental"):
            continue  # courtesy signs after the last barline
        why = loose.get(m["id"], f"a {m['cls']} mark that no note, rest or sign uses")
        out.append(_flag(m["cell"], "unattached", [m["id"]], why))
        if m["cell"] is not None and family(m["cls"]) in ("accidental", "stem"):
            out.append(
                _flag(
                    m["cell"],
                    "unused_note_mark",
                    [m["id"]],
                    f"This {family(m['cls'])} belongs to no note: a note may be missing or wrong.",
                )
            )
    for cid, r in page.readings.items():
        for kind, marks, text in r.doubts + r.timing:
            out.append(_flag(cid, kind, list(marks), text))
    copies = {i for r in page.readings.values() for i in r.copies}
    for m in symbols["marks"]:
        score = m.get("score")
        fam = family(m["cls"])
        if (
            m["cell"] is not None
            and score is not None
            and fam in REVIEW_SCORES
            and score <= REVIEW_SCORES[fam]
            and m["id"] not in copies
        ):
            out.append(
                _flag(
                    m["cell"],
                    "weak_" + fam,
                    [m["id"]],
                    f"The reader scored this {fam} {score:.2f}.",
                )
            )
        if (
            score is not None
            and score < LOW_SCORE
            and family(m["cls"]) in ATTACHED  # marks assembly reads
            and m["id"] not in copies  # a second find of a mark already read
        ):
            out.append(
                _flag(
                    m["cell"],
                    "low_score",
                    [m["id"]],
                    f"the reader is unsure of this {m['cls']} ({score:.2f})",
                )
            )
    out.extend(staff_onsets(layout, events, {m["id"]: m for m in symbols["marks"]}))
    order = {c["id"]: k for k, c in enumerate(layout["cells"])}
    out.sort(key=lambda f: (order.get(f["cell"], -1), KIND_ORDER.index(f["kind"])))
    return out


def _voice_ends(evs, cid, out) -> dict:
    ends: dict = {}
    last: dict = {}
    for e in evs:
        if e["grace"]:
            continue
        on, d = Fraction(e["onset"]), Fraction(e["duration"])
        v = e["voice"]
        if v in last and on < last[v]:
            out.append(
                _flag(
                    cid,
                    "overlap",
                    e.get("marks", [])[:1],
                    f"voice {v} has two notes sounding at once",
                )
            )
        last[v] = max(last.get(v, Fraction(0)), on + d)
        ends[v] = last[v]
    return ends or {1: Fraction(0)}


def _flag(cell, kind, marks, text) -> dict:
    return {"cell": cell, "kind": kind, "marks": marks, "text": text}
