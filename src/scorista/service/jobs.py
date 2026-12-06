"""Model work, one job at a time.

A job runs on one worker thread; while it runs, another request for model work is refused
(`Busy`), so the queue holds at most one job. The editor polls the job for its progress and
its result. Finished jobs are kept in memory for `KEEP` more jobs.

A job may be asked to stop (`cancel`); the work sees it where it calls `progress.check()`
(reading new pages: between pages), raises `Cancelled` there and the job ends in the state
"cancelled". Work that never checks runs to its end. Once the work calls `progress.final()`
(it starts writing its result) a cancel is refused (`TooLate`), so a cancel that was accepted
always ends in "cancelled".
"""

from __future__ import annotations

import itertools
import logging
import threading
import time
import traceback
from collections.abc import Callable

KEEP = 50
log = logging.getLogger("scorista.service")


class Busy(RuntimeError):
    def __init__(self, job: dict):
        super().__init__(f"model work is running: job {job['id']} ({job['what']})")
        self.job = job


class NotRunning(RuntimeError):
    def __init__(self, job: dict):
        super().__init__(f"job {job['id']} is not running ({job['state']})")
        self.job = job


class TooLate(RuntimeError):
    def __init__(self, job: dict):
        super().__init__(f"job {job['id']} is writing its result; it can no longer be cancelled")
        self.job = job


class Cancelled(Exception):
    """The job was asked to stop."""


class Progress:
    """What the work reports while it runs: `progress(stage, done, total, **extra)` sets the
    job's progress (extra fields are kept until the next call), `progress.check()` raises
    `Cancelled` once the job was asked to stop."""

    def __init__(self, job: dict, stop: threading.Event, lock: threading.Lock):
        self.job = job
        self.stop = stop
        self.lock = lock

    def __call__(self, stage: str, done: int, total: int, **extra) -> None:
        self.job["progress"] = {"stage": stage, "done": done, "total": total, **extra}

    def check(self) -> None:
        if self.stop.is_set():
            raise Cancelled(f"job {self.job['id']} was cancelled")

    def final(self) -> None:
        """The last point at which the job stops when cancelled; later cancels are refused."""
        with self.lock:
            self.check()
            self.job["final"] = True


class Jobs:
    def __init__(self):
        self.lock = threading.Lock()
        self.jobs: dict[str, dict] = {}
        self.current: str | None = None
        self.counter = itertools.count(1)
        self.stops: dict[str, threading.Event] = {}

    def submit(self, what: str, pages: list[str], fn: Callable[[Progress], dict]) -> dict:
        """Start `fn(progress)` on the worker thread; its return value is the job's result."""
        with self.lock:
            if self.current is not None:
                raise Busy(dict(self.jobs[self.current]))
            jid = f"j{next(self.counter)}"
            job = {
                "id": jid,
                "what": what,
                "pages": pages,
                "state": "running",
                "progress": {"stage": "queued", "done": 0, "total": 0},
                "started": time.time(),
                "seconds": None,
                "result": None,
                "error": None,
                "cancel": False,
            }
            self.jobs[jid] = job
            self.current = jid
            self.stops = {jid: threading.Event()}
            for old in list(self.jobs)[:-KEEP]:
                del self.jobs[old]
        threading.Thread(target=self._run, args=(job, fn), daemon=True).start()
        return dict(job)

    def _run(self, job: dict, fn) -> None:
        try:
            job["result"] = fn(Progress(job, self.stops[job["id"]], self.lock))
            job["state"] = "done"
        except Cancelled:
            job["state"] = "cancelled"
        except Exception as e:  # reported to the editor through the job
            job["error"] = {
                "type": type(e).__name__,
                "message": str(e),
                "problems": getattr(e, "problems", []),
            }
            job["trace"] = traceback.format_exc()
            job["state"] = "failed"
            log.error(
                "job %s failed: %s\n%s",
                job["id"],
                type(e).__name__,
                "".join(traceback.format_tb(e.__traceback__)),
            )
        finally:
            job["seconds"] = round(time.time() - job["started"], 2)
            log.info("job %s %s after %.1f s", job["id"], job["state"], job["seconds"])
            with self.lock:
                self.current = None

    def cancel(self, jid: str) -> dict:
        """Ask the running job `jid` to stop; the job as it is now."""
        with self.lock:
            if jid not in self.jobs:
                raise KeyError(jid)
            if self.current != jid:
                raise NotRunning(self.get(jid))
            if self.jobs[jid].get("final"):
                raise TooLate(self.get(jid))
            self.stops[jid].set()
            self.jobs[jid]["cancel"] = True
            return self.get(jid)

    def get(self, jid: str) -> dict | None:
        job = self.jobs.get(jid)
        return None if job is None else {k: v for k, v in job.items() if k != "trace"}

    def running(self) -> dict | None:
        with self.lock:
            return None if self.current is None else self.get(self.current)

    def busy_pages(self) -> set[str]:
        job = self.running()
        return set(job["pages"]) if job else set()

    def wait(self, jid: str, timeout: float = 60) -> dict:
        """For tests and scripts: block until the job has finished."""
        end = time.time() + timeout
        while self.jobs[jid]["state"] == "running":
            if time.time() > end:
                raise TimeoutError(f"job {jid} still running")
            time.sleep(0.01)
        return self.get(jid)
