"""The comparison rule of scripts/export_models/parity.py: a page matches only when both sides
wrote MusicXML and it is the same."""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[2] / "scripts"
sys.path.insert(0, str(SCRIPTS / "scan_look"))
spec = importlib.util.spec_from_file_location("parity_script", SCRIPTS / "export_models/parity.py")
parity = importlib.util.module_from_spec(spec)
spec.loader.exec_module(parity)


def test_two_failures_are_not_a_match():
    assert not parity.xml_same("failed: ValueError: x", "failed: ValueError: x")
    assert not parity.xml_same("<score/>", "failed: KeyError")
    assert parity.xml_same("<score/>", "<score/>") and not parity.xml_same("<a/>", "<b/>")
