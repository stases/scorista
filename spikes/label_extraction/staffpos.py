"""Staff position of every notehead, computed two independent ways.

Convention: position 0 = bottom staff line, 1 = first space, 2 = second line,
... 8 = top line.  Even = on a line, odd = in a space.  Negative values are
below the staff (-2 = first ledger line below), >8 above (10 = first ledger
line above).

(a) geometric: from the rendered notehead centre and the five rendered staff
    line y-coordinates of its staff (in the same measure).
(b) symbolic: from the written pitch (@pname/@oct) and the active clef, read
    from the MEI that Verovio exports (its xml:ids equal the SVG ids).
"""

from __future__ import annotations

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
    if g(prefix + "shape") is None:
        return None
    return {"shape": g(prefix + "shape"), "line": g(prefix + "line") or {"G": "2", "F": "4", "C": "3"}.get(g(prefix + "shape"), "3"),
            "dis": g(prefix + "dis"), "place": g(prefix + "dis.place")}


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
    total = base * (2 - Fraction(1, 2 ** dots))
    return total * ratio


def symbolic_positions(mei_text: str):
    """Map note xml:id -> dict(position, staff_n, clef, pname, oct, grace, cross).

    Clef changes inside layers are applied by onset time within the measure,
    so a clef change in layer 1 also affects later notes in layer 2 and
    cross-staff notes that land on that staff.
    """
    root = etree.fromstring(mei_text.encode())
    current = {}          # staff n -> clef dict (state at measure start)
    out = {}
    for el in root.iter(f"{MEI}scoreDef", f"{MEI}staffDef", f"{MEI}measure"):
        tag = el.tag[len(MEI):]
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
        order = 0
        for staff in el.iter(f"{MEI}staff"):
            sn = staff.get("n")
            for layer in staff.iter(f"{MEI}layer"):
                def walk(node, t, ratio):
                    nonlocal order
                    for ch in node:
                        if not isinstance(ch.tag, str):
                            continue
                        tg = ch.tag[len(MEI):]
                        order += 1
                        if tg == "clef":
                            c = _clef_from(ch)
                            changes.setdefault(sn, []).append((t, order, c))
                        elif tg == "note":
                            notes.append((ch, sn, t, order))
                            t += _dur(ch, ratio)
                        elif tg == "chord":
                            for nt in ch.iter(f"{MEI}note"):
                                order += 1
                                notes.append((nt, sn, t, order))
                            t += _dur(ch, ratio)
                        elif tg in ("rest", "space", "mRest", "mSpace", "multiRest"):
                            t += _dur(ch, ratio)
                        elif tg == "tuplet":
                            r = Fraction(int(ch.get("numbase", "2")), int(ch.get("num", "3")))
                            t = walk(ch, t, ratio * r)
                        else:  # beam, graceGrp, bTrem, fTrem, ...
                            t = walk(ch, t, ratio)
                    return t
                walk(layer, Fraction(0), Fraction(1))
        # pass 2: resolve each note's clef by onset on the staff it is drawn on
        for nt, sn, t, o in notes:
            draw_n = nt.get("staff") or sn
            cand = [c for c in changes.get(draw_n, []) if (c[0], c[1]) <= (t, o) or c[0] < t]
            clef = max(cand, key=lambda c: (c[0], c[1]))[2] if cand else None
            pname, octv = nt.get("pname"), nt.get("oct")
            pos = clef_position(clef, pname, octv) if (clef and pname and octv) else None
            out[nt.get(XMLID)] = {"position": pos, "staff_n": draw_n, "encoded_staff_n": sn,
                                  "clef": clef, "pname": pname, "oct": octv,
                                  "oct_ges": nt.get("oct.ges"), "grace": bool(nt.get("grace")),
                                  "cross": draw_n != sn}
        # clef state carried into the next measure = last change per staff
        for n, lst in changes.items():
            current[n] = max(lst, key=lambda c: (c[0], c[1]))[2]
    return out


def staff_ids_by_n(mei_text: str):
    """Map MEI staff xml:id -> staff @n (SVG staff group ids are the same ids)."""
    root = etree.fromstring(mei_text.encode())
    return {s.get(XMLID): s.get("n") for s in root.iter(f"{MEI}staff")}
