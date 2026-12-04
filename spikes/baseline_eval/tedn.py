"""TEDn (OLiMPiC flavour "lmx") of a predicted MusicXML against a ground-truth system MusicXML.

Uses the evaluation code of https://github.com/ufal/olimpic-icdar24 (Mayer, Straka, Hajic, Pecina, ICDAR 2024):
the prediction's part is linearised to LMX with their Linearizer, then scored with TEDn_lmx_xml(..., flavor="lmx"),
which prunes directions, harmony, barlines and print elements from both sides. Needs zss and Levenshtein.

Part choice for the prediction: the part with the most <note> elements (the ground truth is the piano part only).
If a tool puts the vocal-staff fragment and the piano into one part, TEDn counts the extra staff as errors.

Usage:
  python -I tedn.py --olimpic <path to olimpic-icdar24 checkout> <gt.musicxml> <pred.musicxml>
Prints one JSON line: {"tedn": normalised edit cost (0 = perfect, can exceed 1), "edit_cost", "gold_cost", "seconds"}.
"""
import argparse
import io
import json
import os
import sys
import time
import xml.etree.ElementTree as ET


def normalize(path):
    """music21 round trip into a temporary file; returns its path."""
    import tempfile

    import music21

    s = music21.converter.parse(path, format="musicxml")
    for c in s.recurse().getElementsByClass(music21.chord.Chord):
        c.sortAscending(inPlace=True)
    fd, out = tempfile.mkstemp(suffix=".musicxml")
    os.close(fd)
    s.write("musicxml", fp=out)
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--olimpic", required=True)
    ap.add_argument("gt")
    ap.add_argument("pred")
    ap.add_argument("--normalize", action="store_true",
                    help="round-trip BOTH files through music21 (chord notes sorted ascending, voices written one "
                         "after another) before scoring, so TEDn sees the music, not the writer's element order")
    a = ap.parse_args()
    sys.path.insert(0, a.olimpic)
    if a.normalize:
        a.gt, a.pred = normalize(a.gt), normalize(a.pred)
    from app.evaluation.TEDn_lmx_xml import TEDn_lmx_xml
    from app.linearization.Linearizer import Linearizer

    with open(a.gt, encoding="utf-8") as f:
        gold = f.read()
    with open(a.pred, "rb") as f:
        data = f.read()
    if b"<!ENTITY" in data:
        raise SystemExit("entity declarations are not accepted")
    root = ET.fromstring(data)
    for el in root.iter():
        if isinstance(el.tag, str) and "}" in el.tag:
            el.tag = el.tag.split("}", 1)[1]
    parts = root.findall("part")
    part = max(parts, key=lambda p: len(p.findall(".//note"))) if parts else ET.Element("part")
    err = io.StringIO()
    lin = Linearizer(errout=err, fail_on_unknown_tokens=False)
    try:
        lin.process_part(part)
        lmx = " ".join(lin.output_tokens)
    except Exception as e:  # treat a crash as empty output
        print(f"linearizer crashed: {e}", file=sys.stderr)
        lmx = ""
    t = time.time()
    r = TEDn_lmx_xml(lmx, gold, flavor="lmx", errout=io.StringIO())
    print(json.dumps({"tedn": r.normalized_edit_cost, "edit_cost": r.edit_cost, "gold_cost": r.gold_cost,
                      "seconds": round(time.time() - t, 1), "lmx_tokens": len(lmx.split()),
                      "linearizer_errors": err.getvalue().count("[ERROR]")}))


if __name__ == "__main__":
    main()
