"""Known changes to a MusicXML file or an events.json, for testing the comparisons.

Two kinds of change. An error (`ERRORS`, `EVENT_ERRORS`) changes one thing, chosen at random
among the places where the change is unambiguous, and says which difference the comparison
must report and how many. A rewrite (`REWRITES`) changes only what `compare_musicxml` must
ignore, so the comparison must report nothing. Each function takes a seeded `random.Random`
and returns a changed copy; an error returns `(copy, {kind: count}, where)` and raises
`NoPlace` when the file has no suitable place.
"""

from __future__ import annotations

import copy
from collections import Counter, defaultdict
from fractions import Fraction

from lxml import etree

STEPS = "CDEFGAB"
SHORTER = {"whole": "half", "half": "quarter", "quarter": "eighth", "eighth": "16th"}


class NoPlace(Exception):
    """The file holds no place where this change is unambiguous."""


# ---- MusicXML ------------------------------------------------------------------------------


def _measures(root):
    """[(part index, bar index, measure element)] in document order."""
    return [
        (p, b, m)
        for p, part in enumerate(root.iter("part"))
        for b, m in enumerate(part.findall("measure"))
    ]


def _plain_notes(root):
    """Visible pitched notes that are neither grace nor cue notes, nor in a chord, with the
    notes of their voice in the bar: [(part, bar, note, voice notes)]."""
    out = []
    for p, b, m in _measures(root):
        notes = m.findall("note")
        voices = defaultdict(list)
        for n in notes:
            if n.find("rest") is None and n.get("print-object") != "no":
                voices[(n.findtext("staff"), n.findtext("voice"))].append(n)
        for k, n in enumerate(notes):
            nxt = notes[k + 1] if k + 1 < len(notes) else None
            if (
                n.find("pitch") is None
                or n.find("chord") is not None
                or (nxt is not None and nxt.find("chord") is not None)
                or n.find("grace") is not None
                or n.find("cue") is not None
                or n.get("print-object") == "no"
            ):
                continue
            out.append((p, b, n, voices[(n.findtext("staff"), n.findtext("voice"))]))
    return out


def _pick(rng, places, avoid=frozenset(), bar=lambda x: x[1]):
    """A random place whose bar (or cell) is not in `avoid`."""
    places = [x for x in places if bar(x) not in avoid]
    if not places:
        raise NoPlace
    return rng.choice(places)


def _where(p, b):
    return {"part": None if p is None else p + 1, "bar": b}


def wrong_pitch(root, rng, avoid=frozenset()):
    """One note moved to the next letter up (C to D, B to C an octave up): `pitch`."""
    root = copy.deepcopy(root)
    p, b, n, _ = _pick(rng, _plain_notes(root), avoid)
    step = n.find("pitch/step")
    k = STEPS.index(step.text.strip())
    step.text = STEPS[(k + 1) % 7]
    if k == 6:
        octave = n.find("pitch/octave")
        octave.text = str(int(octave.text) + 1)
    return root, {"pitch": 1}, _where(p, b)


def wrong_octave(root, rng, avoid=frozenset()):
    """One note an octave higher: `octave`."""
    root = copy.deepcopy(root)
    p, b, n, _ = _pick(rng, _plain_notes(root), avoid)
    octave = n.find("pitch/octave")
    octave.text = str(int(octave.text) + 1)
    return root, {"octave": 1}, _where(p, b)


def wrong_alter(root, rng, avoid=frozenset()):
    """One note a semitone higher, same letter: `alter`."""
    root = copy.deepcopy(root)
    p, b, n, _ = _pick(
        rng, [x for x in _plain_notes(root) if x[2].find("pitch/alter") is None], avoid
    )
    alter = etree.Element("alter")
    alter.text = "1"
    n.find("pitch/step").addnext(alter)
    return root, {"alter": 1}, _where(p, b)


