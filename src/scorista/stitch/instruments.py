"""A closed vocabulary for printed instrument labels. Preserve the spelling on the page."""

import re
from collections import Counter
from fractions import Fraction
from functools import lru_cache
from typing import NamedTuple

LABEL_MODEL = "latin_PP-OCRv5_mobile_rec"
LABEL_VERSION = "614ffc2d6d39.4"  # weight digest prefix and reading rule revision
# Revision 3 expands the vocabulary. Accepted revision 2 crops still have valid geometry.
READABLE_LABEL_VERSIONS = {"614ffc2d6d39.2", "614ffc2d6d39.3", LABEL_VERSION}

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
        "flute": "flute flutes",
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
        "oboe": "oboi",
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
PITCH = (
    r"(?:(?:[a-h](?:♭|b|[- ]flat)?|es|as|si(?: ?b| bémol)?|mi(?: ?b| bémol)?"
    r"|fa|sol|la|do|ré|re)(?: basso)?)"
)
COMPOUNDS = {
    "english horn": "englishhorn",
    "cor anglais": "englishhorn",
    "corno inglese": "englishhorn",
    "alto flute": "altoflute",
    "bass clarinet": "bassclarinet",
    "double bass": "contrabass",
}
FAMILY.update({f: f for f in COMPOUNDS.values()})
LABEL = re.compile(
    rf"(?:(?P<prefix>{PITCH}) )?(?P<base>[^\W\d_]+)\.?"
    rf"(?: (?:in|en) (?P<suffix>{PITCH}))?(?:\s*(?P<number>[1-4]|iv|iii|ii|i))?\.?",
)

# Written C to concert pitch (diatonic steps, semitones, additional octaves).
# Historical crooks and the bass clarinet use treble-clef notation here.
KEYED = {
    ("clarinet", "a"): (-2, -3, 0),
    ("clarinet", "bb"): (-1, -2, 0),
    ("clarinet", "eb"): (2, 3, 0),
    ("bassclarinet", "bb"): (-1, -2, -1),
    ("englishhorn", "f"): (-4, -7, 0),
    ("altoflute", "g"): (-3, -5, 0),
    ("horn", "a"): (-2, -3, 0),
    ("horn", "g"): (-3, -5, 0),
    ("horn", "f"): (-4, -7, 0),
    ("horn", "e"): (-5, -8, 0),
    ("horn", "eb"): (-5, -9, 0),
    ("horn", "d"): (-6, -10, 0),
    ("horn", "bb basso"): (-1, -2, -1),
    ("horn", "h"): (-1, -1, -1),
    ("trumpet", "bb"): (-1, -2, 0),
    ("trumpet", "a"): (-2, -3, 0),
    ("trumpet", "d"): (1, 2, 0),
    ("trumpet", "eb"): (2, 3, 0),
    ("trumpet", "e"): (2, 4, 0),
    ("trumpet", "f"): (3, 5, 0),
}
DEFAULT_KEYS = {"englishhorn": "f", "altoflute": "g", "bassclarinet": "bb"}
CROOK_CONFIDENCE = 0.90


class Instrument(NamedTuple):
    family: str
    number: int | tuple[int, int] | None
    key: str | None

    def identity(self):
        # German B and B-flat can label the same row. The original spelling remains
        # available to the playback decision, which never infers an interval from bare B.
        return (self.family, self.number, "bb" if self.key == "b" else self.key)

    @property
    def shared(self):
        return self.number == (1, 2)

    def agrees_with(self, other):
        if self.shared != other.shared:
            return False
        return all(
            a is None or b is None or a == b
            for a, b in zip(self.identity(), other.identity(), strict=True)
        )


