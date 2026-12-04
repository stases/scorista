"""Note-level evaluation of predicted MusicXML against ground-truth MusicXML, for one system (or page) at a time.

Usage:
  python -I evaluate.py <gt.musicxml> <pred.musicxml>                     # prints one JSON line
  python -I evaluate.py --table <runs.tsv>                                # tsv: tool, condition, sample, gt, pred[, seconds]

What it measures (all computed by this file, stdlib only):

  notes      every printed, non-grace, non-cue pitched note is one item (staff, spelled sounding pitch, duration).
             Spelled pitch = step + alter + octave from <pitch>, so a missed key-signature or accidental counts as a
             wrong pitch, and C# vs Db count as different. Duration = <duration>/<divisions> in quarter notes, so
             a dot, a tuplet or a wrong note value all change it. Chord members are separate items. Tied notes are
             separate items on both sides (as printed).
  staves     staves are numbered top to bottom across parts. The predicted staves are mapped to the ground-truth
             staves by the injective mapping that matches the most (pitch, duration) items; notes on predicted
             staves with no ground-truth counterpart (e.g. a cut-off vocal staff at the top of a scan crop) are
             reported as extra_staves / extra_notes but are NOT counted as false positives.
  F1_pd      precision/recall/F1 of the multiset of (staff, pitch, duration), pooled over the system, ignoring bars.
  F1_p       same with pitch only (duration ignored): separates pitch errors from rhythm errors.
  F1_pd_any  (pitch, duration) ignoring the staff: separates staff-assignment errors.
  measures   ground-truth and predicted measures are aligned by dynamic programming (monotone alignment that
             maximises the matched (staff, pitch, duration) items; gaps are free). exact_measures = share of GT
             measures whose aligned predicted measure has exactly the same multiset of (staff, pitch, duration)
             notes (rests ignored).
  dur_ok     share of predicted measures whose longest voice on the mapped staves (notes and rests, visible or
             hidden, chord members counted once) equals the ground-truth bar length: the bar is filled and no voice
             overflows it. A shorter secondary voice is allowed (MusicXML exports often leave voice 2 partial).
             The GT bar length is the aligned GT measure's own length, otherwise the GT time signature in force
             (most OLiMPiC systems do not print a time signature, so then the most common GT bar length).
  dur_ok_own same, against the predicted file's own time signature (internal consistency); None if it has none.

Ignored entirely: rests (except in dur_ok), voices (except in dur_ok), ties/slurs, beams, stems, articulations,
dynamics, ornaments, text and lyrics, clefs, key and time signatures as such (they only matter through pitch and
duration), grace notes, cue notes, layout, part names, and anything on staves the ground truth does not have.
"""
import json
import sys
import xml.etree.ElementTree as ET
from collections import Counter, defaultdict
from fractions import Fraction
from itertools import permutations

STEP_ORDER = "CDEFGAB"


def _strip_ns(root):
    for el in root.iter():
        if isinstance(el.tag, str) and "}" in el.tag:
            el.tag = el.tag.split("}", 1)[1]
    return root


def _text(el, path, default=None):
    x = el.find(path)
    return x.text.strip() if x is not None and x.text else default


