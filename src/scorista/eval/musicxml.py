"""`compare_musicxml`: two MusicXML files of the same score, compared note by note.

Both files are read by the same reader (`parse`) into one plain form, then aligned and
matched. The reader normalises what two correct writers may write differently:

- times: onsets and durations are exact fractions of a whole note, whatever `divisions`
  says (it may change inside a bar); a note's duration is its notated value (type, dots,
  tuplet ratio), each chord member its own; its `duration` element (what is heard) places it
  in time and is compared on its own as `sounding duration` where it differs from the
  notated value by a tick or more (only values the divisions cannot express may be rounded);
  without a type, as for whole-bar rests, the `duration` element is the value; a bar's length
  (the furthest point its notes, rests and forwards reach) is compared as `bar length`, up to
  the rounding of values the divisions cannot express;
- pitch: the sounding pitch, the written one moved by the part's transposition, with
  fractional alterations kept; another spelling of the same sound is the separate
  difference `spelling`; the printed accidental is compared by name only;
- voices: compared up to a consistent renaming within each staff of a part and bar; a note
  on another staff is `staff`;
- ties: a tie start or stop written as `tie`, `tied` or both is one tie start or stop;
- hidden notes and rests (`print-object="no"`) are dropped, and so are the rests of a voice
  that holds no note in the bar, however the silence is written (hidden or visible rests,
  `forward`, a whole-bar rest);
- clef, key, time and transposition: only changes are kept (a sign restated at a system
  start or as a courtesy sign is dropped), and a change written at the very end of a bar is
  taken as the first thing of the next bar; a key for one staff of a part with several is
  that staff's.

Fermatas and tremolos have their own `notation` report. The original note and part-bar
metrics stay comparable with earlier runs. `notation.exact_bars` additionally requires
the same signs at the same staff and onset, with the same tremolo ends and stroke counts.

Not read at all, so never a difference: layout and appearance (page and system breaks,
positions, stem directions, beams, notehead shapes, sizes, colours, fonts), tuplet brackets and
numbers, grace slashes, cue flags, accidental attributes (cautionary, editorial, parentheses),
key mode, the time signature's symbol (common or cut time), slurs, dynamics, hairpins, tempo and
other directions and words, other ornaments, technical marks other than bowings, harmonics,
open string, stopped and snap pizzicato, lyrics, fingerings, arpeggios, barline styles, repeats
and endings, multi-bar rest grouping, octave lines as lines (the pitch in `pitch` is compared,
so a lost octave line shows as `octave` differences), part names, instruments, credits,
metadata and measure numbers.

Parts are paired by id when every found part's id is an expected one, else in order (said in
`problems`). Bars are aligned across all parts at once by dynamic programming (an expected bar
matched to a found bar earns 0.5 plus the number of notes and rests the two share; unmatched
bars earn nothing), so a lost or added bar is one `missing bar` or `extra bar` and not a shift
of every bar after it; the report also gives the exact bars when every bar is compared with the
bar of the same index, and how many bars the alignment moved. Inside each pair of bars the
events are matched as `scorista.eval.compare.compare_unit` describes. A bar here is one part in
one bar; it is exact when nothing differs, clef, key, time, transposition and length included.
"""

from __future__ import annotations

import zipfile
from collections import Counter
from fractions import Fraction
from pathlib import Path

from lxml import etree

from .compare import SEMITONES, UnitResult, compare_unit, event, prf
from .musicxml_events import TECHNICAL, TYPES, read_mxl

BAND = 10  # bars the alignment may drift from the diagonal beyond the difference in counts
STEPS = "CDEFGAB"


def _root(source):
    if isinstance(source, etree._Element):
        return source
    if isinstance(source, Path):
        return read_mxl(source)
    data = source.encode() if isinstance(source, str) else source
    return etree.fromstring(data, etree.XMLParser(resolve_entities=False, no_network=True))