@lru_cache(maxsize=2048)
def instrument(text: str | None) -> Instrument | None:
    if not text:
        return None
    text = " ".join(text.casefold().split())
    original = text
    shared = (1, 2)
    if re.fullmatch(r"[aà]\s*2\.?", text):
        return Instrument("players", shared, None)
    shared_suffix = re.search(r"(?<! in)(?<! en)\s+(?:[aà]\s*2|1\s*\.\s*2)\.?$", text)
    counted = re.fullmatch(r"2 (flauti|flutes|corni|oboi|clarinetti|fagotti|trombe)", text)
    if shared_suffix:
        text = text[: shared_suffix.start()]
    elif counted:
        text = counted[1]
    if re.fullmatch(r"vc\.? e cb\.?", text):
        return Instrument("cello+bass", None, None)
    for phrase, family in COMPOUNDS.items():
        text = re.sub(rf"\b{phrase}\b", family, text)
    text = re.sub(rf" \(({PITCH})\)", r" in \1", text)
    match = LABEL.fullmatch(text)
    if not match or (family := FAMILY.get(match["base"])) is None:
        return None
    prefix, suffix = match["prefix"], match["suffix"]
    key = prefix or suffix
    if key and (
        family not in ("clarinet", "horn", "trumpet", *DEFAULT_KEYS) or (prefix and suffix)
    ):
        return None
    if key:
        basso = key.endswith(" basso")
        key = key.removesuffix(" basso").replace("-flat", " flat")
        if key == "b" and (
            basso
            or match["base"] in ("klarinette", "trompete")
            or "(b)" in original
            or "horn in b" in original
        ):
            key = "bb"
        key = {
            "do": "c",
            "ré": "d",
            "re": "d",
            "mi": "e",
            "fa": "f",
            "sol": "g",
            "la": "a",
            "si": "h",
            "sib": "bb",
            "si b": "bb",
            "si bémol": "bb",
            "mib": "eb",
            "mi b": "eb",
            "mi bémol": "eb",
            "es": "eb",
            "b♭": "bb",
            "b flat": "bb",
            "e♭": "eb",
            "e flat": "eb",
        }.get(key, key)
        if basso:
            key += " basso"
    return Instrument(
        family, shared if shared_suffix or counted else NUMBER.get(match["number"]), key
    )


def confirmed_transpositions(score):
    """Written-to-sounding intervals corroborated by the score's concert-pitch parts."""
    labels = {p["id"]: instrument(p["name"]) for p in score["parts"] if p.get("staves", 1) == 1}
    flags = [f for f in score.get("flags", []) if f["kind"] in ("parts", "layout")]
    if flags and score.get("producer", {}).get("version") == "1":
        return {}  # Earlier stitchers recorded only score-wide assignment doubts.
    for flag in flags:
        labels.pop(flag["part"], None)
    octaves = {"piccolo": 1, "contrabass": -1, "contrabassoon": -1}
    repeated = getattr(score, "repeated_crooks", {})
    candidates = {}
    for pid, label in labels.items():
        if label:
            key = label.key or DEFAULT_KEYS.get(label.family)
            if not key and pid in repeated and repeated[pid][0] == label.family:
                key = repeated[pid][1]
            if (label.family, key) in KEYED:
                candidates[pid] = KEYED[label.family, key]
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
    clefs = {pid: set() for pid in octave_parts.keys() | candidates.keys()}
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
        for pid, octave in octave_parts.items()
        if any(shift == 0 for _, shift in clefs[pid])
        and all(sign in ("F", "G", "C") and shift in (0, octave) for sign, shift in clefs[pid])
    }
    # Bass clarinet has two historical notations differing by an octave. The
    # table specifies the treble convention. A standard keyed soprano part can
    # change clef without changing its instrument interval.
    candidates = {
        pid: v
        for pid, v in candidates.items()
        if labels[pid].family != "bassclarinet" or clefs[pid] == {("G", 0)}
    }
    for pid, interval in candidates.items():
        label = labels[pid]
        if (
            clefs[pid] == {("G", 0)}
            and pid in repeated
            and repeated[pid][0] == label.family
            and (label.key is None or label.key == repeated[pid][1])
            and set(keys[pid].values()) == {0}
        ):
            confirmed[pid] = interval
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
