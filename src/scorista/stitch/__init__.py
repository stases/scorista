"""Join cells into a score: carry staff state, join ties and slurs, map rows to parts."""

from .build import build_score
from .pitch import StitchError

__all__ = ["StitchError", "build_score"]
