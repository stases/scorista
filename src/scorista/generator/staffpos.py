"""Staff position of every notehead, computed two independent ways.

Convention (the prototype's, kept here): position 0 = bottom staff line,
1 = first space, 2 = second line, ... 8 = top line.  Even = on a line, odd = in
a space.  Negative values are below the staff (-2 = first ledger line below),
>8 above (10 = first ledger line above).  This is NOT yet the plan's convention
(0 = middle line); subtract 4 to convert.

(a) geometric: from the rendered notehead centre and the five rendered staff
    line y-coordinates of its staff (in the same measure).
(b) symbolic: from the written pitch (@pname/@oct) and the active clef, read
    from the MEI that Verovio exports (its xml:ids equal the SVG ids).
"""

from __future__ import annotations

import itertools
from fractions import Fraction

from lxml import etree

MEI = "{http://www.music-encoding.org/ns/mei}"
XMLID = "{http://www.w3.org/XML/1998/namespace}id"
STEPS = "cdefgab"
# diatonic index (oct*7 + step) of the pitch on the clef's reference line
CLEF_REF = {"G": 4 * 7 + 4, "F": 3 * 7 + 3, "C": 4 * 7 + 0}


def geometric_position(head_box, line_ys):
    """Return (rounded position, raw float position) of a notehead box."""
    yc = (head_box[1] + head_box[3]) / 2
    top, bottom = line_ys[0], line_ys[-1]
    half = (bottom - top) / (2 * (len(line_ys) - 1))
    raw = (bottom - yc) / half
    return round(raw), raw


def clef_position(clef, pname, octv):
    """Staff position of a written pitch under a clef dict(shape, line, dis, place)."""
    shape = clef["shape"]
    if shape not in CLEF_REF:
        return None
    ref = CLEF_REF[shape]
    if clef.get("dis"):
        shift = {"8": 7, "15": 14, "22": 21}[clef["dis"]]
        ref += shift if clef.get("place") == "above" else -shift
    d = int(octv) * 7 + STEPS.index(pname)
    return 2 * (int(clef["line"]) - 1) + (d - ref)


def _clef_from(el, prefix=""):
    g = el.get
    shape = g(prefix + "shape")
    if shape is None:
        return None
    line = g(prefix + "line") or {"G": "2", "F": "4", "C": "3"}.get(shape, "3")
    return {
        "shape": shape,
        "line": line,
        "dis": g(prefix + "dis"),
        "place": g(prefix + "dis.place"),
    }


def _staffdef_clef(sd):
    c = _clef_from(sd, "clef.")
    if c is None:
        ch = sd.find(f"{MEI}clef")
        if ch is not None:
            c = _clef_from(ch)
    return c


def _dur(el, ratio):
    if el.get("grace"):
        return Fraction(0)
    d = el.get("dur")
    if d is None or not d.isdigit():
        return Fraction(0)
    base = Fraction(1, int(d))
    dots = int(el.get("dots", "0"))
    total = base * (2 - Fraction(1, 2**dots))
    return total * ratio


def _walk(node, t, ratio, sn, order, changes, notes):
    """Collect clef changes and notes below `node` with their onsets and document
    order (`order` is an itertools.count); return the onset after `node`."""
    for ch in node:
        if not isinstance(ch.tag, str):
            continue
        tg = ch.tag[len(MEI) :]
        o = next(order)
        if tg == "clef":
            if ch.get("sameas") is None:  # a sameas clef repeats one of another layer
                changes.setdefault(sn, []).append((t, o, _clef_from(ch)))
        elif tg == "note":
            notes.append((ch, sn, t, o))
            t += _dur(ch, ratio)
        elif tg == "chord":
            for nt in ch.iter(f"{MEI}note"):
                notes.append((nt, sn, t, next(order)))
            t += _dur(ch, ratio)
        elif tg in ("rest", "space", "mRest", "mSpace", "multiRest"):
            t += _dur(ch, ratio)
        elif tg == "tuplet":
            r = Fraction(int(ch.get("numbase", "2")), int(ch.get("num", "3")))
            t = _walk(ch, t, ratio * r, sn, order, changes, notes)
        else:  # beam, graceGrp, bTrem, fTrem, ...
            t = _walk(ch, t, ratio, sn, order, changes, notes)
    return t


