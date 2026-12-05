"""`compare_musicxml`: two MusicXML files of the same score, compared note by note.

Both files are read by the same reader (`parse`) into one plain form, then aligned and
matched. The reader normalises what two correct writers may write differently:

- times: onsets and durations are exact fractions of a whole note, whatever `divisions`
  says; a note's duration is its notated value (type, dots, tuplet ratio), and its
  `duration` element (what is heard) places it in time and is compared on its own only
  where it differs from the notated value by more than rounding (a tick, and a sixteenth of
  the value) as `sounding duration`; without a type, as for whole-bar rests, the `duration`
  element is the value;
- voices: compared up to a consistent renaming within each part and bar;
- ties: a tie start or stop written as `tie`, `tied` or both is one tie start or stop;
- hidden notes and rests (`print-object="no"`) are dropped, and so are the rests of a voice
  that holds no note in the bar, however the silence is written (hidden or visible rests,
  `forward`, a whole-bar rest);
- clef, key and time: only changes are kept (a sign restated at a system start or as a
  courtesy sign is dropped), and a change written at the very end of a bar is taken as the
  first thing of the next bar;
- spelling: notes are matched on sounding pitch; another spelling of the same pitch is the
  separate difference `spelling`; the printed accidental is compared by name only.

Not read at all, so never a difference: layout and appearance (page and system breaks,
positions, stem directions, beams, notehead shapes, sizes, colours, fonts), tuplet brackets and
numbers, grace slashes, cue flags, accidental attributes (cautionary, editorial, parentheses),
key mode, the time signature's symbol (common or cut time), slurs, dynamics, hairpins, tempo and
other directions and words, fermatas, ornaments, technical marks other than bowings, harmonics,
open string, stopped and snap pizzicato, lyrics, fingerings, arpeggios, barline styles, repeats
and endings, multi-bar rest grouping, octave lines as lines (the pitch in `pitch` is compared,
so a lost octave line shows as `octave` differences), transposition, part names, instruments,
credits, metadata and measure numbers.

Parts are paired in order. Bars are aligned across all parts at once by dynamic programming
(an expected bar matched to a found bar earns 0.5 plus the number of notes and rests the two
share; unmatched bars earn nothing), so a lost or added bar is one `missing bar` or `extra
bar` and not a shift of every bar after it. Inside each pair of bars the events are matched as
`scorista.eval.compare.compare_unit` describes. A bar here is one part in one bar; it is exact
when nothing differs, clef, key and time changes included.
"""

from __future__ import annotations

from collections import Counter
from fractions import Fraction
from pathlib import Path

from lxml import etree

from .compare import UnitResult, compare_unit, event, prf
from .musicxml_events import TECHNICAL, TYPES, read_mxl

KINDS = (
    "pitch", "octave", "alter", "spelling", "duration", "onset", "grace", "missing note",
    "extra note", "missing rest", "extra rest", "tie", "accidental display", "voice", "chord",
    "articulation", "clef", "key", "time", "missing bar", "extra bar", "missing part",
    "extra part",
)  # fmt: skip
BAND = 10  # bars the alignment may drift from the diagonal beyond the difference in counts


def _root(source):
    if isinstance(source, etree._Element):
        return source
    if isinstance(source, Path):
        return read_mxl(source)
    data = source.encode() if isinstance(source, str) else source
    return etree.fromstring(data, etree.XMLParser(resolve_entities=False, no_network=True))


def parse(source) -> dict:
    """Read a score-partwise MusicXML (a Path to `.mxl` or `.musicxml`, its text, or its
    parsed root element) into
    `{"parts": [{"id", "name", "bars": [{"number", "events", "changes"}]}], "problems": [...]}`.
    `changes` are `(onset, kind, staff, value)` tuples. Raises ValueError when the file is not
    score-partwise MusicXML."""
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


