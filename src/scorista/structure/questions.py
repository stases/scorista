"""Instrument questions about the effective score, in reading order."""

from collections import Counter, defaultdict

from scorista.formats.geometry import LayoutIndex
from scorista.stitch import marks
from scorista.stitch.build import TRANSPOSING_ENSEMBLE
from scorista.stitch.instruments import instrument

from .labels import match_labels


def _labels(layout, text):
    strings = {t["block"]: t["string"] for t in (text or {}).get("blocks", [])}
    labels = {}
    for b in layout["text_blocks"]:
        if b["role"] == "instrument_name":
            label = dict(block=b["id"], box=b["box"], text=strings.get(b["id"]) or None)
            # If several blocks belong to a row, prefer a readable instrument name.
            owner = b["owner"]
            if owner not in labels or (
                instrument(label["text"]) and not instrument(labels[owner]["text"])
            ):
                labels[owner] = label
    return labels


def _start_clefs(layout, events, symbols):
    """Opening clefs as printed, indexed by page-local staff id."""
    if not (events or symbols):
        return {}
    index = LayoutIndex(layout)
    signs = {c["cell"]: c.get("signs") for c in (events or {}).get("cells", [])}
    by_staff = None
    clefs = {}
    for staff, cells in index.staff_cells.items():
        first = cells[0]
        if (given := signs.get(first)) is not None:
            value = next(
                (s["value"] for s in given if s["kind"] == "clef" and s["onset"] == "0"), None
            )
        elif symbols:
            # Older events omit signs. Read the clef from the first cell or its lead-in.
            if by_staff is None:
                by_staff = marks.by_staff(layout, symbols)
            sm = by_staff[staff]
            left, _ = index.cell_x_range(first)
            items = [
                m
                for m in sm.marks
                if m["cls"].startswith("clef.")
                and (m["cell"] == first or (m["cell"] is None and marks.centre(m)[0] < left))
            ]
            value = next((v for _, _, v, _ in marks.signs(sm, items, set())), None)
        else:
            value = None
        if value:
            clefs[staff] = value["sign"], value["line"], value["octave"]
    return clefs


def _name_options(parts, rows, i, clef, part_clefs):
    """Replace only this row. Its neighbours bound the legal slots in score order."""
    order = {p["id"]: j for j, p in enumerate(parts)}
    slots = [order[r["part"]] for r in rows]
    low = max(slots[:i], default=-1)
    high = min(slots[i + 1 :], default=len(parts))
    ranked = []
    for j in range(low + 1, high):
        part = parts[j]
        if j == slots[i] or not part["name"]:
            continue
        pid = part["id"]
        known = part_clefs[pid]
        if clef and known and clef not in known:
            continue
        ranked.append((bool(clef and not known), abs(j - slots[i]), j, pid))
    return [[pid] for _, _, _, pid in sorted(ranked)]


def _system_question(system, page, number, staff_offset, labels, parts, clefs, part_clefs):
    rows = system["staves"]
    sid = system["system"]
    location = f"Page {system['page'] + 1}, system {number}"
    staves = [r["staff_id"] for r in rows]
    read = [instrument(labels.get(st, {}).get("text")) for st in staves]
    if any(r["decided"] == "user" for r in rows) or all(
        name or r["decided"] == "label" for name, r in zip(read, rows, strict=True)
    ):
        return None

    def card(kind, text, sub, staves, options, suffix=""):
        return dict(
            id=f"{page}/{sid}/{kind}{suffix}",
            kind=kind,
            page=page,
            system=sid,
            text=text,
            sub=sub,
            staves=staves,
            options=options,
        )

    options = system["options"]
    if len(options) == 2:
        n = sum(a != b for a, b in zip(*options, strict=True))
        if n:
            title = (
                f"Which instruments are these {n} staves?"
                if n > 1
                else "Which instrument is this staff?"
            )
            return card("two_fits", title, location, staves, options)

    names = {p["id"]: p["name"] for p in parts}
    for i, r in enumerate(rows):
        st = staves[i]
        if read[i] or st not in labels or r["decided"] == "label":
            continue
        if r["decided"] == "full" and names[r["part"]]:
            continue  # The full system already identifies this named part by order.
        return card(
            "unread_label",
            "What does this label say?",
            f"Page {system['page'] + 1}, staff {staff_offset + i + 1}",
            [st],
            _name_options(parts, rows, i, clefs.get(st), part_clefs),
            f"/{labels[st]['block']}",
        )

    count = len({r["part"] for r in rows})
    if count < len(parts) and all(r["decided"] == "clefs" for r in rows):
        title = (
            f"Which {count} instruments play here?" if count > 1 else "Which instrument plays here?"
        )
        total = sum(p.get("staves", 1) for p in parts)
        return card(
            "fewer_staves", title, f"{location} shows {len(rows)} of {total} staves.", staves, []
        )
    return None


