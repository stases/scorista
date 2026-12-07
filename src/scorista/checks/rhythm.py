"""Check whether other staves place a printed note column on a different beat."""

from collections import Counter, defaultdict
from fractions import Fraction

from scorista.formats.geometry import LayoutIndex

ONSET_SPACE = 0.6  # maximum horizontal separation of heads, in staff spaces


def beat_units(idx, entries):
    """The printed beat carried along each part. Compound meters group three subdivisions."""
    units, current = {}, {}
    for system in idx.layout["systems"]:
        for row, staff in enumerate(system["staves"]):
            part = staff["part"] or row
            for cid in idx.staff_cells.get(staff["id"], []):
                entry = entries.get(cid, {})
                unit = current.get(part)
                for sign in sorted(entry.get("signs", []), key=lambda s: Fraction(s["onset"])):
                    if sign["kind"] != "time":
                        continue
                    meter = sign["value"]
                    compound = meter["beats"] > 3 and meter["beats"] % 3 == 0
                    following = Fraction(3 if compound else 1, meter["beat_type"])
                    onset = Fraction(sign["onset"])
                    if onset == 0:
                        unit = following
                    elif following != unit and (
                        not entry.get("length") or onset < Fraction(entry["length"])
                    ):
                        # A change inside the bar leaves no single beat for comparing both times.
                        unit = None
                    current[part] = following
                units[cid] = unit
    return units


def beat_number(value):
    whole, numerator = divmod(value.numerator, value.denominator)
    if not numerator:
        return str(whole)
    remainder = Fraction(numerator, value.denominator)
    glyph = {
        "1/2": "½",
        "1/3": "⅓",
        "2/3": "⅔",
        "1/4": "¼",
        "3/4": "¾",
        "1/8": "⅛",
        "3/8": "⅜",
        "5/8": "⅝",
        "7/8": "⅞",
    }.get(str(remainder))
    if glyph:
        return (str(whole) if whole else "") + glyph
    return f"{whole} {remainder}" if whole else str(remainder)


def beat_count(duration, unit):
    count = duration / (unit or Fraction(1, 4))
    name = "beat" if unit else "quarter-note beat"
    return f"{beat_number(count)} {name}{'' if count == 1 else 's'}"


def staff_onsets(layout, events, marks):
    """Two other single-voice staves agree on a different onset at the same x.
    Use the supplied events, including edits. A staff votes once per printed column.
    A chord contributes its lowest head. An isolated disagreement flags only its cell.
    """
    idx = LayoutIndex(layout)
    entries = {entry["cell"]: entry for entry in events["cells"]}
    units = beat_units(idx, entries)
    columns = defaultdict(dict)
    for c in layout["cells"]:
        entry = entries.get(c["id"], {})
        notes = [e for e in entry.get("events", []) if not e["grace"] and e["notes"]]
        anchors = []
        if len({e["voice"] for e in notes}) == 1:
            for e in notes:
                head = marks.get(e["notes"][0].get("head"))
                if head and head["cell"] == c["id"]:
                    x0, _, x1, _ = head["box"]
                    anchors.append(((x0 + x1) / 2, e["onset"], head["id"]))
        key = (idx.staff_system[c["staff"]], c["left"], c["right"])
        columns[key][c["id"]] = anchors

    out = []
    for col in columns.values():
        if len(col) < 3:
            continue
        for cid, notes in col.items():
            near = ONSET_SPACE * idx.staves[idx.cells[cid]["staff"]]["staff_space"]
            for x, onset, head in notes:
                votes = Counter()
                for other, peers in col.items():
                    if other != cid:
                        beats = {t for px, t, _ in peers if abs(px - x) <= near}
                        if len(beats) == 1:
                            votes.update(beats)
                leaders = votes.most_common(2)
                if (
                    onset not in votes
                    and leaders
                    and leaders[0][1] >= 2
                    and (len(leaders) == 1 or leaders[0][1] > leaders[1][1])
                ):
                    unit = units[cid] or Fraction(1, 4)
                    here = beat_number(1 + Fraction(onset) / unit)
                    there = beat_number(1 + Fraction(leaders[0][0]) / unit)
                    prefix = "This" if units[cid] else "Counting in quarter notes, this"
                    out.append(
                        dict(
                            cell=cid,
                            kind="staff_onset",
                            marks=[head],
                            text=f"{prefix} note starts on beat {here}. "
                            f"Other staves place it on beat {there}.",
                        )
                    )
                    break

    return out
