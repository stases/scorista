"""An independent check of written events against the source MusicXML.

    python -m scorista.eval.musicxml_events SET_FOLDER [--json OUT]

A second implementation of what the generator must write into events.json and score.json,
read straight from the score's MusicXML (`.mxl`) with no code of `scorista.generator`: per part
and bar, every note, chord and rest (hidden ones included, as invisible events), with its
onset and duration from the notated type, dots and tuplet ratio, its written pitch (sounding
pitch moved back by the octave lines in force), its tie starts, and its articulations by their
MusicXML names, printed or not. Each variant's score.json is compared with it, bar by bar, and
every difference is counted by class with examples.

Bars are compared by their running index: one MusicXML measure is one bar, and the bars of a
multi-bar rest are separate bars in both.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import zipfile
from collections import Counter, defaultdict
from fractions import Fraction
from pathlib import Path

from lxml import etree

TYPES = {
    "maxima": Fraction(8),
    "long": Fraction(4),
    "breve": Fraction(2),
    "whole": Fraction(1),
    "half": Fraction(1, 2),
    "quarter": Fraction(1, 4),
    "eighth": Fraction(1, 8),
    "16th": Fraction(1, 16),
    "32nd": Fraction(1, 32),
    "64th": Fraction(1, 64),
    "128th": Fraction(1, 128),
}
TECHNICAL = ("up-bow", "down-bow", "harmonic", "open-string", "stopped", "snap-pizzicato")
STEPS = "CDEFGAB"
SPLITS = Path(__file__).parents[3] / "splits" / "quartets.tsv"


def read_mxl(path: Path):
    path = Path(path)
    if path.suffix == ".mxl":
        with zipfile.ZipFile(path) as z:
            name = re.search(r'full-path="([^"]+)"', z.read("META-INF/container.xml").decode())[1]
            data = z.read(name)
    else:
        data = path.read_bytes()
    return etree.fromstring(data, etree.XMLParser(resolve_entities=False, no_network=True))


def _text(el, path, default=None):
    v = el.findtext(path)
    return default if v is None else v.strip()


def source_events(root) -> dict:
    """(part index, bar index) -> list of events (dicts) of a score-partwise MusicXML."""
    out = {}
    part_ids = [sp.get("id") for sp in root.iter("score-part")]
    for p_index, pid in enumerate(part_ids):
        part = next(p for p in root.iter("part") if p.get("id") == pid)
        divisions, bar_len = 1, Fraction(1)
        shifts = []  # (start (bar, pos), end (bar, pos) or None, octaves to add to sounding)
        bars = []
        for b_index, measure in enumerate(part.findall("measure")):
            pos = 0  # divisions from the bar's start
            exact: dict = {}  # voice -> exact onset of its next note
            events, last = [], None
            for el in measure:
                tag = el.tag
                if tag == "attributes":
                    divisions = int(_text(el, "divisions", divisions))
                    t = el.find("time")
                    if t is not None and t.findtext("beats") is not None:
                        beats = sum(int(x) for x in t.findtext("beats").split("+"))
                        bar_len = Fraction(beats, int(t.findtext("beat-type")))
                elif tag == "backup":
                    pos -= int(_text(el, "duration"))
                elif tag == "forward":
                    pos += int(_text(el, "duration"))
                elif tag == "direction":
                    for o in el.iter("octave-shift"):
                        here = (b_index, pos + int(_text(el, "offset", 0)))
                        if o.get("type") == "stop":
                            for s in shifts:
                                if s[1] is None and s[3] == o.get("number", "1"):
                                    s[1] = here
                        else:
                            size = int(o.get("size", "8")) // 7  # 8 -> 1 octave, 15 -> 2
                            sign = -1 if o.get("type") == "down" else 1
                            shifts.append([here, None, sign * size, o.get("number", "1")])
                elif tag == "note":
                    last = _note(el, events, last, pos, exact, divisions, bar_len, b_index, shifts)
                    if el.find("chord") is None and el.find("grace") is None:
                        pos += int(_text(el, "duration", 0))
            bars.append(events)
        for b_index, events in enumerate(bars):
            for e in events:
                e["notes"].sort(key=lambda n: (n[2], STEPS.index(n[0]), n[1]))
                e["notes"] = [tuple(n) for n in e["notes"]]
            out[(p_index, b_index)] = events
    return out


def _note(el, events, last, pos, exact, divisions, bar_len, b_index, shifts):
    voice = _text(el, "voice", "1")
    grace = el.find("grace") is not None
    rest = el.find("rest")
    visible = el.get("print-object") != "no"
    arts = [a.tag for a in el.iterfind("notations/articulations/*")]
    arts += [a.tag for a in el.iterfind("notations/technical/*") if a.tag in TECHNICAL]
    tie = any(t.get("type") == "start" for t in el.iterfind("tie")) or any(
        t.get("type") == "start" for t in el.iterfind("notations/tied")
    )
    pitch = None
    if rest is None and el.find("pitch") is not None:
        step = _text(el, "pitch/step")
        alter = round(float(_text(el, "pitch/alter", "0")))
        octave = int(_text(el, "pitch/octave"))
        for start, end, octaves, _ in shifts:
            if start <= (b_index, pos) and (end is None or (b_index, pos) < end):
                octave += octaves  # an 8va line ("down") prints an octave below the sound
        pitch = [step, alter, octave, tie]
    if el.find("chord") is not None and last is not None:
        if pitch is not None:
            last["notes"].append(pitch)
        last["visible"] = last["visible"] or visible
        last["articulations"] += [a for a in arts if a not in last["articulations"]]
        return last
    typ = _text(el, "type")
    if rest is not None and (rest.get("measure") == "yes" or typ is None):
        dur = bar_len
    elif typ not in TYPES:  # no type (allowed by MusicXML) or an unknown one: what is heard
        dur = Fraction(int(_text(el, "duration", 0)), 4 * divisions)
    else:
        dur = TYPES[typ] * (2 - Fraction(1, 2 ** len(el.findall("dot"))))
        tm = el.find("time-modification")
        if tm is not None and not grace:
            dur = dur * int(_text(tm, "normal-notes")) / int(_text(tm, "actual-notes"))
    here = Fraction(pos, 4 * divisions)
    onset, steps = exact.get(voice, (None, 0))
    # follow the divisions where they disagree by more than the rounding of the notes since
    # the last agreement (a tick each: tuplets of 7 or 9 do not divide the divisions)
    if onset is None or abs(onset - here) * 4 * divisions > max(1, steps):
        onset, steps = here, 0
    if not grace:
        exact[voice] = (onset + dur, steps + 1)
    event = {
        "onset": onset,
        "duration": dur,
        "kind": "rest" if pitch is None else "note",
        "voice": voice,
        "grace": grace,
        "visible": visible,
        "notes": [] if pitch is None else [pitch],
        "articulations": arts,
    }
    events.append(event)
    return event


def stage_events(score: dict) -> dict:
    parts = [p["id"] for p in score["parts"]]
    out = defaultdict(list)
    for m in score["measures"]:
        for e in m["events"]:
            out[(parts.index(m["part"]), m["bar"])].append(
                {
                    "onset": Fraction(e["onset"]),
                    "duration": Fraction(e["duration"]),
                    "kind": e["kind"],
                    "voice": str(e["voice"]),
                    "grace": e["grace"],
                    "visible": e["visible"],
                    "notes": [(n["step"], n["alter"], n["octave"], n["tie"]) for n in e["notes"]],
                    "articulations": list(e["articulations"]),
                }
            )
    return out


FIELDS = ("onset", "duration", "kind", "grace", "visible", "articulations")


def _pitches(e):
    return tuple(sorted((n[0], n[2]) for n in e["notes"]))


def compare(src: dict, got: dict, where: str, counts: Counter, examples: dict) -> None:
    """Pair the events of every bar and count each difference by class."""

    def note(cls, detail):
        counts[cls] += 1
        if len(examples.setdefault(cls, [])) < 5:
            examples[cls].append(f"{where} {detail}")

    for key in sorted(set(src) | set(got)):
        a, b = list(src.get(key, [])), list(got.get(key, []))
        label = f"part {key[0] + 1} bar {key[1]}"
        counts["events compared"] += len(a)
        # exact matches first, then by onset and kind, then by pitch letters and octaves
        for match in (
            lambda x, y: x == {**y, "voice": x["voice"]},
            lambda x, y: (
                (x["onset"], x["kind"], x["grace"]) == (y["onset"], y["kind"], y["grace"])
                and (x["kind"] == "rest" or {n[0] for n in x["notes"]} & {n[0] for n in y["notes"]})
            ),
            lambda x, y: x["kind"] == y["kind"] == "note" and _pitches(x) == _pitches(y),
        ):
            for x in list(a):
                y = next((y for y in b if match(x, y)), None)
                if y is None:
                    continue
                a.remove(x)
                b.remove(y)
                _diff(x, y, label, note)
        for x in a:
            what = "hidden rest" if x["kind"] == "rest" and not x["visible"] else x["kind"]
            note(f"missing {what}", f"{label} {_show(x)}")
        for y in b:
            note(f"extra {y['kind']}", f"{label} {_show(y)}")


def _diff(x, y, label, note):
    for f in FIELDS:
        if x[f] != y[f]:
            note(f"wrong {f}", f"{label} {_show(x)} -> {f} {y[f]}")
    xs, ys = x["notes"], y["notes"]
    if xs == ys:
        return
    if len(xs) != len(ys):
        note("wrong chord notes", f"{label} {_show(x)} -> {ys}")
        return
    for (s, a, o, t), (s2, a2, o2, t2) in zip(xs, ys, strict=True):
        if s != s2:
            note("wrong step", f"{label} {_show(x)} -> {ys}")
        elif o != o2:
            note("wrong octave", f"{label} {_show(x)} -> {ys}")
        elif a != a2:
            note("wrong alter", f"{label} {_show(x)} -> {ys}")
        elif t != t2:
            note("wrong tie", f"{label} {_show(x)} -> {ys}")


def _show(e) -> str:
    return (
        f"v{e['voice']} @{e['onset']} {e['kind']} {e['duration']}"
        f"{' grace' if e['grace'] else ''}{'' if e['visible'] else ' hidden'} {e['notes']}"
    )


def score_paths(split_file: Path = SPLITS) -> dict:
    out = {}
    for line in split_file.read_text(encoding="utf-8").splitlines()[1:]:
        cols = line.split("\t")
        out[cols[0]] = cols[3]
    return out


def check_set(set_dir: Path, corpus: Path) -> dict:
    paths = score_paths()
    counts, examples, per_score = Counter(), {}, {}
    for score_json in sorted(Path(set_dir).glob("*/*/score.json")):
        sid = score_json.parents[1].name
        src = source_events(read_mxl(corpus / paths[sid] / f"{sid}.mxl"))
        got = stage_events(json.loads(score_json.read_text()))
        c = Counter()
        compare(src, got, f"{sid}/{score_json.parent.name}", c, examples)
        if len(src) != len(got):
            c["bars differ in number"] += 1
        per_score[f"{sid}/{score_json.parent.name}"] = dict(c)
        counts.update(c)
    return {"total": dict(counts), "examples": examples, "scores": per_score}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("set", type=Path, help="a rendered set: <set>/<score id>/<variant>/")
    ap.add_argument("--corpus", type=Path, help="the quartet scores folder")
    ap.add_argument("--json", type=Path)
    args = ap.parse_args(argv)
    import os

    corpus = args.corpus or Path(os.environ["SCORISTA_DATA"]) / "openscore/StringQuartets/scores"
    result = check_set(args.set, corpus)
    print(json.dumps(result["total"], indent=1))
    for cls, ex in sorted(result["examples"].items()):
        print(cls, *ex[:3], sep="\n  ")
    if args.json:
        args.json.write_text(json.dumps(result, indent=1, default=str) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
