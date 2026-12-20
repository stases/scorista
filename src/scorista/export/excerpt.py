"""The editor's engraving, audition and review of stitched bars (zero-based, inclusive)."""

import hashlib
import json
import re
from bisect import bisect_right
from fractions import Fraction

from scorista.checks.rhythm import beat_count, beat_number

from .musicxml import TYPES, _Writer, nearest, notated, pieces

# Measured tremolos in playback. Strokes add to the flags of the written value (an unflagged
# note with one stroke repeats in eighths, a quarter with two in sixteenths, an eighth with one
# in sixteenths); a two-note tremolo alternates its notes at that rate over the value each note
# is written with. Strokes for anything faster sound as thirty-seconds, as three on a half or
# whole note (the usual unmeasured sign) do already; at most `TREMOLO_ATTACKS` per tremolo.
TREMOLO_FASTEST = Fraction(1, 32)
TREMOLO_ATTACKS = 64


def excerpt(score, part, first, last):
    """Return one part's MusicXML and one source id per emitted note, including rests.

    A rest uses its event id. A duration split by the writer repeats the source
    id in the order list; each fragment still has a distinct XML id.
    """
    if not any(p["id"] == part for p in score["parts"]):
        raise KeyError(part)
    if not 0 <= first <= last < len(score["bars"]):
        raise ValueError("The excerpt is outside the score")
    writer = _Writer(score, (part, first, last))
    return writer.write(), writer.order


def _measure(score, part, bar):
    if hasattr(score, "_measures"):
        return score._measures[part, bar]
    return next(m for m in score["measures"] if m["part"] == part and m["bar"] == bar)


def next_change(score, part, bar, staff):
    """Next bar with each sign printed on this staff, using the stitched page evidence."""
    result = {}
    for kind in ("clef", "key", "time"):
        bars = score._printed_changes.get((part, staff, kind), ())
        i = bisect_right(bars, bar)
        result[kind] = bars[i] if i < len(bars) else None
    return result


def digest(score, part, bar, staff):
    """Fingerprint the musical content independently of regenerated event and note ids."""
    incoming = getattr(score, "_incoming", None)
    if incoming is None:
        incoming = {
            n.get("tie_to") for m in score["measures"] for e in m["events"] for n in e["notes"]
        }
    events = []
    for e in _measure(score, part, bar)["events"]:
        if e.get("staff", 1) != staff:
            continue
        pitches = sorted(
            (
                n["step"],
                n["alter"],
                n["octave"],
                n["tie"],
                n["id"] in incoming,
                n.get("tie_to") == "unresolved",
            )
            for n in e["notes"]
        )
        onset, duration = str(Fraction(e["onset"])), str(Fraction(e["duration"]))
        row = [e["voice"], onset, duration, e["grace"], pitches]
        # Marks that change what is played or held. An unmarked event keeps its earlier form,
        # so the reviews of bars without them stay valid.
        marked = {}
        if e.get("tremolo"):
            marked["tremolo"] = [e["tremolo"].get("type"), e["tremolo"].get("strokes")]
        if "fermata" in (e.get("notations") or ()):
            marked["fermata"] = True
        if marked:
            row.append(marked)
        events.append(row)
    data = json.dumps(events, separators=(",", ":"), allow_nan=False).encode()
    return hashlib.sha256(data).hexdigest()


def _meter(score, part, bar, staff):
    if hasattr(score, "_meters"):
        return score._meters[part, bar, staff]
    # A serialized score lacks evidence for the assumed 4/4.
    if any(f["kind"] == "time" and "assumed" in f["detail"] for f in score.get("flags", ())):
        return None, "unknown"
    signs = [
        (m["bar"], Fraction(c["onset"]), c["value"])
        for m in score["measures"]
        if m["part"] == part and m["bar"] <= bar
        for c in m["changes"]
        if c["kind"] == "time" and c.get("staff", staff) == staff
    ]
    if not signs:
        return None, "unknown"
    at, _, value = max(signs, key=lambda s: s[:2])
    return value, "printed" if at == bar else "carried"


