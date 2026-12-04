"""Vocabulary `glyph-1`: the class of every mark the generator writes (docs/formats.md, "Classes").

A glyph's class is a function of its SMuFL code point (`GLYPHS`), with the variant `small`
added when the glyph is drawn smaller than full size (grace and cue notes, their accidentals
and flags, the accidental over a trill): two marks that look different have different classes.
`glyph-1` is `glyph-0` of the fixture extended to everything the quartet corpus draws.

Some glyphs are drawn as a row of repeated pieces (the wavy line of a trill, an arpeggio);
the row is one mark (`ROWS`). Ink that is not a glyph has its class from the element that
draws it (`LINES`): strokes and curves by family (`stem`, `beam`, `ledger`, `hairpin`,
`curve`), and lines that are not strokes of the format's families as box-only marks.

Music-font glyphs inside text (a dynamic drawn as "p dolce", a metronome mark) are written
in text.json as letters (`TEXT_GLYPHS`); dynamics are strings, not marks.

A code point without an entry raises `UnknownGlyph`; nothing falls into a catch-all class.
"""

from __future__ import annotations

NAME = "glyph-1"
SMALL = 0.85  # a glyph whose em is under this share of four staff spaces is drawn small

GLYPHS = {
    # noteheads
    "E0A0": "notehead.doublewhole",
    "E0A2": "notehead.whole",
    "E0A3": "notehead.half",
    "E0A4": "notehead.black",
    # rests
    "E4E2": "rest.doublewhole",
    "E4E3": "rest.whole",
    "E4E4": "rest.half",
    "E4E5": "rest.quarter",
    "E4E6": "rest.8th",
    "E4E7": "rest.16th",
    "E4E8": "rest.32nd",
    "E4E9": "rest.64th",
    # clefs, with the smaller glyphs of a change inside a bar
    "E050": "clef.g",
    "E052": "clef.g.8vb",
    "E053": "clef.g.8va",
    "E05C": "clef.c",
    "E062": "clef.f",
    "E07A": "clef.g.change",
    "E07B": "clef.c.change",
    "E07C": "clef.f.change",
    # accidentals, and the parentheses of a cautionary one
    "E260": "accidental.flat",
    "E261": "accidental.natural",
    "E262": "accidental.sharp",
    "E263": "accidental.doublesharp",
    "E264": "accidental.doubleflat",
    "E26A": "paren.left",
    "E26B": "paren.right",
    # time signatures: one mark per digit; multi-bar rest numbers use the same digits
    **{f"E08{d}": f"timesig.{d}" for d in range(10)},
    "E08A": "timesig.common",
    "E08B": "timesig.cut",
    # flags
    "E240": "flag.8th.up",
    "E241": "flag.8th.down",
    "E242": "flag.16th.up",
    "E243": "flag.16th.down",
    "E244": "flag.32nd.up",
    "E245": "flag.32nd.down",
    "E246": "flag.64th.up",
    "E247": "flag.64th.down",
    # articulations: above and below glyphs that look the same share a class
    "E4A0": "artic.accent",
    "E4A1": "artic.accent",
    "E4A2": "artic.staccato",
    "E4A3": "artic.staccato",
    "E4A4": "artic.tenuto",
    "E4A5": "artic.tenuto",
    "E4A6": "artic.staccatissimo.above",
    "E4A7": "artic.staccatissimo.below",
    "E4A8": "artic.wedge.above",
    "E4A9": "artic.wedge.below",
    "E4AC": "artic.marcato.above",
    "E4AD": "artic.marcato.below",
    "ED40": "artic.softaccent",
    "ED41": "artic.softaccent",
    "E614": "artic.harmonic",
    "E610": "artic.bow.down",
    "E612": "artic.bow.up",
    # fermatas, breath marks, caesuras
    "E4C0": "fermata.above",
    "E4C1": "fermata.below",
    "E4CE": "breath.comma",
    "E4D1": "caesura",
    # ornaments and their wavy lines
    "E566": "ornament.trill",
    "E567": "ornament.turn",
    "E568": "ornament.turn.inverted",
    "E56C": "ornament.mordent.short",
    "E56D": "ornament.mordent",
    "E59D": "wiggle.trill",
    "E59E": "wiggle.trill",
    "EAA9": "wiggle.arpeggio",
    # octave lines
    "E510": "octave.8",
    "E511": "octave.8va",
    "E512": "octave.8vb",
    # tuplet numbers
    **{f"E88{d}": f"tuplet.{d}" for d in range(10)},
    "E88A": "tuplet.colon",
    # stem tremolos
    "E220": "tremolo.1",
    "E221": "tremolo.2",
    "E222": "tremolo.3",
    "E223": "tremolo.4",
    # repeat signs
    "E047": "repeat.segno",
    "E048": "repeat.coda",
}
ROWS = {"wiggle.trill", "wiggle.arpeggio"}  # one mark per row of repeated pieces

