"""Enumerate the cheapest one- or two-event duration edits in one contiguous voice."""

from __future__ import annotations

from fractions import Fraction
from itertools import combinations

from scorista.checks import _voice_ends

VALUES = {
    "whole": Fraction(1),
    "half": Fraction(1, 2),
    "quarter": Fraction(1, 4),
    "eighth": Fraction(1, 8),
    "16th": Fraction(1, 16),
    "32nd": Fraction(1, 32),
    "64th": Fraction(1, 64),
}


def choices(event):
    old_type, dots = event.get("type"), event.get("dots", 0)
    if old_type not in VALUES or dots not in (0, 1):
        return
    old = Fraction(event["duration"])
    if old != VALUES[old_type] * (1 + Fraction(dots, 2)):
        return
    for new_type, value in VALUES.items():
        new_dots = 1 - dots if new_type == old_type else dots
        if new_type != old_type and value / VALUES[old_type] not in (Fraction(1, 2), 2):
            continue
        duration = value * (1 + Fraction(new_dots, 2))
        yield (
            duration - old,
            {"id": event["id"], "type": new_type, "dots": new_dots, "duration": str(duration)},
        )


def apply_durations(events, edits):
    by_id = {op["id"]: op for op in edits}
    out, onset = [], Fraction(0)
    for event in events:
        new = {**event, **by_id.get(event["id"], {}), "onset": str(onset)}
        out.append(new)
        onset += Fraction(new["duration"])
    return out


def suggest(entry, meter, confidence, k=3, protected=()):
    """Require a known meter and a single contiguous voice of ordinary events."""
    events = entry["events"]
    if not meter or entry.get("length") != str(meter) or not events:
        return []
    if len({e["voice"] for e in events}) != 1 or any(
        e.get("grace") or e.get("whole_bars") or e.get("tuplet") or e.get("tremolo") for e in events
    ):
        return []
    if any(
        e["onset"] != r["onset"] for e, r in zip(events, apply_durations(events, []), strict=True)
    ):
        return []
    flags = []
    end = max(_voice_ends(events, entry["cell"], flags).values())
    if flags or end == meter:
        return []
    ops = [
        (
            delta,
            op,
            min(
                (confidence[m] for m in e.get("marks", []) if confidence.get(m) is not None),
                default=1,
            ),
        )
        for e in events
        if e["id"] not in protected
        for delta, op in choices(e)
    ]
    for count in (1, 2):
        found = []
        for combo in combinations(ops, count):
            edits = [op for _, op, _ in combo]
            if (
                len({op["id"] for op in edits}) != count
                or sum(d for d, _, _ in combo) != meter - end
            ):
                continue
            after = apply_durations(events, edits)
            if any(
                old["id"] in protected and old != new
                for old, new in zip(events, after, strict=True)
            ):
                continue
            flags = []
            ends = _voice_ends(after, entry["cell"], flags)
            if not flags and max(ends.values()) == meter:
                # Weakest source evidence is the first place to look. Resolve ties by event order.
                found.append((sum(c for _, _, c in combo), edits))
        if found:
            return [edits for _, edits in sorted(found, key=lambda x: x[0])[:k]]
    return []