def _bars(part, where, problems) -> list:
    divisions = None
    state: dict = {}
    pending: list = []
    bars = []
    for b_index, measure in enumerate(part.findall("measure")):
        here = f"{where} bar {b_index}"
        pos = end = 0
        exact: dict = {}
        events, changes, last = [], pending, None
        pending = []
        for el in measure:
            if el.tag == "attributes":
                if el.findtext("divisions") is not None:
                    divisions = int(_text(el, "divisions"))
                onset = Fraction(pos, 4 * (divisions or 1))
                for k, staff, value in _attributes(el, here, problems):
                    if state.get((k, staff)) != value:
                        state[(k, staff)] = value
                        changes.append((onset, k, staff, value))
            elif el.tag in ("backup", "forward"):
                pos += int(_text(el, "duration")) * (-1 if el.tag == "backup" else 1)
            elif el.tag == "note":
                if divisions is None:
                    problems.append(f"{here}: a note before any divisions; taken as 1")
                    divisions = 1
                last = _note(el, events, last, pos, exact, divisions, here, problems)
                if el.find("chord") is None and el.find("grace") is None:
                    pos += int(_text(el, "duration", 0))
            end = max(end, pos)
        bar_end = Fraction(end, 4 * (divisions or 1))
        if bar_end > 0:
            pending = [(Fraction(0), *c[1:]) for c in changes if c[0] >= bar_end]
            changes = [c for c in changes if c[0] < bar_end]
        sounding = {(e["staff"], e["voice"]) for e in events if e["kind"] == "note" and e["notes"]}
        kept = []
        for e in events:
            hidden = e.pop("hidden")
            if e["notes"] or (
                e["kind"] == "rest" and not hidden and (e["staff"], e["voice"]) in sounding
            ):
                e["notes"].sort(key=lambda n: (n["octave"], "CDEFGAB".index(n["step"]), n["alter"]))
                kept.append(e)
        bars.append({"number": measure.get("number"), "events": kept, "changes": changes})
    if pending and bars:
        bars[-1]["changes"] += pending
    return bars


def _attributes(el, where, problems):
    for key in el.iterfind("key"):
        if key.findtext("fifths") is None:
            problems.append(f"{where}: a key without fifths is not compared")
            continue
        yield "key", 0, int(_text(key, "fifths"))
    for time in el.iterfind("time"):
        if time.findtext("beats") is None:
            problems.append(f"{where}: a time signature without beats is not compared")
            continue
        beats = sum(int(x) for x in _text(time, "beats").split("+"))
        yield "time", 0, (beats, int(_text(time, "beat-type")))
    for clef in el.iterfind("clef"):
        line = _text(clef, "line")
        value = (_text(clef, "sign"), line and int(line), int(_text(clef, "clef-octave-change", 0)))
        yield "clef", int(clef.get("number", "1")), value


def _tie(el, kind: str) -> bool:
    return any(t.get("type") == kind for t in el.iterfind("tie")) or any(
        t.get("type") == kind for t in el.iterfind("notations/tied")
    )