def bar_duration(score, part, bar, staff):
    """The beat count and its review reason, both from the effective staff meter."""
    events = _measure(score, part, bar)["events"]
    total = max(
        (
            Fraction(e["onset"]) + Fraction(e["duration"])
            for e in events
            if not e["grace"] and e.get("staff", 1) == staff
        ),
        default=Fraction(0),
    )
    meter, source = _meter(score, part, bar, staff)
    expected = reason = None
    if meter is None:
        quarters = total * 4
        noun = "beat" if quarters == 1 else "beats"
        words = f"{beat_number(quarters)} quarter {noun}. The app found no time signature."
    else:
        beats, denominator = meter["beats"], meter["beat_type"]
        expected = Fraction(beats, denominator)
        unit = Fraction(3 if beats > 3 and beats % 3 == 0 else 1, denominator)
        count = f"{beat_number(total / unit)} of {beat_count(expected, unit)}"
        diff = abs(expected - total)
        if diff:
            value = {
                Fraction(1, 2): "a half note",
                Fraction(1, 4): "a quarter note",
                Fraction(1, 8): "an eighth note",
                Fraction(1, 16): "a sixteenth note",
            }.get(diff, beat_count(diff, unit))
            if diff < unit and value.endswith(" beats"):
                value = f"{beat_number(diff / unit)} of a beat"
            if diff / unit == Fraction(3, 4):
                value = "three quarters of a beat"
            reason = f"This bar is {value} {'short' if total < expected else 'too long'}."
            words = f"{count} · {reason}"
        else:
            words = f"Fits the bar · {count}"
    return dict(
        total=str(total),
        expected=str(expected) if expected is not None else None,
        meter=meter,
        source=source,
        words=words,
    ), reason


def duration_words(score, part, bar, staff):
    return bar_duration(score, part, bar, staff)[0]


# Metronome marks in text.json can contain Unicode notes or SMuFL metNote glyphs.
TEMPO_UNIT = {
    "half": 2,
    "𝅗𝅥": 2,
    "\ueca3": 2,
    "quarter": 1,
    "q": 1,
    "♩": 1,
    "𝅘𝅥": 1,
    "\ueca5": 1,
    "eighth": 0.5,
    "♪": 0.5,
    "𝅘𝅥𝅮": 0.5,
    "\ueca7": 0.5,
}
METRONOME = re.compile(
    "(" + "|".join(TEMPO_UNIT) + r")\s*(\.|·|\uecb7)?\s*=\s*(\d+(?:\.\d+)?)", re.I
)


def _tempo(score, first):
    tempo, place = 84, None
    for m in score["measures"]:
        if m["bar"] > first:
            continue
        for d in m.get("directions", ()):
            at = m["bar"], Fraction(d["onset"])
            if d["kind"] != "tempo" or at > (first, 0) or (place and at < place):
                continue
            text = d["text"].strip()
            match = METRONOME.search(text)
            if match:
                value = float(match[3]) * TEMPO_UNIT[match[1].lower()] * (1.5 if match[2] else 1)
            elif re.fullmatch(r"\d+(?:\.\d+)?(?:\s*bpm)?", text, re.I):
                value = float(re.match(r"[\d.]+", text)[0])
            else:
                continue
            if value > 0:
                tempo, place = value, at
    return tempo, "printed" if place is not None else "assumed"