def parse(source) -> dict:
    """Read a score-partwise MusicXML (a Path to `.mxl` or `.musicxml`, its text, or its
    parsed root element) into `{"parts": [{"id", "name", "bars": [{"number", "length",
    "events", "changes", "notation"}]}], "problems": [...]}`. `changes` are
    `(onset, kind, staff, value)`
    tuples. Raises ValueError (or the XML or archive error) when the file cannot be read as
    score-partwise MusicXML with positive divisions."""
    root = _root(source)
    if root.tag != "score-partwise":
        raise ValueError(f"not score-partwise MusicXML: <{root.tag}>")
    problems: list = []
    parts = []
    elements = {p.get("id"): p for p in root.iter("part")}
    for sp in root.iter("score-part"):
        pid = sp.get("id")
        if pid not in elements:
            problems.append(f"part {pid}: listed but has no music")
            continue
        bars = _bars(elements[pid], f"part {pid}", problems)
        parts.append({"id": pid, "name": sp.findtext("part-name"), "bars": bars})
    return {"parts": parts, "problems": problems}


def _text(el, path, default=None):
    v = el.findtext(path)
    return default if v is None else v.strip()


def _ticks(el, divisions, where) -> Fraction:
    """The duration element of `el` in whole notes."""
    try:
        return Fraction(int(_text(el, "duration", "0")), 4 * divisions)
    except ValueError as e:
        raise ValueError(f"{where}: duration {el.findtext('duration')!r}") from e


class _Part:
    """What a part's attributes have set so far."""

    def __init__(self):
        self.divisions = None
        self.staves = 1
        self.transpose = (0, 0, 0)  # diatonic, chromatic, octave change
        self.state: dict = {}


def _bars(part, where, problems) -> list:
    st = _Part()
    pending: list = []
    bars = []
    for b_index, measure in enumerate(part.findall("measure")):
        here = f"{where} bar {b_index}"
        pos = end = Fraction(0)
        exact: dict = {"rounding": Fraction(0)}
        events, changes, last = [], pending, None
        notation = set()
        pending = []
        for el in measure:
            if el.tag == "attributes":
                _attributes(el, st, pos, changes, here, problems)
            elif el.tag in ("backup", "forward"):
                pos += _ticks(el, st.divisions or 1, here) * (-1 if el.tag == "backup" else 1)
            elif el.tag == "note":
                if st.divisions is None:
                    problems.append(f"{here}: a note before any divisions; taken as 1")
                    st.divisions = 1
                last = _note(el, events, last, pos, exact, st, here, problems)
                if el.find("notations") is not None and el.get("print-object") != "no":
                    _read_notation(el, last["onset"], notation)
                if el.find("chord") is None and el.find("grace") is None:
                    pos += _ticks(el, st.divisions, here)
            end = max(end, pos)
        if end > 0:
            pending = [(Fraction(0), *c[1:]) for c in changes if c[0] >= end]
            changes = [c for c in changes if c[0] < end]
        sounding = {(e["staff"], e["voice"]) for e in events if e["kind"] == "note" and e["notes"]}
        kept = []
        for e in events:
            hidden = e.pop("hidden")
            if e["notes"] or (
                e["kind"] == "rest" and not hidden and (e["staff"], e["voice"]) in sounding
            ):
                e["notes"].sort(key=lambda n: (n["octave"], STEPS.index(n["step"]), n["alter"]))
                kept.append(e)
        bars.append(
            {
                "number": measure.get("number"),
                "length": end,
                "rounding": exact["rounding"],  # how far the writer's rounding may move `end`
                "events": kept,
                "changes": changes,
                "notation": notation,
            }
        )
    if pending and bars:
        bars[-1]["changes"] += pending
    return bars


def _read_notation(el, onset, signs):
    """Count a sign once per staff and onset, even if repeated on every chord member.

    Read before the evaluator drops a silent voice's rests. A fermata on a whole-bar
    rest is still visible. An empty fermata element is the normal printed form.
    """
    staff = int(_text(el, "staff", "1"))
    kind = "rest" if el.find("rest") is not None else "note"
    if el.find("grace") is not None:
        kind = "grace"
    if el.find("notations/fermata") is not None:
        signs.add(("fermata", staff, onset, kind, ""))
    for tremolo in el.iterfind("notations/ornaments/tremolo"):
        detail = f"{tremolo.get('type', 'single')} {(tremolo.text or '').strip()}"
        signs.add(("tremolo", staff, onset, kind, detail))