def _note(el, events, last, pos, exact, divisions, where, problems):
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
            note = {
                "step": _text(el, "pitch/step"),
                "alter": round(float(_text(el, "pitch/alter", "0"))),
                "octave": int(_text(el, "pitch/octave")),
                "tie": _tie(el, "start"),
                "tie_stop": _tie(el, "stop"),
                "accidental": _text(el, "accidental"),
            }
    if el.find("chord") is not None and last is not None:
        if note is not None and not hidden:
            last["notes"].append(note)
        last["articulations"] = tuple(sorted(set(last["articulations"]) | set(arts)))
        return last
    typ = _text(el, "type")
    if typ is None or (rest is not None and rest.get("measure") == "yes"):
        dur = Fraction(int(_text(el, "duration", 0)), 4 * divisions)
        if grace:
            problems.append(f"{where}: a grace note without type; its duration is taken as 0")
    elif typ not in TYPES:
        problems.append(f"{where}: note type {typ!r} unknown; its duration is taken from duration")
        dur = Fraction(int(_text(el, "duration", 0)), 4 * divisions)
    else:
        dur = TYPES[typ] * (2 - Fraction(1, 2 ** len(el.findall("dot"))))
        tm = el.find("time-modification")
        if tm is not None and not grace:
            dur = dur * int(_text(tm, "normal-notes")) / int(_text(tm, "actual-notes"))
    here = Fraction(pos, 4 * divisions)
    onset, slack = exact.get(voice, (None, 0))
    # follow the notated values of the voice while the divisions disagree by no more than the
    # writer rounded the notes since the last agreement (their duration elements against their
    # notated values: tuplets of 7 or 9 do not divide the divisions); a disagreement beyond
    # that, such as a lost sixteenth, is real and the divisions win
    if onset is None or abs(onset - here) * 4 * divisions > slack:
        onset, slack = here, 0
    written = int(_text(el, "duration", 0))
    if not grace:
        exact[voice] = (onset + dur, slack + abs(written - dur * 4 * divisions))
    # what is heard: the duration element, where it differs from the notated value by more
    # than a writer rounds (a tick, and a sixteenth of the value: rounded tuplets)
    sound = None
    if not grace and abs(written - dur * 4 * divisions) >= max(1, dur * divisions / 4):
        sound = Fraction(written, 4 * divisions)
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
    return e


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
    """Clef, key and time changes of one bar: equal ones first, then the same change at
    another onset, then another value at the same onset; each pair one difference, each
    change left over one."""

    def show(c):
        return f"{c[1]} {c[3]} @{c[0]}" + (f" staff {c[2]}" if c[1] == "clef" else "")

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


def compare_musicxml(expected, got) -> dict:
    """Compare a found MusicXML (`got`) with the expected one; each a Path (`.mxl`,
    `.musicxml`) or the file's text. See the module docstring for what is normalised and what
    is ignored.

    Returns a report: `notes` and `rests` (expected, got, found, precision, recall, F1),
    `bars` (part-bars expected and got, exact and exact on notes, with shares of the expected;
    and the expected bars with at most one voice, and how many of them are exact),
    `differences` (count per kind), `mismatches` (every difference with part, bar index,
    measure number and staff), `problems` (what either reader could not read) and `ignored`.
    A `got` that cannot be read is scored as empty, with the error in `problems`; an
    `expected` that cannot be read raises."""
    exp = parse(expected)
    try:
        found = parse(got)
    except (ValueError, etree.XMLSyntaxError, OSError, KeyError) as e:
        found = {"parts": [], "problems": [f"cannot read: {type(e).__name__}: {e}"]}
    totals = UnitResult()
    mismatches: list = []
    exact = exact_notes = 0
    single = Counter()  # expected bars with one voice: all, and exact
    n_parts = min(len(exp["parts"]), len(found["parts"]))

    def add(res, p, i, j, bar=True):
        nonlocal exact, exact_notes
        for k in ("notes_expected", "notes_got", "notes_found"):
            setattr(totals, k, getattr(totals, k) + getattr(res, k))
        for k in ("rests_expected", "rests_got", "rests_found"):
            setattr(totals, k, getattr(totals, k) + getattr(res, k))
        part = (exp if p < len(exp["parts"]) else found)["parts"][p]
        number = _bar(exp, p, i)["number"] if i is not None and p < len(exp["parts"]) else None
        for d in res.differences:
            mismatches.append(
                {
                    "kind": d["kind"],
                    "part": p + 1,
                    "part_id": part["id"],
                    "bar": i,
                    "number": number,
                }
                | {"got_bar": j, "staff": d["staff"], "expected": d["expected"], "got": d["got"]}
            )
        if bar and i is not None:
            exact += res.exact
            exact_notes += res.exact_notes

    for i, j in align(_columns(exp, n_parts), _columns(found, n_parts)) if n_parts else []:
        if i is not None and j is not None:
            for p in range(n_parts):
                a, b = _bar(exp, p, i), _bar(found, p, j)
                res = compare_unit(a["events"], b["events"])
                _changes(a["changes"], b["changes"], res)
                add(res, p, i, j)
                if len({(e["staff"], e["voice"]) for e in a["events"]}) <= 1:
                    single["bars"] += 1
                    single["exact"] += res.exact
            continue
        res = UnitResult()  # a whole bar column on one side only: one difference
        side, k = (exp, i) if j is None else (found, j)
        n = sum(len(e["notes"]) for p in range(n_parts) for e in _bar(side, p, k)["events"])
        if j is None:
            single["bars"] += sum(
                len({(e["staff"], e["voice"]) for e in _bar(exp, p, i)["events"]}) <= 1
                for p in range(n_parts)
            )
            res.notes_expected = n
            res.add("missing bar", 1, f"bar {i} ({n} notes)")
        else:
            res.notes_got = n
            res.add("extra bar", 1, "", f"bar {j} ({n} notes)")
        add(res, 0, i, j, bar=False)
    for p in range(n_parts, len(exp["parts"])):
        res = UnitResult()
        res.notes_expected = _count_notes(exp["parts"][p])
        res.add("missing part", 1, exp["parts"][p]["name"] or exp["parts"][p]["id"])
        add(res, p, None, None)
    for p in range(n_parts, len(found["parts"])):
        res = UnitResult()
        res.notes_got = _count_notes(found["parts"][p])
        res.add("extra part", 1, "", found["parts"][p]["name"] or found["parts"][p]["id"])
        add(res, p, None, None)
    bars_exp = sum(len(p["bars"]) for p in exp["parts"])
    return {
        "notes": prf(totals.notes_found, totals.notes_expected, totals.notes_got),
        "rests": prf(totals.rests_found, totals.rests_expected, totals.rests_got),
        "bars": {
            "expected": bars_exp,
            "got": sum(len(p["bars"]) for p in found["parts"]),
            "exact": exact,
            "exact_share": exact / bars_exp if bars_exp else 1.0,
            "exact_notes": exact_notes,
            "exact_notes_share": exact_notes / bars_exp if bars_exp else 1.0,
            "single_voice": single["bars"],
            "single_voice_exact": single["exact"],
        },
        "differences": dict(Counter(m["kind"] for m in mismatches)),
        "mismatches": mismatches,
        "problems": {"expected": exp["problems"], "got": found["problems"]},
        "ignored": IGNORED,
    }


