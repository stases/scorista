import fcntl
import os
import stat
from datetime import UTC, datetime

import pytest
from _common import fetch_date, run


def test_regular_file_lock(tmp_path, monkeypatch):
    monkeypatch.setenv("SCORISTA_DATA", str(tmp_path))
    root = tmp_path / "example"

    flock = fcntl.flock

    def check_writable_lock(fd, operation):
        assert fcntl.fcntl(fd, fcntl.F_GETFL) & os.O_ACCMODE == os.O_RDWR
        flock(fd, operation)

    monkeypatch.setattr(fcntl, "flock", check_writable_lock)

    def check_locked(directory):
        assert directory == root
        with (root / ".fetch.lock").open("r+b") as contender:
            assert stat.S_ISREG(os.fstat(contender.fileno()).st_mode)
            with pytest.raises(BlockingIOError):
                fcntl.flock(contender, fcntl.LOCK_EX | fcntl.LOCK_NB)

    run("example", check_locked)
    with (root / ".fetch.lock").open("r+b") as contender:
        fcntl.flock(contender, fcntl.LOCK_EX | fcntl.LOCK_NB)


def test_download_date_survives_interrupted_unpack(tmp_path):
    before = datetime.now(UTC)
    date = fetch_date(tmp_path, downloaded=True)
    assert before <= datetime.fromisoformat(date) <= datetime.now(UTC)
    assert fetch_date(tmp_path) == date
    assert fetch_date(tmp_path, downloaded=True) == date


@pytest.mark.parametrize("value", [None, ""])
def test_run_requires_data_directory(monkeypatch, value):
    if value is None:
        monkeypatch.delenv("SCORISTA_DATA", raising=False)
    else:
        monkeypatch.setenv("SCORISTA_DATA", value)
    with pytest.raises(SystemExit, match="Set SCORISTA_DATA"):
        run("example", lambda _: pytest.fail("unexpected fetch"))