def wrong_duration(root, rng, avoid=frozenset()):
    """One plain note (no dots, no tuplet) written at half its value, followed by a forward of
    the other half so that nothing after it moves: `duration`."""
    root = copy.deepcopy(root)
    places = [
        x
        for x in _plain_notes(root)
        if x[2].findtext("type") in SHORTER
        and x[2].find("dot") is None
        and x[2].find("time-modification") is None
        and int(x[2].findtext("duration")) % 2 == 0
    ]
    p, b, n, _ = _pick(rng, places, avoid)
    half = int(n.findtext("duration")) // 2
    n.find("duration").text = str(half)
    n.find("type").text = SHORTER[n.findtext("type")]
    n.addnext(_forward(half))
    return root, {"duration": 1}, _where(p, b)


def missing_note(root, rng, avoid=frozenset()):
    """One note replaced by a forward of its duration, in a voice that keeps another note in
    the bar: `missing note`."""
    root = copy.deepcopy(root)
    p, b, n, _ = _pick(rng, [x for x in _plain_notes(root) if len(x[3]) > 1], avoid)
    n.addnext(_forward(int(n.findtext("duration"))))
    n.getparent().remove(n)
    return root, {"missing note": 1}, _where(p, b)


def extra_note(root, rng, avoid=frozenset()):
    """A chord note added a fifth above one note: `extra note`."""
    root = copy.deepcopy(root)
    p, b, n, _ = _pick(rng, _plain_notes(root), avoid)
    new = copy.deepcopy(n)
    for tag in ("accidental", "notations", "tie", "lyric"):
        for el in new.findall(tag):
            new.remove(el)
    step = new.find("pitch/step")
    k = STEPS.index(step.text.strip()) + 4
    step.text = STEPS[k % 7]
    if k >= 7:
        octave = new.find("pitch/octave")
        octave.text = str(int(octave.text) + 1)
    new.insert(0, etree.Element("chord"))
    n.addnext(new)
    return root, {"extra note": 1}, _where(p, b)


def lost_tie(root, rng, avoid=frozenset()):
    """The tie start of one tied note removed: `tie`."""
    root = copy.deepcopy(root)
    places = [x for x in _plain_notes(root) if x[2].find("tie[@type='start']") is not None]
    p, b, n, _ = _pick(rng, places, avoid)
    for el in n.findall("tie[@type='start']") + n.findall("notations/tied[@type='start']"):
        el.getparent().remove(el)
    return root, {"tie": 1}, _where(p, b)


def lost_tie_stop(root, rng, avoid=frozenset()):
    """The tie stop of one tied-to note removed, its start left: `tie`."""
    root = copy.deepcopy(root)
    places = [
        (p, b, n)
        for p, b, m in _measures(root)
        for n in m.iterfind("note")
        if n.find("tie[@type='stop']") is not None and n.get("print-object") != "no"
    ]
    p, b, n = _pick(rng, places, avoid)
    for el in n.findall("tie[@type='stop']") + n.findall("notations/tied[@type='stop']"):
        el.getparent().remove(el)
    return root, {"tie": 1}, _where(p, b)


def doubled_final_duration(root, rng, avoid=frozenset()):
    """The duration element (what is heard) of the last note of a bar doubled, its notated
    value kept: `sounding duration`, and the bar lasts longer: `bar length`."""
    root = copy.deepcopy(root)
    places = []
    for p, b, m in _measures(root):
        timed = [el for el in m if el.tag in ("note", "backup", "forward")]
        last = timed[-1] if timed else None
        if (
            last is not None
            and last.tag == "note"
            and last.find("chord") is None
            and last.find("grace") is None
            and last.findtext("type") is not None
            and last.get("print-object") != "no"
            and (last.find("rest") is None or last.find("rest").get("measure") != "yes")
        ):
            places.append((p, b, last))
    p, b, n = _pick(rng, places, avoid)
    n.find("duration").text = str(2 * int(n.findtext("duration")))
    return root, {"sounding duration": 1, "bar length": 1}, _where(p, b)


