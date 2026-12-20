"""Translate page and score findings for the editor. Stage files keep their evidence."""

import re
from fractions import Fraction

from scorista.checks.rhythm import beat_count

EMPTY = "This bar has no notes or rests."
TIE = "A tie from this note ends at no note."
MISSING_HEAD = "Check for a missing notehead at the end of this stem."
MARK_TEXT = {
    ("no_head", MISSING_HEAD): "A stem has no notehead.",
    ("unused_note_mark", MISSING_HEAD): "A stem has no notehead.",
    ("unused_note_mark", "Check which note this stem belongs to."): "A stem belongs to no note.",
    ("no_stem", "This notehead needs a stem. Check the note value."): "A notehead has no stem.",
    (
        "unused_note_mark",
        "Check which note this accidental belongs to.",
    ): "An accidental belongs to no note.",
}
NUMBER = r"[\d½⅓⅔¼¾⅛⅜⅝⅞]+(?: \d+/\d+|/\d+)?"
BEATS = rf"{NUMBER} (?:quarter-note )?beats?"
BAR_LENGTH = re.compile(rf"This bar lasts {BEATS}\. Expected {BEATS}\.")
VOICE_LENGTH = re.compile(rf"Voice \d+ lasts {BEATS}\. The printed rhythm gives {BEATS}\.")
ONSET = re.compile(
    rf"(?:This|Counting in quarter notes, this) note starts on beat ({NUMBER})\. "
    rf"Other staves place it on beat ({NUMBER})\."
)


def unique_reasons(reasons):
    """Keep reading order and all selectable marks when two lines say the same thing."""
    lines = {}
    for reason in reasons:
        text = reason["text"]
        if text in lines:
            first = lines[text]
            first["marks"] = list(dict.fromkeys([*first["marks"], *reason["marks"]]))
        else:
            lines[text] = dict(reason)
    return list(lines.values())


def page_rhythm(duration, entry, flags):
    """Keep the page check when the score has no meter to supersede it.

    The page reader can infer a likely length from parallel staves or the usual
    bar on the page. It is evidence for review only. Never assign a time
    signature, rewrite music or offer a correction from this estimate alone.
    """
    if duration["expected"] is not None or not entry.get("length"):
        return None
    if not any(f["kind"] == "bar_duration" and BAR_LENGTH.fullmatch(f["text"]) for f in flags):
        return None
    estimate = Fraction(entry["length"])
    if estimate > 0 and estimate != Fraction(duration["total"]):
        return f"The rhythm on this page suggests {beat_count(estimate, None)} here."
    return None


def cell_reasons(events, flags, length_reason, ties, score_reasons):
    if not events:
        return [dict(kind="empty", text=EMPTY, marks=[])]
    multiple_voices = len({e["voice"] for e in events}) > 1
    reasons = []
    for flag in flags:
        kind, text = flag["kind"], flag["text"]
        if kind == "bar_duration":
            if BAR_LENGTH.fullmatch(text) or (not multiple_voices and VOICE_LENGTH.fullmatch(text)):
                continue
        if kind == "staff_onset" and (match := ONSET.fullmatch(text)):
            text = (
                f"This note starts on beat {match[1]}. The other staves have it on beat {match[2]}."
            )
        reasons.append(dict(kind=kind, text=MARK_TEXT.get((kind, text), text), marks=flag["marks"]))
    if length_reason:
        reasons.append(dict(kind="bar_duration", text=length_reason, marks=[]))
    return unique_reasons([*reasons, *ties, *score_reasons])


def score_reason(flag):
    """Strip internal references from the stitcher's known messages only."""
    kind, text = flag["kind"], flag["detail"]
    if kind == "tie" and re.fullmatch(r"note \S+ is tied to nothing found", text):
        # The stitched note supplies the cell and notehead of an unresolved tie.
        return None
    for pattern, words in SCORE_TEXT.get(kind, ()):
        if match := re.fullmatch(pattern, text):
            text = match.expand(words)
            break
    return dict(kind=kind, text=text, marks=[])


SCORE_TEXT = {
    "tremolo": (
        (
            r".*",
            "Check the tremolo. The notes do not form a playable pair, so the strokes are omitted.",
        ),
    ),
    "transposition": (
        (
            r"1 parts have no instrument name read; .+",
            "One instrument name is missing. Check the written pitch and transposition.",
        ),
        (
            r"(\d+) parts have no instrument name read; .+",
            r"\1 instrument names are missing. Check the written pitch and transposition.",
        ),
        (
            r"'(.+)' may be a transposing instrument; .+",
            r"Check the transposition for \1. Playback uses the written pitch.",
        ),
    ),
    "tie": (
        (
            r"note \S+: a curve near the line between tie and slur, taken as a (tie|slur)",
            r"The curve at this note could be a tie or a slur. The app read it as a \1.",
        ),
        (
            r"a tie from note \S+ does not join two notes of one step one after the other; "
            r"kept as a slur",
            "The tie does not join consecutive notes of the same pitch. The app read it as a slur.",
        ),
        (
            r"note \S+ prints an accidental that differs from the note tied to it; "
            r"taken as a slur",
            "The tied notes have different accidentals. The app read the tie as a slur.",
        ),
        (
            r"page \d+ staff \S+: a tie across the system break has several plausible "
            r"continuations; took the first",
            "A tie could end at several notes on the next system. The app chose the first.",
        ),
        (
            r"page \d+: curve \S+ could tie (.+) of the chord; took the nearer",
            r"A tie could end at \1 in this chord. The app chose the nearer note.",
        ),
    ),
    "parts": (
        (
            r"page (\d+) system \S+: \d+ of \d+ staves; .+; read as .+",
            r"On page \1, the app could not match the staves to the parts with certainty.",
        ),
        (
            r"page (\d+) system \S+: parts out of order",
            r"The parts on page \1 appear in a different order.",
        ),
        (
            r"page (\d+) system \S+: its \d+ staves repeat the clefs of \d+ staves \d+ times; "
            r"it may be (\d+) systems read as one, and its staves are read as \d+ parts",
            r"On page \1, the clefs repeat. The app may have read \2 systems as one.",
        ),
        (
            r"page (\d+) system \S+: a brace over (\d+) staves \(an organ\?\) "
            r"is read as one part per staff",
            r"On page \1, a brace spans \2 staves. The app read each staff as a separate part.",
        ),
    ),
    "hidden staves": (
        (
            r"page (\d+) system \S+: (\d+) of (\d+) staves, read as .+ by their "
            r"(?:names and clefs|staff signs and order); .+ filled with rests "
            r"\(resting, or a staff the page reader missed\)",
            r"On page \1, the app found \2 of \3 staves. It filled the missing staves with rests.",
        ),
    ),
}
