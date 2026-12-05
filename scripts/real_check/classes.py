"""Reader class names to the groups the real check compares, by name pattern.

Two vocabularies are known: the first reader's DeepScores names (`noteheadBlack_p+03`,
`accidentalSharp`, `keySharp`, `tie`, `slur`, ...) and `glyph-1` of the second reader
(`notehead.black_p+03`, `accidental.sharp`, `curve`, ...). Which one a checkpoint uses is chosen
from its class names: the vocabulary under which the fewest names are unknown. A name that
matches no pattern of the chosen vocabulary is reported as unknown, never silently dropped.

Groups: `notehead` (with a staff position token: -12..+12, "above", "below"), `rest`,
`accidental` (key-signature accidentals included: glyph-1 does not tell them apart), `clef`,
`flag`, `beam`, `dot` (augmentation dot), `curve` (ties and slurs), `ledger`, `staccato`
(staccato and staccatissimo). Classes that are known but not compared map to None: small (cue
and grace) glyphs, stems, dynamics, time signatures, articulations other than staccato, and
the rest.
"""

from __future__ import annotations

import re

NOTEHEAD = {
    "deepscores": re.compile(r"notehead(Black|Half|Whole|DoubleWhole)_(p[+-]\d+|above|below)"),
    "glyph-1": re.compile(r"notehead\.(black|half|whole|doublewhole)_(p[+-]\d+|above|below)"),
}

PATTERNS = {
    "deepscores": [
        (r"rest(DoubleWhole|Whole|Half|Quarter|8th|16th|32nd|64th|128th|HBar)", "rest"),
        (r"accidental(Flat|Natural|Sharp|DoubleSharp|DoubleFlat)", "accidental"),
        (r"key(Flat|Natural|Sharp)", "accidental"),
        (r"clef(G|F|CAlto|CTenor|8|15)", "clef"),
        (r"flag(8th|16th|32nd|64th|128th)(Up|Down)", "flag"),
        (r"beam", "beam"),
        (r"augmentationDot", "dot"),
        (r"tie|slur", "curve"),
        (r"ledgerLine", "ledger"),
        (r"articStaccat(o|issimo)(Above|Below)", "staccato"),
        (r"notehead\w+_otherStaff", None),
        (r"stem|repeatDot|segno|coda|caesura|arpeggiato|ottavaBracket|tupletBracket", None),
        (r"timeSig\w+|tremolo\d|tuplet\d|fingering\d|dynamic\w+|keyboardPedal\w+", None),
        (r"artic(Accent|Tenuto|Marcato)(Above|Below)|fermata(Above|Below)", None),
        (r"ornament\w+|strings(Down|Up)Bow", None),
    ],
    "glyph-1": [
        (r"rest\.(doublewhole|whole|half|quarter|8th|16th|32nd|64th|128th)", "rest"),
        (r"accidental\.(flat|natural|sharp|doubleflat|doublesharp)", "accidental"),
        (r"clef\.[gfc](\.8vb|\.8va)?(\.change)?", "clef"),
        (r"flag\.(8th|16th|32nd|64th|128th)\.(up|down)", "flag"),
        (r"beam", "beam"),
        (r"dot", "dot"),
        (r"curve", "curve"),
        (r"ledger", "ledger"),
        (r"artic\.(staccato|wedge\.above|wedge\.below)", "staccato"),
        (r"[a-z]+(\.[a-z0-9]+)*\.small(_\S+)?", None),  # cue and grace glyphs
        (r"notehead\.diamond\.half_\S+", None),
        (r"stem|slash|caesura|beam\.tremolo|breath\.comma|artic\.[a-z.]+", None),
        (r"(barline|bracket|ending|extender|fermata|gliss|hairpin|octave)\.[a-z0-9.]+", None),
        (r"(ornament|paren|repeat|timesig|tremolo|tuplet|wiggle)\.[a-z0-9.]+", None),
    ],
}
_COMPILED = {v: [(re.compile(p), g) for p, g in pats] for v, pats in PATTERNS.items()}
UNKNOWN = "?"


def position_token(position: int):
    """The reader's token for a staff position: beyond +-12 only 'above' or 'below'."""
    return "above" if position > 12 else "below" if position < -12 else position


def group_of(name: str, vocabulary: str):
    """(group, position token) of a class name; group None for a known class that is not
    compared, UNKNOWN for a name no pattern matches."""
    m = NOTEHEAD[vocabulary].fullmatch(name)
    if m:
        where = m.group(2)
        return "notehead", int(where[1:]) if where.startswith("p") else where
    for pattern, group in _COMPILED[vocabulary]:
        if pattern.fullmatch(name):
            return group, None
    return UNKNOWN, None


def class_map(names) -> tuple[str, dict, list[str]]:
    """(vocabulary, {name: (group, token)}, unknown names) for a checkpoint's class names."""
    names = list(names)
    unknown = {v: [n for n in names if group_of(n, v)[0] == UNKNOWN] for v in PATTERNS}
    vocabulary = min(PATTERNS, key=lambda v: len(unknown[v]))
    if len(unknown[vocabulary]) > len(names) / 2:
        raise ValueError(f"class names match no known vocabulary, e.g. {unknown[vocabulary][:5]}")
    return vocabulary, {n: group_of(n, vocabulary) for n in names}, unknown[vocabulary]