def _attributes(el, st, pos, changes, where, problems):
    if el.findtext("divisions") is not None:
        st.divisions = int(_text(el, "divisions"))
        if st.divisions <= 0:
            raise ValueError(f"{where}: divisions {st.divisions}")
    if el.findtext("staves") is not None:
        st.staves = int(_text(el, "staves"))
    found = []
    for key in el.iterfind("key"):
        if key.findtext("fifths") is None:
            problems.append(f"{where}: a key without fifths is not compared")
            continue
        number = int(key.get("number", "0"))
        found.append(("key", number if st.staves > 1 else 0, int(_text(key, "fifths"))))
    for time in el.iterfind("time"):
        beats, types = time.findall("beats"), time.findall("beat-type")
        if not beats or len(beats) != len(types):
            problems.append(f"{where}: a time signature without beats is not compared")
            continue
        value = tuple(
            (tuple(int(x) for x in b.text.split("+")), int(t.text))
            for b, t in zip(beats, types, strict=True)
        )
        found.append(("time", 0, value))
    for clef in el.iterfind("clef"):
        line = _text(clef, "line")
        value = (_text(clef, "sign"), line and int(line), int(_text(clef, "clef-octave-change", 0)))
        found.append(("clef", int(clef.get("number", "1")), value))
    for tr in el.iterfind("transpose"):
        st.transpose = (
            int(_text(tr, "diatonic", 0)),
            int(_text(tr, "chromatic", 0)),
            int(_text(tr, "octave-change", 0)),
        )
        found.append(("transpose", 0, st.transpose))
    for k, staff, value in found:
        if st.state.get((k, staff), (0, 0, 0) if k == "transpose" else None) != value:
            st.state[(k, staff)] = value
            changes.append((pos, k, staff, value))


def _tie(el, kind: str) -> bool:
    return any(t.get("type") == kind for t in el.iterfind("tie")) or any(
        t.get("type") == kind for t in el.iterfind("notations/tied")
    )


def _sounding(step: str, alter: Fraction, octave: int, transpose) -> tuple:
    """The written pitch moved by a transposition (diatonic, chromatic, octave change)."""
    diatonic, chromatic, octaves = transpose
    if transpose == (0, 0, 0):
        return step, alter, octave
    midi = 12 * (octave + 1) + SEMITONES[step] + alter + chromatic + 12 * octaves
    k = STEPS.index(step) + diatonic
    new_step, new_octave = STEPS[k % 7], octave + k // 7 + octaves
    return new_step, midi - 12 * (new_octave + 1) - SEMITONES[new_step], new_octave


def _value(el, divisions, grace, where, problems) -> Fraction:
    """The notated value of a note or rest in whole notes."""
    typ = _text(el, "type")
    rest = el.find("rest")
    if typ is None or (rest is not None and rest.get("measure") == "yes"):
        if grace:
            problems.append(f"{where}: a grace note without type; its duration is taken as 0")
        return _ticks(el, divisions, where)
    if typ not in TYPES:
        problems.append(f"{where}: note type {typ!r} unknown; its duration is taken from duration")
        return _ticks(el, divisions, where)
    dur = TYPES[typ] * (2 - Fraction(1, 2 ** len(el.findall("dot"))))
    tm = el.find("time-modification")
    if tm is not None and not grace:
        dur = dur * int(_text(tm, "normal-notes")) / int(_text(tm, "actual-notes"))
    return dur


