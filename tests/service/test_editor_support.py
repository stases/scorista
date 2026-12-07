"""Use the two round-two helpers as soon as the score and structure packages land."""

import pytest

from scorista import structure
from scorista.export import excerpt


@pytest.fixture
def editor_packages(monkeypatch):
    if not hasattr(excerpt, "next_change"):
        monkeypatch.setattr(
            excerpt,
            "next_change",
            lambda score, part, bar, staff: dict.fromkeys(("clef", "key", "time")),
            raising=False,
        )
    if not hasattr(structure, "joined_places"):
        monkeypatch.setattr(structure, "joined_places", lambda score: [], raising=False)
