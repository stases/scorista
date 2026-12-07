"""Score an export. Only aggregate counts go to the Slurm log."""

import json
import os
import sys
from pathlib import Path

from scorista.eval.musicxml import compare_musicxml

if __name__ == "__main__":
    name, output = sys.argv[1], Path(sys.argv[2])

    def compare(ref):
        return compare_musicxml(Path(ref), output, single_page=True)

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
    print(
        json.dumps(
            {
                "bars": result["bars"],
                "differences": result["differences"],
                "accidentals": accidentals,
            }
        )
    )
