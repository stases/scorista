import importlib
from importlib.metadata import version

import pytest

import scorista

SUBPACKAGES = [
    "formats",
    "generator",
    "cells",
    "layout",
    "reader",
    "text",
    "assemble",
    "stitch",
    "export",
    "checks",
    "eval",
    "viewer",
]


@pytest.mark.parametrize("name", SUBPACKAGES)
def test_subpackage_imports(name):
    importlib.import_module(f"scorista.{name}")


def test_installed_version_matches_source():
    # A mismatch means the environment holds a stale install of the package.
    assert version("scorista") == scorista.__version__