def _note(el, events, last, pos, exact, st, where, problems):
    divisions = st.divisions
    voice = _text(el, "voice", "1")
    staff = int(_text(el, "staff", "1"))
    grace = el.find("grace") is not None
    rest = el.find("rest")
    hidden = el.get("print-object") == "no"
    arts = [a.tag for a in el.iterfind("notations/articulations/*")]
    arts += [a.tag for a in el.iterfind("notations/technical/*") if a.tag in TECHNICAL]
    note = None
    if rest is None:
        if el.find("pitch") is None:
            problems.append(f"{where}: a note without pitch (unpitched) is not compared")
        else:
            step, alter, octave = _sounding(
                _text(el, "pitch/step"),
                Fraction(_text(el, "pitch/alter", "0")),
                int(_text(el, "pitch/octave")),
                st.transpose,
            )
            note = {
                "step": step,
                "alter": alter,
                "octave": octave,
                "tie": _tie(el, "start"),
                "tie_stop": _tie(el, "stop"),
                "accidental": _text(el, "accidental"),
            }
    dur = _value(el, divisions, grace, where, problems)
    written = _ticks(el, divisions, where)
    if not grace and (dur * 4 * divisions).denominator != 1:  # a value the ticks cannot hold
        exact["rounding"] += abs(written - dur)
    # heard: the duration element where it differs from the notated value by a tick or more
    sound = None if grace or abs(written - dur) * 4 * divisions < 1 else written
    if el.find("chord") is not None and last is not None:
        if (dur, sound) == (last["duration"], last["sound"]):
            if note is not None and not hidden:
                last["notes"].append(note)
            last["articulations"] = tuple(sorted(set(last["articulations"]) | set(arts)))
            return last
        # a chord member of another length is a note of its own at the chord's onset
        onset = last["onset"]
    else:
        here = pos
        onset, slack = exact.get(voice, (None, 0))
        # follow the notated values of the voice while the divisions disagree by no more than
        # the writer rounded the notes since the last agreement (their duration elements
        # against their notated values); a disagreement beyond that is real
        if onset is None or abs(onset - here) > slack:
            onset, slack = here, 0
        if not grace:
            exact[voice] = (onset + dur, slack + abs(written - dur))
    e = event(
        "rest" if rest is not None else "note",
        onset,
        dur,
        voice,
        [] if note is None or hidden else [note],
        staff=staff,
        grace=grace,
        articulations=arts,
        sound=sound,
    )
    e["hidden"] = hidden
    events.append(e)
    return e if el.find("chord") is None or last is None else last


def _key(e):
    return (
        [("r", e["onset"], e["duration"])]
        if e["kind"] == "rest"
        else [
            (n["step"], n["alter"], n["octave"], e["onset"], e["duration"], e["grace"])
            for n in e["notes"]
        ]
    )


def align(exp_cols: list, got_cols: list) -> list:
    """Monotone alignment of two lists of bar columns (each a list of Counters, one per part):
    a list of (i or None, j or None) in order."""
    n, m = len(exp_cols), len(got_cols)
    lo, hi = min(0, m - n) - BAND, max(0, m - n) + BAND

    def sim(i, j):
        s = 0.5
        for a, b in zip(exp_cols[i], got_cols[j], strict=True):
            s += sum((a & b).values()) if a or b else 1
        return s

    score, back = {(0, 0): 0.0}, {}
    for i in range(n + 1):
        for j in range(max(0, i + lo), min(m, i + hi) + 1):
            if i == j == 0:
                continue
            best, arg = None, None
            if i and j and (i - 1, j - 1) in score:
                best, arg = score[(i - 1, j - 1)] + sim(i - 1, j - 1), (i - 1, j - 1)
            for prev in ((i - 1, j), (i, j - 1)):
                if prev in score and (best is None or score[prev] > best):
                    best, arg = score[prev], prev
            score[(i, j)], back[(i, j)] = best, arg
    out, cell = [], (n, m)
    while cell != (0, 0):
        prev = back[cell]
        di, dj = cell[0] - prev[0], cell[1] - prev[1]
        out.append((prev[0] if di else None, prev[1] if dj else None))
        cell = prev
    return out[::-1]