def parse(path):
    """-> dict with staves: list (top to bottom) of measures; each measure a dict
    {notes: Counter((pitch, dur)), voices: {voice: Fraction}, length: Fraction, time: Fraction|None}.
    Measures are indexed by their position in the part; all staves of one part share measure indices."""
    with open(path, "rb") as f:
        data = f.read()
    if b"<!DOCTYPE" in data[:2000] and b"<!ENTITY" in data:
        raise ValueError("entity declarations are not accepted")
    root = _strip_ns(ET.fromstring(data))
    if root.tag == "score-timewise":
        raise ValueError("score-timewise is not supported")
    staves = []  # list of list of measures
    meta = {"parts": 0, "time_sigs": [], "keys": [], "clefs": []}
    for part in root.findall("part"):
        meta["parts"] += 1
        divisions = Fraction(1)
        nstaves = 1
        time_sig = None
        part_measures = []  # list of dict staff -> measure
        for m in part.findall("measure"):
            pos = Fraction(0)
            maxpos = Fraction(0)
            last_dur = Fraction(0)
            per_staff = defaultdict(lambda: {"notes": Counter(), "voices": defaultdict(Fraction),
                                             "time": None, "length": Fraction(0)})
            for el in m:
                if el.tag == "attributes":
                    d = _text(el, "divisions")
                    if d:
                        divisions = Fraction(d)
                    s = _text(el, "staves")
                    if s:
                        nstaves = max(nstaves, int(s))
                    t = el.find("time")
                    if t is not None:
                        b, bt = _text(t, "beats"), _text(t, "beat-type")
                        try:
                            time_sig = Fraction(sum(int(x) for x in b.split("+")) * 4, int(bt))
                            meta["time_sigs"].append(f"{b}/{bt}")
                        except (TypeError, ValueError, AttributeError):
                            pass
                    k = el.find("key")
                    if k is not None:
                        meta["keys"].append(_text(k, "fifths"))
                    for c in el.findall("clef"):
                        meta["clefs"].append(f"{_text(c, 'sign')}{_text(c, 'line', '')}")
                elif el.tag == "backup":
                    pos -= Fraction(_text(el, "duration", "0")) / divisions
                elif el.tag == "forward":
                    pos += Fraction(_text(el, "duration", "0")) / divisions
                    maxpos = max(maxpos, pos)
                elif el.tag == "note":
                    is_chord = el.find("chord") is not None
                    is_grace = el.find("grace") is not None
                    is_cue = el.find("cue") is not None
                    dur = Fraction(_text(el, "duration", "0")) / divisions if not is_grace else Fraction(0)
                    staff = int(_text(el, "staff", "1"))
                    voice = _text(el, "voice", "1")
                    if is_chord:
                        start = pos - last_dur
                    else:
                        start = pos
                        pos += dur
                        last_dur = dur
                    maxpos = max(maxpos, pos)
                    if is_grace:
                        continue
                    ms = per_staff[staff]
                    if not is_chord:
                        ms["voices"][voice] += dur
                    if is_cue:
                        continue
                    p = el.find("pitch")
                    if p is not None:
                        alter = _text(p, "alter", "0")
                        try:
                            alter = int(float(alter))
                        except ValueError:
                            alter = 0
                        pitch = f"{_text(p, 'step')}{'#' * alter if alter > 0 else 'b' * (-alter)}{_text(p, 'octave')}"
                        ms["notes"][(pitch, dur)] += 1
            for s in range(1, nstaves + 1):
                per_staff[s]["time"] = time_sig
                per_staff[s]["length"] = maxpos
            part_measures.append({s: per_staff[s] for s in range(1, max([nstaves] + list(per_staff)) + 1)})
        smax = max([max(pm) for pm in part_measures] + [1]) if part_measures else 1
        for s in range(1, smax + 1):
            staves.append([pm.get(s, {"notes": Counter(), "voices": {}, "time": None, "length": Fraction(0)})
                           for pm in part_measures])
    nmeas = max((len(s) for s in staves), default=0)
    for s in staves:  # pad parts with fewer measures
        while len(s) < nmeas:
            s.append({"notes": Counter(), "voices": {}, "time": None, "length": Fraction(0)})
    meta["n_staves"] = len(staves)
    meta["n_measures"] = nmeas
    return staves, meta


def staff_bag(staff, key=lambda pd: pd):
    c = Counter()
    for m in staff:
        for k, n in m["notes"].items():
            c[key(k)] += n
    return c


def inter(a, b):
    return sum((a & b).values())


def prf(tp, npred, ngt):
    p = tp / npred if npred else (1.0 if ngt == 0 else 0.0)
    r = tp / ngt if ngt else 1.0
    f = 2 * p * r / (p + r) if p + r else 0.0
    return p, r, f


