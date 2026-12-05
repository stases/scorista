"""Model work, one job at a time.

A job runs on one worker thread; while it runs, another request for model work is refused
(`Busy`), so the queue holds at most one job. The editor polls the job for its progress and
its result. Finished jobs are kept in memory for `KEEP` more jobs.
"""

from __future__ import annotations

import itertools
import threading
import time
import traceback
from collections.abc import Callable

KEEP = 50


class Busy(RuntimeError):
    def __init__(self, job: dict):
        super().__init__(f"model work is running: job {job['id']} ({job['what']})")
        self.job = job


class Jobs:
    def __init__(self):
        self.lock = threading.Lock()
        self.jobs: dict[str, dict] = {}
        self.current: str | None = None
        self.counter = itertools.count(1)

    def submit(self, what: str, pages: list[str], fn: Callable[[Callable], dict]) -> dict:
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
            }
            self.jobs[jid] = job
            self.current = jid
            for old in list(self.jobs)[:-KEEP]:
                del self.jobs[old]
        threading.Thread(target=self._run, args=(job, fn), daemon=True).start()
        return dict(job)

    def _run(self, job: dict, fn) -> None:
        def progress(stage: str, done: int, total: int) -> None:
            job["progress"] = {"stage": stage, "done": done, "total": total}

        try:
            job["result"] = fn(progress)
            job["state"] = "done"
        except Exception as e:  # reported to the editor through the job
            job["error"] = {
                "type": type(e).__name__,
                "message": str(e),
                "problems": getattr(e, "problems", []),
            }
            job["trace"] = traceback.format_exc()
            job["state"] = "failed"
        finally:
            job["seconds"] = round(time.time() - job["started"], 2)
            with self.lock:
                self.current = None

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