def _changes(exp, got, res: UnitResult):
    """Clef, key, time and transposition changes of one bar: equal ones first, then the same
    change at another onset, then another value at the same onset; each pair one difference,
    each change left over one."""

    def show(c):
        return f"{c[1]} {c[3]} @{c[0]}" + (f" staff {c[2]}" if c[2] else "")

    left_e, left_g = list(exp), list(got)
    for same in (lambda c, d: c == d, lambda c, d: c[1:] == d[1:], lambda c, d: c[:3] == d[:3]):
        for c in list(left_e):
            d = next((d for d in left_g if same(c, d)), None)
            if d is None:
                continue
            left_e.remove(c)
            left_g.remove(d)
            if c != d:
                res.add(c[1], c[2] or 1, show(c), show(d))
    for c in left_e:
        res.add(c[1], c[2] or 1, show(c), "")
    for d in left_g:
        res.add(d[1], d[2] or 1, "", show(d))


def _pair_parts(exp, found, problems) -> list:
    """(expected part index, found part index) pairs: by id when every found id is an
    expected one, else in order."""
    ids = [p["id"] for p in exp["parts"]]
    got = [p["id"] for p in found["parts"]]
    if got and len(set(got)) == len(got) and set(got) <= set(ids):
        return [(ids.index(g), k) for k, g in enumerate(got)]
    if got and got != ids[: len(got)]:
        problems.append(f"part ids differ ({ids} against {got}); parts paired in order")
    return [(k, k) for k in range(min(len(ids), len(got)))]


def _voices(bar) -> int:
    return len({(e["staff"], e["voice"]) for e in bar["events"]})


def _compare_bar(a, b, single_page_first=False) -> UnitResult:
    res = compare_unit(a["events"], b["events"])
    ca, cb = a["changes"], b["changes"]
    if single_page_first:  # a meter stated at the very first bar by one side only
        ta = [c for c in ca if c[1] == "time" and c[0] == 0]
        tb = [c for c in cb if c[1] == "time" and c[0] == 0]
        if bool(ta) != bool(tb):
            ca, cb = [c for c in ca if c not in ta], [c for c in cb if c not in tb]
    _changes(ca, cb, res)
    if abs(a["length"] - b["length"]) > a["rounding"] + b["rounding"]:
        res.add("bar length", 1, f"length {a['length']}", f"length {b['length']}")
    return res


