"""Written pitch from a staff position: clefs, key signatures and accidentals.

A diatonic number counts steps from C0 (octave * 7 + index of the step in C D E F G A B);
a staff position (0 on the middle line, docs/formats.md section 2) becomes one under the clef
in force, and the alteration comes from the bar's accidentals, a tie, or the key.
"""

from __future__ import annotations

STEPS = "CDEFGAB"
SHARPS, FLATS = "FCGDAEB", "BEADGCF"
# diatonic number of the pitch on the line a clef names: G4, F3, C4
CLEF_PITCH = {"G": 4 * 7 + 4, "F": 3 * 7 + 3, "C": 4 * 7}
OCTAVE_CLEFS = {"8vb": -1, "8va": 1}  # class variant -> octave the clef moves the staff by
CLEF_VARIANTS = ("change", "small")  # variants of the glyph's size only
ALTERS = {"sharp": 1, "flat": -1, "natural": 0, "doublesharp": 2, "doubleflat": -2}
MUSICXML_ACCIDENTAL = {1: "sharp", -1: "flat", 0: "natural", 2: "double-sharp", -2: "flat-flat"}


class StitchError(ValueError):
    """The input holds something the stitcher does not handle."""


def clef_of_mark(cls: str, position: int | None) -> dict:
    """The score.json clef value of a clef mark: its class and the line it names."""
    parts = cls.split(".")
    sign = parts[1].upper()
    octave = [OCTAVE_CLEFS[p] for p in parts[2:] if p in OCTAVE_CLEFS]
    other = [p for p in parts[2:] if p not in OCTAVE_CLEFS and p not in CLEF_VARIANTS]
    if (
        sign not in CLEF_PITCH
        or other
        or len(octave) > 1
        or position is None
        or position % 2
        or not -4 <= position <= 4
    ):
        raise StitchError(f"clef mark {cls} at position {position} is not handled")
    return {"sign": sign, "line": position // 2 + 3, "octave": octave[0] if octave else 0}


def diatonic(clef: dict, position: int) -> int:
    if clef["sign"] not in CLEF_PITCH:
        raise StitchError(f"clef {clef} gives no pitch")
    return CLEF_PITCH[clef["sign"]] + position - 2 * (clef["line"] - 3) + 7 * clef["octave"]


def step_octave(d: int) -> tuple[str, int]:
    return STEPS[d % 7], d // 7


def key_alter(fifths: int, step: str) -> int:
    if fifths > 0:
        return int(step in SHARPS[:fifths])
    return -int(step in FLATS[:-fifths])


def accidental_alter(cls: str) -> int:
    """Alteration a printed accidental mark sets (`accidental.sharp`, `accidental.flat.small`)."""
    shape = cls.split(".")[1]
    if shape not in ALTERS:
        raise StitchError(f"accidental class {cls} is not handled")
    return ALTERS[shape]


class Bar:
    """The accidentals of one bar of one staff: a printed accidental holds for its staff
    position (line or space, octave included) to the end of the bar; a tied note without an
    accidental keeps the alteration of the note it is tied from (across a barline too)
    without setting it for the rest of the bar."""

    def __init__(self, fifths: int):
        self.fifths = fifths
        self.memory: dict[int, int] = {}

    def alter(self, d: int, printed: int | None, tied_from: int | None) -> int:
        if printed is not None:
            self.memory[d] = printed
            return printed
        if tied_from is not None:
            return tied_from
        return self.memory.get(d, key_alter(self.fifths, STEPS[d % 7]))
