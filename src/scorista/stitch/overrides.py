"""Cell and staff anchors for edits that take effect during stitching."""

from fractions import Fraction


class SignChanges:
    def __init__(self, changes):
        self.by_cell = {}
        for order, change in enumerate(changes):
            self.by_cell.setdefault((change["page"], change["cell"]), []).append((order, change))
        self.active = {}
        self.affected = set()

    def apply(self, part, anchor, signs, implicit_key):
        """Overlay choices in transaction order. Only ink can end a 'next' choice."""
        active = self.active.setdefault(part, {})
        starts = self.by_cell.get(anchor, ())
        self.affected.update((part, c["kind"]) for _, c in starts)
        kinds = set(active) | {c["kind"] for _, c in starts}
        if not kinds:
            return signs, {}
        out = [s for s in signs if s[2] not in kinds]
        scopes = {}
        for kind in sorted(kinds):
            choices = active.get(kind, [])
            entering = [(i, c) for i, c in starts if c["kind"] == kind]
            printed = [s for s in signs if s[2] == kind]
            for onset in sorted({Fraction(0), *(s[0] for s in printed)}):
                previous = choices[-1] if choices else None
                here = [s for s in printed if s[0] == onset]
                if here and not (kind == "key" and implicit_key and onset == 0):
                    choices = [(i, c) for i, c in choices if c["through"] == "end"]
                if onset == 0:
                    choices = sorted(choices + entering, key=lambda x: x[0])
                scopes.setdefault(kind, []).append(
                    (onset, choices[-1][1]["value"] if choices else None)
                )
                if choices:
                    if choices[-1] != previous:
                        out.append((onset, None, kind, choices[-1][1]["value"]))
                else:
                    out.extend(here)
            if choices:
                active[kind] = choices
            else:
                active.pop(kind, None)
        return sorted(out, key=lambda s: s[0]), scopes


def in_force(scopes, kind, onset):
    """Value explicitly chosen at this point, or None under the printed sign."""
    return next((v for at, v in reversed(scopes.get(kind, ())) if at <= onset), None)