def compare_musicxml(expected, got, single_page: bool = False) -> dict:
    """Compare a found MusicXML (`got`) with the expected one; each a Path (`.mxl`,
    `.musicxml`), the file's text or a parsed root. See the module docstring for what is
    normalised and what is ignored.

    `single_page` is for a page read alone: a time signature stated at the very first bar by
    only one side (the page shows none; the reader assumed or the source carried one) is not
    counted. Off by default.

    Returns a report: `notes` and `rests` (expected, got, found, precision, recall, F1),
    `bars` (part-bars expected and got; exact and exact on notes, with shares of the expected;
    the expected bars with at most one voice and how many are exact; `same_index_exact`, the
    exact bars when each bar is compared with the found bar of the same index; `moved`, the
    bars the alignment matched to another index), `differences` (count per kind),
    `mismatches` (every difference with part, bar index, measure number and staff),
    `notation` (fermata and tremolo precision/recall, exact bars including the signs and
    separate missing/extra signs with zero-based bar indices), `problems`
    (what either reader could not read, how parts were paired) and `ignored`. Counts of
    expected notes, rests and bars are taken from the whole expected file, so nothing the
    found file lacks drops out of a denominator. A `got` that cannot be read is scored as
    empty, with the error in `problems`; an `expected` that cannot be read raises."""
    exp = parse(expected)
    try:
        found = parse(got)
    except (ValueError, etree.XMLSyntaxError, OSError, KeyError, zipfile.BadZipFile) as e:
        found = {"parts": [], "problems": [f"cannot read: {type(e).__name__}: {e}"]}
    problems = list(found["problems"])
    pairs = _pair_parts(exp, found, problems)
    mismatches: list = []
    count = Counter()

    def add(res, pe, pg, i, j):
        part = exp["parts"][pe] if pe is not None else found["parts"][pg]
        number = part["bars"][i]["number"] if pe is not None and i is not None else None
        count["notes_found"] += res.notes_found
        count["rests_found"] += res.rests_found
        for d in res.differences:
            mismatches.append(
                {
                    "kind": d["kind"],
                    "part": (pe if pe is not None else pg) + 1,
                    "part_id": part["id"],
                    "bar": i,
                    "number": number,
                }
                | {"got_bar": j, "staff": d["staff"], "expected": d["expected"], "got": d["got"]}
            )

    def bar_of(score, p, k):
        bars = score["parts"][p]["bars"]
        return bars[k] if k is not None and k < len(bars) else None

    aligned = {}  # (pe, i) -> exact, when matched to the found bar of the same index
    exp_cols = _columns(exp, [pe for pe, _ in pairs])
    got_cols = _columns(found, [pg for _, pg in pairs])
    columns = align(exp_cols, got_cols) if pairs else []
    for i, j in columns:
        if i is None or j is None:  # a whole bar column on one side only: one difference
            res = UnitResult()
            if j is None:
                res.add("missing bar", 1, f"bar {i}")
            else:
                res.add("extra bar", 1, "", f"bar {j}")
            add(res, pairs[0][0] if j is None else None, pairs[0][1], i, j)
            continue
        count["moved"] += i != j
        for pe, pg in pairs:
            a, b = bar_of(exp, pe, i), bar_of(found, pg, j)
            if a is None and b is None:
                continue
            if a is None:  # the expected part is shorter
                add(compare_unit([], b["events"]), None, pg, None, j)
                continue
            if b is None:  # the found part is shorter
                res = compare_unit(a["events"], [])
                res.add("missing bar", 1, f"bar {i} of this part")
            else:
                res = _compare_bar(a, b, single_page and i == j == 0)
            add(res, pe, pg, i, j)
            ok = b is not None and res.exact
            count["exact"] += ok
            count["exact_with_notation"] += ok and a["notation"] == b["notation"]
            count["exact_notes"] += b is not None and res.exact_notes
            count["single_voice_exact"] += ok and _voices(a) <= 1
            if i == j:
                aligned[(pe, i)] = ok
    for pe, pg in pairs:
        for i, a in enumerate(exp["parts"][pe]["bars"]):
            if (pe, i) in aligned:
                count["same_index_exact"] += aligned[(pe, i)]
            elif (b := bar_of(found, pg, i)) is not None:
                count["same_index_exact"] += _compare_bar(a, b, single_page and i == 0).exact
    paired_e, paired_g = {pe for pe, _ in pairs}, {pg for _, pg in pairs}
    if [pe for pe, _ in pairs] != sorted(pe for pe, _ in pairs):
        res = UnitResult()
        res.add("part order", 1, "parts in the expected order", "another order")
        add(res, pairs[0][0], pairs[0][1], None, None)
    for pe, part in enumerate(exp["parts"]):
        if pe not in paired_e:
            res = UnitResult()
            res.add("missing part", 1, part["name"] or part["id"])
            add(res, pe, None, None, None)
    for pg, part in enumerate(found["parts"]):
        if pg not in paired_g:
            res = UnitResult()
            res.add("extra part", 1, "", part["name"] or part["id"])
            add(res, None, pg, None, None)
    totals = {}
    for name, score in (("expected", exp), ("got", found)):
        events = [e for p in score["parts"] for bar in p["bars"] for e in bar["events"]]
        totals[f"notes_{name}"] = sum(len(e["notes"]) for e in events)
        totals[f"rests_{name}"] = sum(e["kind"] == "rest" for e in events)
        totals[f"bars_{name}"] = sum(len(p["bars"]) for p in score["parts"])
    n = totals["bars_expected"]
    single = sum(_voices(bar) <= 1 for p in exp["parts"] for bar in p["bars"])
    return {
        "notes": prf(count["notes_found"], totals["notes_expected"], totals["notes_got"]),
        "rests": prf(count["rests_found"], totals["rests_expected"], totals["rests_got"]),
        "notation": _notation_report(exp, found, pairs, columns, count["exact_with_notation"]),
        "bars": {
            "expected": n,
            "got": totals["bars_got"],
            "exact": count["exact"],
            "exact_share": count["exact"] / n if n else 1.0,
            "exact_notes": count["exact_notes"],
            "exact_notes_share": count["exact_notes"] / n if n else 1.0,
            "single_voice": single,
            "single_voice_exact": count["single_voice_exact"],
            "same_index_exact": count["same_index_exact"],
            "moved": count["moved"],
        },
        "differences": dict(Counter(m["kind"] for m in mismatches)),
        "mismatches": mismatches,
        "problems": {"expected": exp["problems"], "got": problems},
        "ignored": IGNORED,
    }


