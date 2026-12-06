"""A closed vocabulary for printed instrument labels. Preserve the spelling on the page."""

import re
from collections import Counter
from fractions import Fraction
from typing import NamedTuple

LABEL_MODEL = "latin_PP-OCRv5_mobile_rec"
LABEL_VERSION = "614ffc2d6d39.3"  # weight digest prefix and reading rule revision
# Revision 3 expands the vocabulary. Accepted revision 2 crops still have valid geometry.
READABLE_LABEL_VERSIONS = {"614ffc2d6d39.2", LABEL_VERSION}

# Ambiguous initials such as V. (voice or violin) do not identify an instrument.
# Common abbreviations cross language boundaries. The remaining aliases are indexed
# by the language of the printed name. A shared cello/bass line has its own identity.
LANGUAGES = {
    "common": {
        "violin": "vln vn vl",
        "viola": "vla va",
        "cello": "vc vlc",
        "contrabass": "cb db",
        "flute": "fl",
        "piccolo": "picc",
        "oboe": "ob",
        "clarinet": "clar cl klar",
        "bassoon": "bsn fg fag",
        "contrabassoon": "cfg cbsn",
        "horn": "hn",
        "trumpet": "tpt",
        "trombone": "trb tbn",
        "timpani": "timp",
        "piano": "pno pf",
    },
    "en": {
        "violin": "violin",
        "viola": "viola",
        "cello": "cello",
        "contrabass": "contrabass",
        "flute": "flute",
        "piccolo": "piccolo",
        "oboe": "oboe",
        "clarinet": "clarinet",
        "bassoon": "bassoon",
        "contrabassoon": "contrabassoon",
        "horn": "horn",
        "trumpet": "trumpet",
        "trombone": "trombone",
        "timpani": "timpani",
        "piano": "piano",
        "harp": "harp",
        "voice": "voice",
        "soprano": "soprano",
        "tenor": "tenor",
        "baritone": "baritone",
    },
    "de": {
        "violin": "violine",
        "viola": "bratsche",
        "cello": "violoncell",
        "contrabass": "kontrabass",
        "flute": "flöte",
        "clarinet": "klarinette",
        "bassoon": "fagott",
        "contrabassoon": "kontrafagott",
        "trumpet": "trompete",
        "trombone": "posaune",
        "timpani": "pauken",
        "piano": "klavier",
        "harp": "harfe",
        "voice": "gesang singstimme",
        "soprano": "sopran",
        "baritone": "bariton",
    },
    "fr": {
        "violin": "violon",
        "cello": "violoncelle",
        "contrabass": "contrebasse",
        "flute": "flûte",
        "oboe": "hautbois",
        "clarinet": "clarinette",
        "bassoon": "basson",
        "contrabassoon": "contrebasson",
        "horn": "cor",
        "trumpet": "trompette",
        "timpani": "timbales",
        "harp": "harpe",
        "voice": "voix",
        "tenor": "ténor",
        "baritone": "baryton",
    },
    "it": {
        "violin": "violino violini",
        "cello": "violoncello",
        "contrabass": "contrabbasso contrabasso",
        "flute": "flauto flauti",
        "piccolo": "ottavino",
        "clarinet": "clarinetto clarinetti",
        "bassoon": "fagotto fagotti",
        "contrabassoon": "controfagotto",
        "horn": "corno corni",
        "trumpet": "tromba trombe",
        "piano": "pianoforte",
        "harp": "arpa",
        "voice": "voce",
        "tenor": "tenore",
        "baritone": "baritono",
    },
}
FAMILY = {
    alias: family
    for table in LANGUAGES.values()
    for family, words in table.items()
    for alias in words.split()
}
ALIASES = {
    family: " ".join(alias for alias, f in FAMILY.items() if f == family)
    for family in sorted(set(FAMILY.values()))
}
NUMBER = {"i": 1, "ii": 2, "iii": 3, "iv": 4, "1": 1, "2": 2, "3": 3, "4": 4}
PITCH = r"(?:[a-h](?:♭|b| flat)?|es|as|si bémol|la)"
LABEL = re.compile(
    rf"(?:(?P<prefix>{PITCH}) )?(?P<base>[^\W\d_]+)\.?"
    rf"(?: (?:in|en) (?P<suffix>{PITCH}))?(?:\s*(?P<number>[1-4]|iv|iii|ii|i))?\.?",
)


