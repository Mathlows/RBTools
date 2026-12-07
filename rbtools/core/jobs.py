"""Tâches longues en arrière-plan (conversion, scans) avec progression."""
from __future__ import annotations

import threading
import traceback
import uuid
from typing import Any, Callable


class Job:
    def __init__(self, name: str):
        self.id = uuid.uuid4().hex[:10]
        self.name = name
        self.total = 0
        self.done = 0
        self.message = ""
        self.status = "running"  # running | done | error | cancelled
        self.result: Any = None
        self.error: str | None = None
        self.cancelled = False

    def progress(self, done: int, total: int | None = None, message: str = "") -> None:
        self.done = done
        if total is not None:
            self.total = total
        if message:
            self.message = message
        if self.cancelled:
            raise InterruptedError("Annulé")

    def to_dict(self) -> dict:
        return {"id": self.id, "name": self.name, "total": self.total, "done": self.done,
                "message": self.message, "status": self.status, "result": self.result, "error": self.error}


class JobManager:
    def __init__(self) -> None:
        self.jobs: dict[str, Job] = {}

    def start(self, name: str, fn: Callable[[Job], Any]) -> Job:
        job = Job(name)
        self.jobs[job.id] = job

        def run() -> None:
            try:
                job.result = fn(job)
                job.status = "done"
            except InterruptedError:
                job.status = "cancelled"
            except Exception as exc:
                job.status = "error"
                job.error = f"{exc}"
                traceback.print_exc()

        threading.Thread(target=run, daemon=True).start()
        return job

    def get(self, jid: str) -> Job | None:
        return self.jobs.get(jid)
