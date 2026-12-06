"""A closed vocabulary for printed instrument labels. Preserve the spelling on the page."""

import re
from typing import NamedTuple

LABEL_MODEL = "latin_PP-OCRv5_mobile_rec"
LABEL_VERSION = "614ffc2d6d39.2"  # weight digest prefix and reading rule revision

# Ambiguous initials such as V. (voice or violin) do not identify an instrument.
ALIASES = {
    "violin": "violin violino violine violon vln vn vl",
    "viola": "viola bratsche vla va",
    "cello": "violoncello violoncelle violoncell cello vc vlc",
    "contrabass": "contrabass contrabbasso contrabasso contrebasse kontrabass cb",
    "flute": "flute flûte flöte flauto fl",
    "oboe": "oboe hautbois ob",
    "clarinet": "clarinet clarinetto clarinette klarinette clar cl klar",
    "bassoon": "bassoon fagott fagotto basson bsn fg fag",
    "horn": "horn corno cor hn",
    "trumpet": "trumpet trompete tromba trompette tpt",
    "trombone": "trombone posaune trb tbn",
    "timpani": "timpani pauken timbales timp",
    "piano": "piano pianoforte klavier pno pf",
    "harp": "harp harfe harpe arpa",
    "voice": "voice voix voce gesang singstimme",
    "soprano": "soprano sopran",
    "tenor": "tenor ténor tenore",
    "baritone": "baritone baryton bariton baritono",
}
FAMILY = {alias: family for family, aliases in ALIASES.items() for alias in aliases.split()}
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


def instrument(text: str | None) -> Instrument | None:
    if not text:
        return None
    match = LABEL.fullmatch(" ".join(text.casefold().split()))
    if not match or (family := FAMILY.get(match["base"])) is None:
        return None
    prefix, suffix = match["prefix"], match["suffix"]
    key = prefix or suffix
    if key and (family not in ("clarinet", "horn", "trumpet") or (prefix and suffix)):
        return None
    key = {"la": "a", "b♭": "bb", "b flat": "bb", "si bémol": "bb"}.get(key, key)
    return Instrument(family, NUMBER.get(match["number"]), key)


def confirmed_transpositions(score):
    """Written-to-sounding intervals corroborated by the score's concert-pitch parts."""
    labels = {p["id"]: instrument(p["name"]) for p in score["parts"] if p.get("staves", 1) == 1}
    candidates = {}
    for pid, label in labels.items():
        if label and label.family == "clarinet":
            if label.key == "a":
                candidates[pid] = (-2, -3)
            elif label.key == "bb":
                candidates[pid] = (-1, -2)
    if not candidates or any(f["kind"] in ("parts", "layout") for f in score.get("flags", [])):
        return {}
    concert = {"violin", "viola", "cello", "flute", "oboe", "bassoon"}
    references = [pid for pid, label in labels.items() if label and label.family in concert]
    if len(references) < 2:
        return {}
    keys = {pid: {} for pid in [*references, *candidates]}
    for m in score["measures"]:
        if m["part"] in keys:
            for change in m["changes"]:
                if change["kind"] == "key":
                    keys[m["part"]][m["bar"], change["onset"]] = change["value"]["fifths"]
    reference = keys[references[0]]
    if (0, "0") not in reference or any(keys[r] != reference for r in references[1:]):
        return {}
    return {
        pid: interval
        for pid, interval in candidates.items()
        if keys[pid].keys() == reference.keys()
        and all(
            (7 * (ref - keys[pid][at]) - interval[1]) % 12 == 0 for at, ref in reference.items()
        )
    }
