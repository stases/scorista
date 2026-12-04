"""Local bookkeeping shared by the real-scan fetch jobs."""
import fcntl
import hashlib
import json
import os
from datetime import UTC, datetime
from pathlib import Path


def run_locked(name, fetch):
    root = Path(os.environ["SCORISTA_DATA"]).resolve() / name
    root.mkdir(exist_ok=True, parents=True)
    with (root / ".fetch.lock").open("a+b") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        fetch(root)


def digest(path, algorithm="sha256"):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, algorithm).hexdigest()


def write_bytes(path, data):
    if path.is_file() and path.read_bytes() == data:
        return
    tmp = path.with_name(path.name + ".part")
    tmp.write_bytes(data)
    tmp.replace(path)


def write_json(path, data):
    tmp = path.with_name(path.name + ".part")
    tmp.write_text(json.dumps(data, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    tmp.replace(path)


def fetch_date(root, *, downloaded=False):
    """Persist completion before extraction, including dates from legacy reports."""
    stamp = root / ".fetch-date"
    if stamp.is_file():
        return stamp.read_text().strip()
    report = root / "FETCH_REPORT.json"
    date = json.loads(report.read_bytes()).get("date_fetched_utc") if report.exists() else None
    if not date and downloaded:
        date = datetime.now(UTC).isoformat()
    if date:
        write_bytes(stamp, (date + "\n").encode())
    return date
