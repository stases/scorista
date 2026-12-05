"""Turn the symbols in one cell into notes, rests, chords and voices (docs/assembly.md)."""

from .page import assemble_page, read_page

__all__ = ["assemble_page", "read_page"]
