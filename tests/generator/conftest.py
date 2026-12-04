from pathlib import Path

import pytest

HERE = Path(__file__).parent


def pytest_configure(config):
    config.addinivalue_line(
        "markers", "slow: full label check over all test scores and fonts (run with -m slow)"
    )


def pytest_collection_modifyitems(config, items):
    """Skip this directory's `slow` tests unless they are selected with `-m slow`."""
    if config.getoption("markexpr") == "slow":
        return
    skip = pytest.mark.skip(reason="slow; run with -m slow")
    for item in items:
        if "slow" in item.keywords and item.path.is_relative_to(HERE):
            item.add_marker(skip)