def best_mapping(gt, pr):
    """injective map gt staff index -> pred staff index (or None), maximising matched (pitch, dur)."""
    gb = [staff_bag(s) for s in gt]
    pb = [staff_bag(s) for s in pr]
    best, best_score = None, -1
    cand = list(range(len(pr))) + [None] * len(gt)
    seen = set()
    for perm in permutations(cand, len(gt)):
        if perm in seen:
            continue
        seen.add(perm)
        used = [p for p in perm if p is not None]
        if len(used) != len(set(used)):
            continue
        score = sum(inter(gb[i], pb[p]) for i, p in enumerate(perm) if p is not None)
        if score > best_score:
            best, best_score = perm, score
    return list(best) if best is not None else [None] * len(gt)


def align_measures(gt, pr, mapping):
    """Monotone DP alignment of GT measures to predicted measures. Returns list of (gi, pj)."""
    G = len(gt[0]) if gt else 0
    P = len(pr[0]) if pr else 0

    def sim(i, j):
        return sum(inter(gt[s][i]["notes"], pr[p][j]["notes"]) for s, p in enumerate(mapping) if p is not None)

    S = [[0] * (P + 1) for _ in range(G + 1)]
    for i in range(1, G + 1):
        for j in range(1, P + 1):
            S[i][j] = max(S[i - 1][j], S[i][j - 1], S[i - 1][j - 1] + sim(i - 1, j - 1) + 1e-6)
    pairs, i, j = [], G, P
    while i > 0 and j > 0:
        if abs(S[i][j] - (S[i - 1][j - 1] + sim(i - 1, j - 1) + 1e-6)) < 1e-9:
            pairs.append((i - 1, j - 1))
            i, j = i - 1, j - 1
        elif S[i][j] == S[i - 1][j]:
            i -= 1
        else:
            j -= 1
    return pairs[::-1]


def gt_nominal_bar(gt):
    ts = [m["time"] for m in gt[0] if m["time"]] if gt else []
    if ts:
        return ts[0]
    lengths = Counter(m["length"] for m in gt[0] if m["length"] > 0)
    return lengths.most_common(1)[0][0] if lengths else None


def evaluate(gt_path, pred_path):
    gt, gmeta = parse(gt_path)
    try:
        pr, pmeta = parse(pred_path)
    except Exception as e:  # unreadable output counts as no output
        return {"error": f"pred unreadable: {e}"}
    mapping = best_mapping(gt, pr)
    res = {"gt_staves": len(gt), "pred_staves": len(pr), "mapping": mapping,
           "gt_measures": gmeta["n_measures"], "pred_measures": pmeta["n_measures"],
           "pred_time_sigs": sorted(set(pmeta["time_sigs"])), "pred_keys": sorted(set(k for k in pmeta["keys"] if k)),
           "gt_time_sigs": sorted(set(gmeta["time_sigs"])), "gt_keys": sorted(set(k for k in gmeta["keys"] if k))}
    # pooled note metrics
    for name, key in [("pd", lambda x: x), ("p", lambda x: x[0])]:
        tp = npred = ngt = 0
        for s, p in enumerate(mapping):
            gb = staff_bag(gt[s], key)
            ngt += sum(gb.values())
            if p is not None:
                pb = staff_bag(pr[p], key)
                npred += sum(pb.values())
                tp += inter(gb, pb)
        P, R, F = prf(tp, npred, ngt)
        res.update({f"P_{name}": P, f"R_{name}": R, f"F1_{name}": F, f"tp_{name}": tp})
        if name == "pd":
            res.update({"gt_notes": ngt, "pred_notes_mapped": npred})
    # staff-agnostic
    gall = Counter()
    for s in gt:
        gall += staff_bag(s)
    pall = Counter()
    for s in pr:
        pall += staff_bag(s)
    res["F1_pd_any"] = prf(inter(gall, pall), sum(pall.values()), sum(gall.values()))[2]
    used = {p for p in mapping if p is not None}
    res["extra_staves"] = len(pr) - len(used)
    res["extra_notes"] = sum(sum(staff_bag(pr[i]).values()) for i in range(len(pr)) if i not in used)
    # measures
    pairs = align_measures(gt, pr, mapping) if pr and pr[0] else []
    exact = 0
    for gi, pj in pairs:
        ok = all((gt[s][gi]["notes"] == (pr[p][pj]["notes"] if p is not None else Counter()))
                 for s, p in enumerate(mapping))
        exact += ok
    G = gmeta["n_measures"]
    res["exact_measures"] = exact / G if G else None
    nominal = gt_nominal_bar(gt)
    galign = {pj: gi for gi, pj in pairs}
    ok_n = ok_own = n_own = 0
    Pm = pmeta["n_measures"]
    for j in range(Pm):
        ref = gt[0][galign[j]]["length"] if j in galign else nominal
        sums = [v for s, p in enumerate(mapping) if p is not None for v in pr[p][j]["voices"].values() if v > 0]
        if sums and ref is not None and max(sums) == ref:
            ok_n += 1
        own = next((pr[p][j]["time"] for p in mapping if p is not None and pr[p][j]["time"]), None)
        if own is not None:
            n_own += 1
            if sums and max(sums) == own:
                ok_own += 1
    res["dur_ok"] = ok_n / Pm if Pm else None
    res["dur_ok_own"] = ok_own / n_own if n_own else None
    return res


