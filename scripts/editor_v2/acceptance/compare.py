"""Score an export. Only aggregate counts go to the Slurm log."""

import json
import os
import sys
from pathlib import Path

from scorista.eval.musicxml import _pair_parts, compare_musicxml, parse

if __name__ == "__main__":
    name, output = sys.argv[1], Path(sys.argv[2])

    def compare(ref):
        return compare_musicxml(Path(ref), output, single_page=name != "haydn104")

    if name == "quartet":
        sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scan_look"))
        import realguard

        pages = realguard.manifest(Path(os.environ["SCORISTA_DATA"]))
        result = realguard.read_real(pages["Haydn_Op76No2", 1].xml, pages, compare)
    else:
        reference = Path(os.environ["SCORISTA_ACCEPTANCE"]) / "reference"
        result = compare(reference / (name + ".musicxml"))
    accidentals = sorted(
        [m["part"], m["bar"] + 1]
        for m in result["mismatches"]
        if m["kind"] == "accidental display" and m["bar"] is not None
    )
    rows = {}
    if name == "haydn104":
        source = parse(reference / "haydn104.musicxml")
        found = parse(output)
        pairs = _pair_parts(source, found, [])
        names = {source["parts"][i]["id"]: found["parts"][j]["name"] for i, j in pairs}
        # A visible name identifies a single exported part on this particular score.
        assert len(set(names.values())) == len(pairs) == len(source["parts"]) == len(found["parts"])
        parts = json.loads((reference / "haydn104-rows.json").read_bytes())
        rows["rows"] = [[[names[pid] for pid in system] for system in page] for page in parts]
    print(
        json.dumps(
            {
                "bars": result["bars"],
                "differences": result["differences"],
                "accidentals": accidentals,
                **rows,
            }
        )
    )
