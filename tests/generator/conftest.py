import pytest


def pytest_configure(config):
    config.addinivalue_line(
        "markers", "slow: full label check over all test scores and fonts (run with -m slow)")


def pytest_collection_modifyitems(config, items):
    """Skip `slow` tests unless a marker expression (-m) is given."""
    if config.getoption("markexpr"):
        return
    skip = pytest.mark.skip(reason="slow; run with -m slow")
    for item in items:
        if "slow" in item.keywords:
            item.add_marker(skip)
