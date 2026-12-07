"""Instrument names as printed: which instrument and which number a name stands for, and
whether it names an instrument whose written pitch is not its sound."""

from __future__ import annotations

import re

from .instruments import instrument

FAMILY_NAMES = {  # instrument name tokens (lower case, without dots) -> instrument
    "violin": "violin", "violino": "violin", "violine": "violin", "vl": "violin",
    "vln": "violin", "vn": "violin", "viol": "violin", "v": "violin", "viola": "viola",
    "va": "viola", "vla": "viola", "alto": "viola", "bratsche": "viola",
    "violoncello": "cello", "cello": "cello", "vc": "cello", "vlc": "cello",
}  # fmt: skip
ROMAN = {"i": 1, "ii": 2, "iii": 3, "iv": 4}
# tokens of instruments that transpose (sound other than written), abbreviations included
TRANSPOSING = {
    "clarinet", "clarinets", "clarinetto", "clarinetti", "klarinette", "klarinetten", "cl",
    "clar", "horn", "horns", "hn", "hr", "cor", "corno", "corni", "trumpet", "trumpets", "tpt",
    "tr", "tromba", "trombe", "trompete", "cornet", "cornetto", "sax", "saxophone", "piccolo",
    "picc", "contrabassoon", "anglais", "englischhorn", "contrabass", "contrabasso", "kontrabass",
    "cb", "db",
    "guitar", "gtr", "chitarra", "celesta", "glockenspiel", "glock", "xylophone",
}  # fmt: skip
TRANSPOSING_PHRASES = ("english horn", "double bass", "alto flute", "bass flute", "bass clarinet")
# "in B flat", "in Bb", "in A", "in F", "in Es": a key the instrument is written in
IN_KEY = re.compile(r"\bin ([a-h])( ?(flat|sharp|b|es|s|is))?\b")


def tokens(name: str) -> str:
    """The name in lower case with flat and sharp signs spelled out, punctuation dropped."""
    name = name.lower().replace("♭", " flat").replace("♯", " sharp")
    return " ".join(re.findall(r"[a-z]+|\d+", name))


def name_key(name: str | None) -> tuple | None:
    """(instrument, number) of an instrument name, such as ("violin", 2) for "Vl. II"; the
    number is None when the name has none."""
    if not name:
        return None
    if label := instrument(name):
        return label.family, label.number
    words = tokens(name).split()
    if not words:
        return None
    number = next(
        (int(t) if t.isdigit() else ROMAN[t] for t in words[1:] if t.isdigit() or t in ROMAN), None
    )
    return FAMILY_NAMES.get(words[0], words[0]), number


def is_transposing(name: str | None) -> bool:
    """The name reads as an instrument whose sound is not its written pitch."""
    if not name:
        return False
    if (label := instrument(name)) and label.family in (
        TRANSPOSING | {"englishhorn", "altoflute", "bassclarinet"}
    ):
        return True
    text = tokens(name)
    return (
        bool(set(text.split()) & TRANSPOSING)
        or any(p in text for p in TRANSPOSING_PHRASES)
        or bool(IN_KEY.search(text))
    )
