"""Metrics and the round-trip evaluation runner (docs/eval.md)."""

from .compare import compare_events
from .musicxml import compare_musicxml

__all__ = ["compare_events", "compare_musicxml"]