def symbolic_positions(mei_text: str):
    """Map note xml:id -> dict(position, staff_n, clef, pname, oct, grace, cross).

    Clef changes inside layers are applied by onset time within the measure,
    so a clef change in layer 1 also affects later notes in layer 2 and
    cross-staff notes that land on that staff.  A note is drawn on its own
    `@staff`, else its chord's `@staff`, else the staff it is encoded in.  On its
    own staff, a clef change at the same onset applies if it comes earlier in
    the document; a cross-staff note gets every clef change of the destination
    staff up to and including its onset, wherever that staff is encoded.
    """
    root = etree.fromstring(mei_text.encode())
    current = {}  # staff n -> clef dict (state at measure start)
    out = {}
    for el in root.iter(f"{MEI}scoreDef", f"{MEI}staffDef", f"{MEI}measure"):
        tag = el.tag[len(MEI) :]
        if tag == "staffDef":
            c = _staffdef_clef(el)
            if c is not None and el.get("n"):
                current[el.get("n")] = c
            continue
        if tag != "measure":
            continue
        # pass 1: collect clef changes per staff with onsets, and notes with onsets
        changes = {n: [(Fraction(-1), -1, c)] for n, c in current.items()}
        notes = []
        order = itertools.count(1)
        for staff in el.iter(f"{MEI}staff"):
            for layer in staff.iter(f"{MEI}layer"):
                _walk(layer, Fraction(0), Fraction(1), staff.get("n"), order, changes, notes)
        # pass 2: resolve each note's clef by onset on the staff it is drawn on
        for nt, sn, t, o in notes:
            chord = nt.getparent()
            chord_n = chord.get("staff") if chord.tag == f"{MEI}chord" else None
            draw_n = nt.get("staff") or chord_n or sn
            if draw_n == sn:
                cand = [c for c in changes.get(draw_n, []) if (c[0], c[1]) <= (t, o)]
            else:
                cand = [c for c in changes.get(draw_n, []) if c[0] <= t]
            clef = max(cand, key=lambda c: (c[0], c[1]))[2] if cand else None
            pname, octv = nt.get("pname"), nt.get("oct")
            pos = clef_position(clef, pname, octv) if (clef and pname and octv) else None
            out[nt.get(XMLID)] = {
                "position": pos,
                "staff_n": draw_n,
                "encoded_staff_n": sn,
                "clef": clef,
                "pname": pname,
                "oct": octv,
                "oct_ges": nt.get("oct.ges"),
                "grace": bool(nt.get("grace")),
                "cross": draw_n != sn,
            }
        # clef state carried into the next measure = last change per staff
        for n, lst in changes.items():
            current[n] = max(lst, key=lambda c: (c[0], c[1]))[2]
    return out


def staff_ids_by_n(mei_text: str):
    """Map MEI staff xml:id -> staff @n (SVG staff group ids are the same ids)."""
    root = etree.fromstring(mei_text.encode())
    return {s.get(XMLID): s.get("n") for s in root.iter(f"{MEI}staff")}


def note_positions(page, sym: dict, staff_n_of: dict) -> list[dict]:
    """Geometric and symbolic position of every notehead on a parsed page.

    `sym` is `symbolic_positions(mei)` and `staff_n_of` is `staff_ids_by_n(mei)`.
    A cross-staff note is measured against the staff it is drawn on (MEI
    `note/@staff`), found by staff number in the same measure; `geo_encoded_staff`
    is its position against the staff it is encoded in.
    """
    by_measure_n = {}
    for si in page.staves.values():
        by_measure_n[(si.measure, staff_n_of.get(si.id))] = si
    rows = []
    for lab in page.labels:
        if lab.cls != "notehead":
            continue
        s = sym.get(lab.note_id, {})
        enc = page.staves.get(lab.staff)
        if enc is None or len(enc.line_ys) != 5:
            continue
        geo_enc, _ = geometric_position(lab.box, enc.line_ys)
        drawn = enc
        if s.get("cross"):
            drawn = by_measure_n.get((lab.measure, s["staff_n"]), enc)
        geo, raw = geometric_position(lab.box, drawn.line_ys)
        rows.append(
            {
                "id": lab.note_id,
                "geo": geo,
                "raw": raw,
                "geo_encoded_staff": geo_enc,
                "sym": s.get("position"),
                "pitch": f"{s.get('pname')}{s.get('oct')}",
                "clef": s.get("clef"),
                "cross": s.get("cross", False),
                "grace": s.get("grace", False),
                "oct_ges": s.get("oct_ges"),
                "glyph": lab.glyph,
                "measure": lab.measure,
            }
        )
    return rows