def _notation_report(expected, found, pairs, columns, exact_bars):
    """Use the same part and bar alignment as the notes, including unpaired signs."""

    def located(score, side):
        parts = {pair[side]: pair for pair in pairs}
        bars = {col[side]: col for col in columns}

        def alone(index):
            return (None, index) if side else (index, None)

        return {
            (*sign, *parts.get(p, alone(p)), *(bars.get(i, alone(i)) if p in parts else alone(i)))
            for p, part in enumerate(score["parts"])
            for i, bar in enumerate(part["bars"])
            for sign in bar["notation"]
        }

    left, right = located(expected, 0), located(found, 1)
    wanted, got, matched = (Counter(k[0] for k in keys) for keys in (left, right, left & right))
    result = {k: prf(matched[k], wanted[k], got[k]) for k in ("fermata", "tremolo")}
    changes = []
    for change, missing in (("missing", left - right), ("extra", right - left)):
        for kind, staff, onset, owner, detail, pe, pg, i, j in missing:
            changes.append(
                dict(
                    kind=kind,
                    change=change,
                    part=(pe if pe is not None else pg) + 1,
                    bar=i,
                    got_bar=j,
                    staff=staff,
                    onset=str(onset),
                    owner=owner,
                    detail=detail,
                )
            )
    changes.sort(
        key=lambda m: (
            m["part"],
            m["bar"] if m["bar"] is not None else -1,
            m["got_bar"] if m["got_bar"] is not None else -1,
            m["staff"],
            Fraction(m["onset"]),
            m["kind"],
            m["owner"],
            m["change"],
            m["detail"],
        )
    )
    return {**result, "exact_bars": exact_bars, "mismatches": changes}


def _columns(score, parts: list) -> list:
    n = max((len(score["parts"][p]["bars"]) for p in parts), default=0)
    out = []
    for i in range(n):
        col = []
        for p in parts:
            bars = score["parts"][p]["bars"]
            col.append(
                Counter(k for e in bars[i]["events"] for k in _key(e))
                if i < len(bars)
                else Counter()
            )
        out.append(col)
    return out


IGNORED = [
    "divisions: times are exact fractions of a whole note",
    "the duration element of a note that has a type, within a tick of its notated value",
    "voice numbers, up to a consistent renaming within each staff, part and bar",
    "hidden notes and rests (print-object no)",
    "rests of a voice that holds no note in the bar, however the silence is written",
    "tie written as tie, tied or both",
    "clef, key, time and transposition restated without a change; a change at a bar's end"
    " counts at the next",
    "layout and appearance: breaks, positions, stem directions, beams, notehead shapes, sizes,"
    " colours, fonts",
    "tuplet brackets and numbers, grace slashes, cue flags",
    "accidental attributes (cautionary, editorial, parentheses); key mode; time symbol",
    "slurs, dynamics, hairpins, tempo, directions, words, ornaments except tremolo, fingerings,"
    " arpeggios, lyrics",
    "technical marks other than up-bow, down-bow, harmonic, open-string, stopped, snap-pizzicato",
    "barline styles, repeats, endings, multi-bar rest grouping",
    "octave lines as lines (pitch elements are compared as written)",
    "part names, instruments, credits, metadata, measure numbers",
]