# Ink that is not a glyph, by the label class of the element that draws it (svglabels):
# the class of the box-only mark that holds its lines.
LINES = {
    "other:octave": "octave.line",
    "other:tupletBracket": "tuplet.bracket",
    "other:ending": "ending.bracket",
    "other:dynam": "extender.dashes",
    "other:dir": "extender.dashes",
    "other:tempo": "extender.dashes",
    "other:gliss": "gliss.line",
    "other:bracketSpan": "bracket.line",
    "other:pedal": "pedal.line",
    "other:trill": "trill.line",
    "other:syl": "extender.line",
    "rest": "rest.multi",
}

# music-font glyphs inside drawn text, as the letters (or symbols) the text means
TEXT_GLYPHS = {
    "E520": "p",
    "E521": "m",
    "E522": "f",
    "E523": "r",
    "E524": "s",
    "E525": "z",
    "E526": "n",
    "E527": "pppppp",
    "E528": "ppppp",
    "E529": "pppp",
    "E52A": "ppp",
    "E52B": "pp",
    "E52C": "mp",
    "E52D": "mf",
    "E52E": "pf",
    "E52F": "ff",
    "E530": "fff",
    "E531": "ffff",
    "E532": "fffff",
    "E533": "ffffff",
    "E534": "fp",
    "E535": "fz",
    "E536": "sf",
    "E537": "sfp",
    "E538": "sfpp",
    "E539": "sfz",
    "E53A": "sfzp",
    "E53B": "sffz",
    "E53C": "rf",
    "E53D": "rfz",
    "E1D2": "\U0001d15d",  # whole note
    "E1D3": "\U0001d15e",  # half note
    "E1D5": "♩",  # quarter note
    "E1D7": "♪",  # eighth note
    "E1D9": "\U0001d161",  # sixteenth note
    "E1E7": ".",  # augmentation dot of a metronome mark
}


class UnknownGlyph(LookupError):
    def __init__(self, code: str, where: str):
        super().__init__(f"SMuFL code point U+{code} has no class in vocabulary {NAME} ({where})")
        self.code = code


def glyph_class(code: str, small: bool, where: str) -> str:
    """The class of a glyph by its code point; `small` adds the variant `small`."""
    if code not in GLYPHS:
        raise UnknownGlyph(code, where)
    return GLYPHS[code] + (".small" if small else "")


def text(string: str, where: str) -> str:
    """A drawn string with its music-font glyphs written as letters, whitespace normalised."""
    out = []
    for ch in string:
        if 0xE000 <= ord(ch) <= 0xF8FF:
            code = f"{ord(ch):04X}"
            if code not in TEXT_GLYPHS:
                raise UnknownGlyph(code, f"in the text {string!r}, {where}")
            out.append(TEXT_GLYPHS[code])
        else:
            out.append(ch)
    return " ".join("".join(out).split())
