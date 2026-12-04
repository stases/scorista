"""Import the standalone fetch scripts as their uv entry points would."""

import socket
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts" / "fetch"))


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    def deny_connection(*args, **kwargs):
        pytest.fail("fetch test attempted a network connection")

    monkeypatch.setattr(socket.socket, "connect", deny_connection)
    monkeypatch.setattr(socket, "getaddrinfo", deny_connection)