def _repeats(value, strokes, step):
    """Attacks of a measured tremolo over `value`, the written value of its note (of each note
    of a two-note tremolo, whose two notes together sound for that value), a multiple of
    `step`; None when the strokes do not divide the value evenly."""
    form = notated(value)
    if form is None or not isinstance(strokes, int) or strokes < 1:
        return None
    name, _, tuplet = form
    flags = max(0, (1 / dict(TYPES)[name]).numerator.bit_length() - 3)
    unit = Fraction(1, 2 ** min(2 + flags + strokes, 12))
    if tuplet:
        unit *= Fraction(tuplet[1], tuplet[0])
    if unit < TREMOLO_FASTEST:
        return max(min(int(value / TREMOLO_FASTEST), TREMOLO_ATTACKS) // step * step, step)
    count = value / unit
    if count.denominator != 1 or count % step or count > TREMOLO_ATTACKS:
        return None
    return int(count)


def _tremolos(writer, events):
    """Per-event attacks, using exactly the signs that MusicXML will show."""
    plans = {}
    for e in events:
        sign = writer.tremolos.get(id(e))
        if not sign or sign[0] == "stop" or e["grace"] or not e["notes"]:
            continue
        duration = Fraction(e["duration"])
        strokes = sign[1]
        heads = [e]
        if sign[0] == "start":
            heads.append(writer.partners[id(e)])
        count = _repeats(len(heads) * duration, strokes, len(heads))
        if count is None:
            continue
        size = len(heads) * duration / count
        plans[id(e)] = [(k * size, size, heads[k % len(heads)]) for k in range(count)]
        if len(heads) == 2:
            plans[id(heads[1])] = []
    return plans


def play(score, parts, first, last):
    """Audition the selected bars once. Incoming ties attack at the clip boundary.

    A measured tremolo repeats its note or chord, or alternates the two of a two-note
    tremolo, within the time the notes take; a tie joins only the attack at its end.
    A fermata adds no time.
    """
    if not 0 <= first <= last < len(score["bars"]):
        raise ValueError("The playback range is outside the score")
    if parts == "all":
        parts = [p["id"] for p in score["parts"]]
    elif isinstance(parts, str):
        parts = [parts]
    selected = set(parts)
    writer = _Writer(score)
    notes, sustaining = [], {}
    length = Fraction(0)

    def attack(pid, bar, e, n, start, stop, tied_in, tied_out):
        midi = (writer.octave(pid, bar, e, n) + 1) * 12 + n["alter"]
        midi += (0, 2, 4, 5, 7, 9, 11)["CDEFGAB".index(n["step"])]
        item = sustaining.pop(n["id"], None)
        if not tied_in or item is None or item["midi"] != midi:
            item = dict(part=pid, midi=midi, start=start, key=n["id"])
            notes.append(item)
        item["duration"] = stop - item["start"]
        target = writer.tie_to.get(n["id"])
        if tied_out and target in writer.notes:
            sustaining[target] = item

    for bar in range(first, last + 1):
        end = Fraction(0)
        for part in score["parts"]:
            pid = part["id"]
            m = writer.measures.get((pid, bar))
            if not m or not m["events"]:
                t = writer.time_at[pid, bar]
                end = max(end, Fraction(t["beats"], t["beat_type"]) if t else Fraction(1))
                continue
            plans = _tremolos(writer, m["events"]) if pid in selected else {}
            for e in m["events"]:
                if e["grace"]:
                    continue
                onset, duration = Fraction(e["onset"]), Fraction(e["duration"])
                if duration <= 0:
                    continue
                if pieces(duration) is None:
                    duration = nearest(duration)
                end = max(end, onset + duration)
                if pid not in selected:
                    continue
                strikes = plans.get(id(e), [(Fraction(0), duration, e)])
                if not strikes:
                    continue
                whole = strikes[-1][0] + strikes[-1][1]
                for offset, size, sounded in strikes:
                    start = length + onset + offset
                    for n in sounded["notes"]:
                        tied_in, tied_out = offset == 0, offset + size == whole
                        attack(pid, bar, sounded, n, start, start + size, tied_in, tied_out)
        length += end
    notes.sort(key=lambda item: item["start"])
    for item in notes:
        item["start"], item["duration"] = str(item["start"]), str(item["duration"])
    tempo, source = _tempo(score, first)
    return dict(tempo=tempo, tempo_source=source, notes=notes, length=str(length))