def swapped_voice(root, rng, avoid=frozenset()):
    """One note moved into another voice of its bar that has a visible note (so that no rest
    of a silent voice comes into play), where its own voice keeps at least two more notes and
    no pitch occurs in two voices: `voice`."""
    root = copy.deepcopy(root)
    places = []
    for p, b, n, voice in _plain_notes(root):
        others = {
            x.findtext("voice")
            for x in n.getparent().iterfind("note")
            if x.find("pitch") is not None and x.get("print-object") != "no"
        } - {None, n.findtext("voice")}
        heads = [x for x in voice if x.find("chord") is None]
        if others and len(heads) >= 3 and not _shared_pitch(n.getparent()):
            places.append((p, b, n, sorted(others)))
    p, b, n, others = _pick(rng, places, avoid)
    n.find("voice").text = others[0]
    return root, {"voice": 1}, _where(p, b)


def _shared_pitch(measure) -> bool:
    """Two voices of the bar hold the same pitch: moving a note between them may be no more
    than a renaming of the voices."""
    voices = defaultdict(set)
    for x in measure.iterfind("note"):
        if x.find("pitch") is not None:
            voices[tuple(x.findtext(f"pitch/{k}") for k in ("step", "alter", "octave"))].add(
                x.findtext("voice")
            )
    return any(len(v) > 1 for v in voices.values())


def missing_bar(root, rng, avoid=frozenset()):
    """One bar without signature changes removed from every part, so every later bar moves
    one place: `missing bar`."""
    root = copy.deepcopy(root)
    b = _pick(rng, _plain_bars(root), avoid, bar=lambda x: x)
    for part in root.iter("part"):
        part.remove(part.findall("measure")[b])
    return root, {"missing bar": 1}, _where(None, b)


def extra_bar(root, rng, avoid=frozenset()):
    """One bar without signature changes written twice in every part: `extra bar`."""
    root = copy.deepcopy(root)
    b = _pick(rng, _plain_bars(root), avoid, bar=lambda x: x)
    for part in root.iter("part"):
        m = part.findall("measure")[b]
        m.addnext(copy.deepcopy(m))
    return root, {"extra bar": 1}, _where(None, b)


def _plain_bars(root):
    """Bars after the first that hold notes in some part and no attributes in any."""
    bars = defaultdict(list)
    for _, b, m in _measures(root):
        bars[b].append(m)
    return [
        b
        for b, ms in bars.items()
        if b > 0
        and not any(m.find("attributes") is not None for m in ms)
        and any(n.find("pitch") is not None for m in ms for n in m.iter("note"))
    ]


def wrong_key(root, rng, avoid=frozenset()):
    """One key signature one fifth sharper, where both the old and the new value change the
    key in force and the next key of the part is neither: `key`."""
    root = copy.deepcopy(root)
    places = []
    for p, part in enumerate(root.iter("part")):
        bars = part.findall("measure")
        keys = [
            (bars.index(f.getparent().getparent().getparent()), f)
            for f in part.iterfind("measure/attributes/key/fifths")
        ]
        values = [int(f.text) for _, f in keys]
        for k, v in enumerate(values):
            before = values[k - 1] if k else None
            after = values[k + 1] if k + 1 < len(values) else None
            if before not in (v, v + 1) and after not in (v, v + 1):
                places.append((p, *keys[k]))
    p, b, fifths = _pick(rng, places, avoid)
    fifths.text = str(int(fifths.text) + 1)
    return root, {"key": 1}, _where(p, b)


ERRORS = {
    "pitch": wrong_pitch,
    "octave": wrong_octave,
    "alter": wrong_alter,
    "duration": wrong_duration,
    "missing note": missing_note,
    "extra note": extra_note,
    "tie": lost_tie,
    "tie stop": lost_tie_stop,
    "sounding duration": doubled_final_duration,
    "voice": swapped_voice,
    "key": wrong_key,
    "missing bar": missing_bar,
    "extra bar": extra_bar,
}


def _forward(duration: int):
    fwd = etree.Element("forward")
    etree.SubElement(fwd, "duration").text = str(duration)
    return fwd