def table(tsv):
    rows = []
    for line in open(tsv):
        if not line.strip() or line.startswith("#"):
            continue
        f = line.rstrip("\n").split("\t")
        tool, cond, sample, gtp, predp = f[:5]
        secs = float(f[5]) if len(f) > 5 and f[5] else None
        r = {"tool": tool, "condition": cond, "sample": sample, "seconds": secs}
        if not predp or predp == "-":
            r["error"] = "no output"
        else:
            try:
                r.update(evaluate(gtp, predp))
                if "error" not in r:
                    r["errors"] = error_counts(gtp, predp)
            except Exception as e:
                r["error"] = f"{type(e).__name__}: {e}"
        if "error" in r:  # keep the GT size so a failure still counts against recall
            g, gm = parse(gtp)
            r["gt_notes_fallback"] = sum(sum(staff_bag(s).values()) for s in g)
            r["gt_measures_fallback"] = gm["n_measures"]
        rows.append(r)
        print(json.dumps(r, default=str))
    return rows


def _pitch_num(p):
    """spelled pitch string -> (diatonic index, chromatic semitone)"""
    step, rest = p[0], p[1:]
    alter = rest.count("#") - rest.count("b")
    octave = int(rest.lstrip("#b"))
    dia = octave * 7 + STEP_ORDER.index(step)
    semis = octave * 12 + [0, 2, 4, 5, 7, 9, 11][STEP_ORDER.index(step)] + alter
    return dia, semis


def classify_errors(a, b):
    """Greedy classification of the difference between GT bag a and predicted bag b of one measure-staff.
    Order: identical; same pitch, other duration (duration error; 'tuplet' when one of the two durations has a
    factor 3 or 5 in its denominator and the other not, or the denominators differ by such a factor); same duration
    and pitch an accidental away (same letter and octave), an octave away, or one or two diatonic steps away;
    whatever is left is a missed GT note or an extra predicted note."""
    a, b = Counter(a), Counter(b)
    out = Counter()
    common = a & b
    a, b = a - common, b - common

    def take(pred):
        for ka in sorted(a.elements()):
            for kb in sorted(b.elements()):
                cat = pred(ka, kb)
                if cat and a[ka] > 0 and b[kb] > 0:
                    a[ka] -= 1
                    b[kb] -= 1
                    out[cat] += 1
        a.__iadd__(Counter())  # drop zeros
        b.__iadd__(Counter())

    def odd(f):
        d = f.denominator
        while d % 2 == 0:
            d //= 2
        return d

    take(lambda x, y: ("dur_tuplet" if odd(x[1]) != odd(y[1]) else "dur_value_or_dot")
         if x[0] == y[0] and x[1] != y[1] else None)
    for name, test in [
        ("pitch_accidental", lambda dx, sx, dy, sy: dx == dy and sx != sy),
        ("pitch_octave", lambda dx, sx, dy, sy: abs(dx - dy) in (7, 14) and (sx - sy) % 12 == 0),
        ("pitch_step", lambda dx, sx, dy, sy: abs(dx - dy) == 1),
        ("pitch_2steps", lambda dx, sx, dy, sy: abs(dx - dy) == 2),
    ]:
        take(lambda x, y, t=test: name if x[1] == y[1] and t(*_pitch_num(x[0]), *_pitch_num(y[0])) else None)
    out["missed"] += sum(a.values())
    out["extra"] += sum(b.values())
    return out


