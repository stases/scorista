"""Instrument rows in the correcting editor."""

from .labels import match_labels
from .questions import questions
from .view import joined_places, structure_view

__all__ = ["joined_places", "match_labels", "questions", "structure_view"]