def scale_divisions(root, rng=None, factor: int = 3):
    """The file as a writer at `factor` times the divisions would write it: every note's
    duration its notated value at the new divisions, rounded to a tick only where they cannot
    express it, and backups and forwards reaching the same points as before."""
    from .musicxml import _value  # the reader's notated value of a note

    root = copy.deepcopy(root)
    for part in root.iter("part"):
        divisions = None
        for measure in part.iter("measure"):
            old = new = 0
            where = {0: 0}  # old position -> new position
            for el in measure:
                if el.tag == "attributes" and el.findtext("divisions") is not None:
                    divisions = int(el.findtext("divisions"))
                    el.find("divisions").text = str(divisions * factor)
                elif el.tag in ("backup", "forward") and divisions:
                    d = int(el.findtext("duration")) * (-1 if el.tag == "backup" else 1)
                    target = where.get(old + d, (old + d) * factor)
                    el.find("duration").text = str(abs(target - new))
                    old, new = old + d, target
                elif el.tag == "note" and el.find("duration") is not None and divisions:
                    d = int(el.findtext("duration"))
                    exact = _value(el, divisions, False, "", []) * 4 * divisions * factor
                    written = d * factor if abs(d * factor - exact) >= factor else round(exact)
                    el.find("duration").text = str(written)
                    if el.find("chord") is None:
                        old, new = old + d, new + written
                where.setdefault(old, new)
    return root


def strip_appearance(root, rng=None):
    """Stems, beams, positions, page and system breaks, colours and notehead shapes removed."""
    root = copy.deepcopy(root)
    for el in list(root.iter("stem", "beam", "print", "notehead")):
        el.getparent().remove(el)
    for el in root.iter():
        for a in ("default-x", "default-y", "relative-x", "relative-y", "color", "width"):
            el.attrib.pop(a, None)
    return root


def ties_as_tied(root, rng=None):
    """Every tie written only as a `tied` notation, the sound-only `tie` element removed."""
    root = copy.deepcopy(root)
    for note in root.iter("note"):
        ties = note.findall("tie")
        if not ties:
            continue
        notations = note.find("notations")
        if notations is None:
            notations = etree.SubElement(note, "notations")
        have = {t.get("type") for t in notations.findall("tied")}
        for t in ties:
            if t.get("type") not in have:
                etree.SubElement(notations, "tied", type=t.get("type"))
            note.remove(t)
    return root


def renumber_voices(root, rng=None):
    """Voices 1 and 2 swapped in every part."""
    root = copy.deepcopy(root)
    for v in root.iter("voice"):
        v.text = {"1": "2", "2": "1"}.get(v.text.strip(), v.text)
    return root


def restate_signatures(root, rng=None, every: int = 7):
    """The clef, key and time in force restated at the start of every `every`-th bar, as a
    writer does at system starts."""
    root = copy.deepcopy(root)
    for part in root.iter("part"):
        state = {}
        for b, m in enumerate(part.findall("measure")):
            if b and b % every == 0 and state:
                attrs = m.find("attributes")
                if attrs is None or m.index(attrs) != 0:
                    attrs = etree.Element("attributes")
                    m.insert(0, attrs)
                for tag in ("key", "time", "clef"):
                    if tag in state and attrs.find(tag) is None:
                        attrs.append(copy.deepcopy(state[tag]))
                _order_attributes(attrs)
            for a in m.iter("attributes"):
                for tag in ("key", "time", "clef"):
                    if a.find(tag) is not None:
                        state[tag] = a.find(tag)
    return root


def _order_attributes(attrs):
    order = ["footnote", "level", "divisions", "key", "time", "staves", "part-symbol"]
    order += ["instruments", "clef", "staff-details", "transpose", "directive", "measure-style"]
    attrs[:] = sorted(attrs, key=lambda el: order.index(el.tag) if el.tag in order else 99)


def hidden_rests_to_forward(root, rng=None):
    """Every hidden rest written as a forward of its duration."""
    root = copy.deepcopy(root)
    for n in list(root.iter("note")):
        if (
            n.find("rest") is not None
            and n.get("print-object") == "no"
            and n.find("chord") is None
            and n.find("grace") is None
        ):
            n.addprevious(_forward(int(n.findtext("duration"))))
            n.getparent().remove(n)
    return root