def _group(cards, pages, systems, pixels_of):
    """Use ordered staff evidence for assignments and mutual-best pictures for names."""
    groups = []
    assignments = {}
    unread = {(q["page"], block): q for q, _, block in cards if block is not None}
    for q, signature, block in cards:
        place = {key: q[key] for key in ("page", "system", "staves")}
        if block is None:
            if signature in assignments:
                assignments[signature]["systems"].append(place)
                continue
            assignments[signature] = q
        elif unread.pop((q["page"], block), None) is None:
            continue
        q["systems"] = [place]
        groups.append(q)
        if block is not None and pixels_of and unread:
            targets = {page for page, _ in unread} | {q["page"]}
            # systems use document page indices, so preserve the original page list.
            relevant = [s for s in systems if pages[s["page"]][0] in targets]
            matches = {
                (m["page"], m["block"])
                for m in match_labels(pixels_of, pages, q["page"], block, systems=relevant)
            }
            # The layout can store label blocks in a different order than the music.
            for target in [key for key in unread if key in matches]:
                other = unread.pop(target)
                q["systems"].append({key: other[key] for key in place})
                q["options"] = [opt for opt in q["options"] if opt in other["options"]]
        if block is not None:
            q["options"] = q["options"][:3]
    return groups


def _questions(score, pages, settings, labels, pixels_of):
    systems = score.systems
    if (
        settings.get("instrument_rows", "ask") == "auto"
        or max((len(s["staves"]) for s in systems), default=0) < TRANSPOSING_ENSEMBLE
    ):
        return []
    clefs = [_start_clefs(layout, events, symbols) for _, layout, events, _, symbols in pages]
    part_clefs = defaultdict(set)
    for system in systems:
        for r in system["staves"]:
            clef = clefs[system["page"]].get(r["staff_id"])
            if clef and r["decided"] != "clefs":
                part_clefs[r["part"]].add(clef)

    cards = []
    system_numbers, staff_counts = Counter(), Counter()
    for system in systems:
        k = system["page"]
        system_numbers[k] += 1
        q = _system_question(
            system,
            pages[k][0],
            system_numbers[k],
            staff_counts[k],
            labels[k],
            score["parts"],
            clefs[k],
            part_clefs,
        )
        staff_counts[k] += len(system["staves"])
        if q is None:
            continue
        block = None
        if q["kind"] == "unread_label":
            block = labels[k][q["staves"][0]]["block"]
            signature = None
        elif q["kind"] == "two_fits":
            # The same two assignments can arrive with the other one selected.
            signature = ("two_fits", tuple(sorted(tuple(path) for path in system["options"])))
        else:
            signature = (
                "fewer_staves",
                tuple((r["part"], clefs[k].get(r["staff_id"])) for r in system["staves"]),
            )
        cards.append((q, signature, block))
    return _group(cards, pages, systems, pixels_of)


def questions(score, pages, settings, *, pixels_of=None) -> list[dict]:
    """Open cards. Supply the page images to group equal printed labels."""
    labels = [_labels(layout, text) for _, layout, _, text, _ in pages]
    return _questions(score, pages, settings, labels, pixels_of)
