"""The stages after the reader, called through the interfaces of docs/editor/PLAN.md.

Assembly (`scorista.assemble.assemble_page`, `scorista.checks.flags`) and the score
(`scorista.stitch.build_score`, `scorista.export.musicxml`) are written by other tasks. Each
is looked up when it is called; while a package has no such function the call raises
`NotAvailable` with its name, so that everything else runs without them.
"""

from __future__ import annotations

import importlib


class NotAvailable(RuntimeError):
    """A stage whose code has not landed yet."""


def _function(module: str, name: str):
    try:
        fn = getattr(importlib.import_module(module), name, None)
    except ImportError as e:
        raise NotAvailable(f"{module}.{name} is not available yet ({e})") from e
    if not callable(fn):
        raise NotAvailable(f"{module}.{name} is not available yet (the package has no such code)")
    return fn


def assemble_page(layout: dict, symbols: dict) -> dict:
    """events.json of a page."""
    return _function("scorista.assemble", "assemble_page")(layout, symbols)


def flags(layout: dict, symbols: dict, events: dict) -> list:
    """Per cell, what is doubtful and why."""
    return _function("scorista.checks", "flags")(layout, symbols, events)


def build_score(pages: list[tuple], overrides=None) -> dict:
    """score.json from the ordered (layout, events, text or None, symbols) of a document's
    pages."""
    build = _function("scorista.stitch", "build_score")
    return build(pages) if overrides is None else build(pages, overrides=overrides)


def musicxml(score: dict, review=None) -> str:
    write = _function("scorista.export", "musicxml")
    return write(score) if review is None else write(score, review=review)