REWRITES = {
    "divisions x3": scale_divisions,
    "appearance stripped": strip_appearance,
    "ties as tied": ties_as_tied,
    "voices renumbered": renumber_voices,
    "signatures restated": restate_signatures,
    "hidden rests as forward": hidden_rests_to_forward,
}


def all_rewrites(root):
    for f in REWRITES.values():
        root = f(root)
    return root


# ---- events.json ---------------------------------------------------------------------------


def _event_places(events, rng, want, avoid):
    places = []
    for c, cell in enumerate(events["cells"]):
        by_voice = Counter(
            e["voice"] for e in cell["events"] if e["kind"] == "note" and e["visible"]
        )
        for k, e in enumerate(cell["events"]):
            if e["visible"] and e["kind"] == "note" and want(e, cell, by_voice):
                places.append((c, k))
    return _pick(rng, places, avoid, bar=lambda x: events["cells"][x[0]]["cell"])


def event_wrong_pitch(events, rng, avoid=frozenset()):
    """One single-note event moved to the next letter up (and its staff position, where it has
    one, one step up): `pitch`."""
    events = copy.deepcopy(events)
    c, k = _event_places(events, rng, lambda e, cell, v: len(e["notes"]) == 1, avoid)
    n = events["cells"][c]["events"][k]["notes"][0]
    i = STEPS.index(n["step"])
    n["step"] = STEPS[(i + 1) % 7]
    n["octave"] += i == 6
    if n.get("position") is not None:  # one line or space up
        n["position"] += 1
    return events, {"pitch": 1}, {"cell": events["cells"][c]["cell"]}


def event_wrong_duration(events, rng, avoid=frozenset()):
    """One single-note event at half its duration: `duration`."""
    events = copy.deepcopy(events)
    c, k = _event_places(events, rng, lambda e, cell, v: len(e["notes"]) == 1, avoid)
    e = events["cells"][c]["events"][k]
    e["duration"] = str(Fraction(e["duration"]) / 2)
    return events, {"duration": 1}, {"cell": events["cells"][c]["cell"]}


def event_missing_note(events, rng, avoid=frozenset()):
    """One single-note event removed from a voice that keeps another note event: `missing
    note`."""
    events = copy.deepcopy(events)
    c, k = _event_places(
        events, rng, lambda e, cell, v: len(e["notes"]) == 1 and v[e["voice"]] > 1, avoid
    )
    del events["cells"][c]["events"][k]
    return events, {"missing note": 1}, {"cell": events["cells"][c]["cell"]}


def event_swapped_voice(events, rng, avoid=frozenset()):
    """One note event moved into another voice of its cell, where its own voice keeps at least
    two more note events: `voice`."""
    events = copy.deepcopy(events)
    c, k = _event_places(events, rng, lambda e, cell, v: len(v) > 1 and v[e["voice"]] >= 3, avoid)
    cell = events["cells"][c]
    e = cell["events"][k]
    voices = sorted({x["voice"] for x in cell["events"] if x["kind"] == "note"} - {e["voice"]})
    e["voice"] = voices[0]
    cell["events"].sort(key=lambda x: (Fraction(x["onset"]), x["voice"], not x["grace"]))
    return events, {"voice": 1}, {"cell": cell["cell"]}


def event_split_chord(events, rng, avoid=frozenset()):
    """The top note of one chord written as an event of its own: `chord`."""
    events = copy.deepcopy(events)
    c, k = _event_places(events, rng, lambda e, cell, v: len(e["notes"]) > 1, avoid)
    e = events["cells"][c]["events"][k]
    top = e["notes"].pop()
    events["cells"][c]["events"].insert(k + 1, {**e, "id": f"{e['id']}x", "notes": [top]})
    return events, {"chord": 1}, {"cell": events["cells"][c]["cell"]}


EVENT_ERRORS = {
    "pitch": event_wrong_pitch,
    "duration": event_wrong_duration,
    "missing note": event_missing_note,
    "voice": event_swapped_voice,
    "chord": event_split_chord,
}
