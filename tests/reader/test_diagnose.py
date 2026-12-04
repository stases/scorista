import importlib.util
import subprocess
import sys

import pytest

from scorista.reader.confusions import count
from scorista.reader.diagnose import diagnostics_lines, format_report

A = [0, 0, 10, 10]
B = [20, 0, 30, 10]
FAR = [100, 100, 110, 110]
NAMES = {0: "noteheadBlack", 1: "flag8thUp", 2: "accidentalSharp"}


def test_format_report():
    counts = count([([A, B], [0, 1], [A, FAR], [2, 0], [0.9, 0.8])])
    text = format_report(counts, NAMES, "ckpt on classes/val (1 strips)", ["extra line"])
    lines = text.split("\n")
    assert lines[0] == "ckpt on classes/val (1 strips)"
    assert "2 references, 2 predictions, 0 right-class matches" in lines[1]
    assert lines[2].startswith("precision   0.0%")
    assert "  noteheadBlack -> accidentalSharp: 1 (100.0%)" in lines
    assert "  flag8thUp: 1 (100.0%)" in lines  # missed
    assert "  noteheadBlack: 1 (100.0%)" in lines  # spurious
    assert lines[-1] == "extra line"


def test_format_report_without_errors():
    text = format_report(count([([A], [0], [A], [0], [0.9])]), NAMES, "h", [])
    assert "precision 100.0%   recall 100.0%   F1 100.0%" in text
    assert text.count("  none") == 3


def test_diagnostics_lines():
    counts = count([([A, B], [0, 1], [A, B], [0, 2], [0.9, 0.9])])
    lines = diagnostics_lines(counts, NAMES, [])
    if importlib.util.find_spec("scorista.reader.diagnostics") is None:
        assert len(lines) == 1 and "not available" in lines[0]
    else:
        assert "  noteheads: 100.0% 100.0% 100.0% 1" in lines
        assert "  stems_beams_flags:   n/a   0.0%   0.0% 1" in lines
        assert "  accidentals:   0.0%   n/a   0.0% 0" in lines


def test_modules_do_not_import_torch():
    code = "import sys, scorista.reader.diagnose; print('torch' in sys.modules)"
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True)
    assert out.stdout.strip() == "False"


def test_check_names_refuses_another_vocabulary():
    from scorista.reader.diagnose import check_names
    from scorista.reader.train_positions import ClassInfo

    check_names({0: "noteheadBlack", 1: "flag8thUp", 2: "accidentalSharp"}, NAMES)
    check_names({"0": "noteheadBlack", "1": "flag8thUp", "2": "accidentalSharp"}, NAMES)
    with pytest.raises(ValueError, match="1 classes differently"):
        check_names({0: "noteheadBlack", 1: "flag8thDown", 2: "accidentalSharp"}, NAMES)
    with pytest.raises(ValueError):
        check_names({0: "noteheadBlack", 1: "flag8thUp"}, NAMES)  # fewer classes
    meta = {i: ClassInfo(n, "other", None, None) for i, n in NAMES.items()}
    check_names(NAMES, NAMES, meta)
    meta[2] = ClassInfo("accidentalFlat", "other", None, None)
    with pytest.raises(ValueError, match="meta.json"):
        check_names(NAMES, NAMES, meta)