def error_counts(gt_path, pred_path):
    gt, gmeta = parse(gt_path)
    pr, pmeta = parse(pred_path)
    mapping = best_mapping(gt, pr)
    pairs = align_measures(gt, pr, mapping)
    out = Counter()
    gm = {g for g, _ in pairs}
    pm = {p for _, p in pairs}
    for g, p in pairs:
        for s, ps in enumerate(mapping):
            out += classify_errors(gt[s][g]["notes"], pr[ps][p]["notes"] if ps is not None else Counter())
    for g in range(gmeta["n_measures"]):
        if g not in gm:
            out["missed_in_missing_measure"] += sum(sum(gt[s][g]["notes"].values()) for s in range(len(gt)))
            out["measures_missing"] += 1
    for p in range(pmeta["n_measures"]):
        if p not in pm:
            out["extra_in_extra_measure"] += sum(sum(pr[ps][p]["notes"].values()) for ps in mapping if ps is not None)
            out["measures_extra"] += 1
    out["gt_notes"] = sum(sum(staff_bag(s).values()) for s in gt)
    out["clef_changes_gt"] = len(gmeta["clefs"])
    out["clef_changes_pred"] = len(pmeta["clefs"])
    return dict(out)


def diff(gt_path, pred_path):
    """Print, per aligned measure and GT staff, the notes only in the GT (-) and only in the prediction (+)."""
    gt, gmeta = parse(gt_path)
    pr, pmeta = parse(pred_path)
    mapping = best_mapping(gt, pr)
    pairs = align_measures(gt, pr, mapping)
    print(f"staves gt={len(gt)} pred={len(pr)} mapping={mapping} measures gt={gmeta['n_measures']} "
          f"pred={pmeta['n_measures']} keys gt={gmeta['keys']} pred={pmeta['keys']} clefs pred={pmeta['clefs']} "
          f"time pred={pmeta['time_sigs']}")
    matched_g = {g for g, _ in pairs}
    for g in range(gmeta["n_measures"]):
        if g not in matched_g:
            print(f"GT m{g + 1}: no predicted measure aligned")
    for g, p in pairs:
        for s, ps in enumerate(mapping):
            a = gt[s][g]["notes"]
            b = pr[ps][p]["notes"] if ps is not None else Counter()
            fmt = lambda c: " ".join(f"{k[0]}:{k[1]}" + (f"x{n}" if n > 1 else "") for k, n in sorted(c.items()))
            if a != b:
                print(f"GT m{g + 1} / pred m{p + 1} staff {s + 1}:  - {fmt(a - b)}   + {fmt(b - a)}")
            else:
                print(f"GT m{g + 1} / pred m{p + 1} staff {s + 1}:  ok ({sum(a.values())} notes)")


if __name__ == "__main__":
    if sys.argv[1] == "--table":
        table(sys.argv[2])
    elif sys.argv[1] == "--diff":
        diff(sys.argv[2], sys.argv[3])
    else:
        print(json.dumps(evaluate(sys.argv[1], sys.argv[2]), default=str))