def _columns(score, n_parts):
    n = max((len(p["bars"]) for p in score["parts"][:n_parts]), default=0)
    return [
        [Counter(k for e in _bar(score, p, i)["events"] for k in _key(e)) for p in range(n_parts)]
        for i in range(n)
    ]


def _count_notes(part):
    return sum(len(e["notes"]) for bar in part["bars"] for e in bar["events"])


def _bar(score, p, i):
    bars = score["parts"][p]["bars"]
    return bars[i] if i < len(bars) else _empty()


def _empty():
    return {"number": None, "events": [], "changes": []}


IGNORED = [
    "divisions: times are exact fractions of a whole note",
    "the duration element of a note that has a type, within rounding of its notated value",
    "voice numbers, up to a consistent renaming within each part and bar",
    "hidden notes and rests (print-object no)",
    "rests of a voice that holds no note in the bar, however the silence is written",
    "tie written as tie, tied or both",
    "clef, key and time restated without a change; a change at a bar's end counts at the next",
    "layout and appearance: breaks, positions, stem directions, beams, notehead shapes, sizes,"
    " colours, fonts",
    "tuplet brackets and numbers, grace slashes, cue flags",
    "accidental attributes (cautionary, editorial, parentheses); key mode; time symbol",
    "slurs, dynamics, hairpins, tempo, directions, words, fermatas, ornaments, fingerings,"
    " arpeggios, lyrics",
    "technical marks other than up-bow, down-bow, harmonic, open-string, stopped, snap-pizzicato",
    "barline styles, repeats, endings, multi-bar rest grouping",
    "octave lines as lines (pitch elements are compared as written)",
    "transposition, part names, instruments, credits, metadata, measure numbers",
]