class Instrument(NamedTuple):
    family: str
    number: int | None
    key: str | None

    def identity(self):
        # German B and B-flat can label the same row. The original spelling remains
        # available to the playback decision, which never infers an interval from bare B.
        return (self.family, self.number, "bb" if self.key == "b" else self.key)

    def agrees_with(self, other):
        return all(
            a is None or b is None or a == b
            for a, b in zip(self.identity(), other.identity(), strict=True)
        )


def instrument(text: str | None) -> Instrument | None:
    if not text:
        return None
    text = " ".join(text.casefold().split())
    # "a 2" means two players in unison, never player number two.
    text = re.sub(r"(?<! in)(?<! en)\s+[aà]\s*2\.?$", "", text)
    if re.fullmatch(r"vc\.? e cb\.?", text):
        return Instrument("cello+bass", None, None)
    text = re.sub(r"^double bass\b", "contrabass", text)
    text = re.sub(rf" \(({PITCH})\)", r" in \1", text)
    match = LABEL.fullmatch(text)
    if not match or (family := FAMILY.get(match["base"])) is None:
        return None
    prefix, suffix = match["prefix"], match["suffix"]
    key = prefix or suffix
    if key and (family not in ("clarinet", "horn", "trumpet") or (prefix and suffix)):
        return None
    key = {
        "la": "a",
        "b♭": "bb",
        "b flat": "bb",
        "e♭": "eb",
        "e flat": "eb",
        "es": "eb",
        "si bémol": "bb",
    }.get(key, key)
    return Instrument(family, NUMBER.get(match["number"]), key)


def confirmed_transpositions(score):
    """Written-to-sounding intervals corroborated by the score's concert-pitch parts."""
    labels = {p["id"]: instrument(p["name"]) for p in score["parts"] if p.get("staves", 1) == 1}
    if any(f["kind"] in ("parts", "layout") for f in score.get("flags", [])):
        return {}
    # Diatonic steps, chromatic semitones, whole octaves, all written -> sounding.
    keyed = {
        ("clarinet", "a"): (-2, -3, 0),
        ("clarinet", "bb"): (-1, -2, 0),
        ("horn", "f"): (-4, -7, 0),
        ("horn", "e"): (-5, -8, 0),
        ("horn", "eb"): (-5, -9, 0),
        ("trumpet", "bb"): (-1, -2, 0),
        ("trumpet", "d"): (1, 2, 0),
        ("trumpet", "e"): (2, 4, 0),
        ("trumpet", "eb"): (2, 3, 0),
    }
    octaves = {"piccolo": ("G", 1), "contrabass": ("F", -1), "contrabassoon": ("F", -1)}
    candidates = {
        pid: keyed[label.family, label.key]
        for pid, label in labels.items()
        if label and (label.family, label.key) in keyed
    }
    octave_parts = {
        pid: octaves[label.family]
        for pid, label in labels.items()
        if label and label.family in octaves
    }
    if not candidates and not octave_parts:
        return {}

    concert = {"violin", "viola", "cello", "flute", "oboe", "bassoon"}
    references = {pid for pid, label in labels.items() if label and label.family in concert}
    keys = {pid: {} for pid in references | candidates.keys()}
    clefs = {pid: set() for pid in octave_parts}
    for measure in score["measures"]:
        pid = measure["part"]
        for change in measure["changes"]:
            value = change["value"]
            if pid in keys and change["kind"] == "key":
                at = (measure["bar"], Fraction(change["onset"]))
                keys[pid][at] = value["fifths"]
            if pid in clefs and change["kind"] == "clef":
                clefs[pid].add((value["sign"], value["octave"]))
    # The pitch reader has already applied a printed octave clef.
    confirmed = {
        pid: (0, 0, octave)
        for pid, (sign, octave) in octave_parts.items()
        if clefs[pid] == {(sign, 0)}
    }
    if len(references) < 2 or not candidates:
        return confirmed
    # Carry per-part signatures between changes. One faulty reference staff cannot
    # outvote two others. Two disagreeing references give no corroboration.
    times = sorted({at for timeline in keys.values() for at in timeline})
    current = {}
    for at in times:
        current.update({pid: timeline[at] for pid, timeline in keys.items() if at in timeline})
        counts = Counter(current[p] for p in references if p in current)
        if not counts:
            return confirmed
        concert_key, votes = counts.most_common(1)[0]
        if votes < 2 or votes * 2 <= len(references):
            return confirmed
        candidates = {
            pid: interval
            for pid, interval in candidates.items()
            if pid in current and (7 * (concert_key - current[pid]) - interval[1]) % 12 == 0
        }
    if times and times[0] == (0, 0):
        confirmed.update(candidates)
    return confirmed
