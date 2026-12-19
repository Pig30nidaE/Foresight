from __future__ import annotations

import asyncio
import threading
import time
import uuid
from collections import OrderedDict
from dataclasses import dataclass, field
from typing import Any, Optional


@dataclass
class TacticalJob:
    job_id: str
    request_key: str
    username: str
    platform: str
    time_class: str
    max_games: int
    status: str = "queued"
    progress_percent: int = 0
    stage: str = "queued"
    message: str = "대기 중"
    total_games: int = 0
    analyzed_games: int = 0
    error: Optional[str] = None
    error_status: int = 500
    error_headers: dict[str, str] | None = None
    result: Any = None
    finished: asyncio.Event = field(default_factory=asyncio.Event)
    cancel_event: threading.Event = field(default_factory=threading.Event)
    created_at: float = field(default_factory=time.time)
    updated_at: float = field(default_factory=time.time)

    def advance(self, percent: int, stage: str, message: str, analyzed: int, total: int) -> None:
        # An executor thread can still report progress after a timeout or cancellation.
        if self.finished.is_set():
            return
        self.status = "running"
        self.progress_percent = percent
        self.stage = stage
        self.message = message
        self.analyzed_games = analyzed
        self.total_games = total
        self.updated_at = time.time()

    def to_dict(self) -> dict:
        return {
            "job_id": self.job_id,
            "request_key": self.request_key,
            "username": self.username,
            "platform": self.platform,
            "time_class": self.time_class,
            "max_games": self.max_games,
            "status": self.status,
            "progress_percent": self.progress_percent,
            "stage": self.stage,
            "message": self.message,
            "total_games": self.total_games,
            "analyzed_games": self.analyzed_games,
            "error": self.error,
            **({} if self.status == "completed" else {"result": None}),
            "created_at": self.created_at,
            "updated_at": self.updated_at,
        }


class TacticalJobStore:
    """Owned by the event loop. Only in-flight requests and their waiters need a result."""

    def __init__(self, history_size: int = 512) -> None:
        self._active: dict[str, TacticalJob] = {}
        self._recent: OrderedDict[str, dict] = OrderedDict()
        self._history_size = history_size

    def create_job(self, request_key: str, username: str, platform: str, time_class: str, max_games: int) -> TacticalJob:
        job = TacticalJob(str(uuid.uuid4()), request_key, username, platform, time_class, max_games)
        self._recent.pop(request_key, None)
        self._active[request_key] = job
        return job

    def active(self, request_key: str) -> TacticalJob | None:
        return self._active.get(request_key)

    def last_progress(self, request_key: str) -> dict | None:
        return self._recent.get(request_key)

    def _finish(self, job: TacticalJob) -> None:
        del self._active[job.request_key]
        job.updated_at = time.time()
        self._recent[job.request_key] = job.to_dict()
        if len(self._recent) > self._history_size:
            self._recent.popitem(last=False)
        job.finished.set()

    def fail_job(
        self, job: TacticalJob, error: str, status: int = 500, headers: dict[str, str] | None = None,
    ) -> None:
        if job.finished.is_set():
            return
        job.status = "failed"
        job.cancel_event.set()
        job.error = job.message = error
        job.error_status = status
        job.error_headers = headers
        self._finish(job)

    def complete_job(self, job: TacticalJob, result: Any, total_games: int) -> None:
        if job.finished.is_set():
            return
        job.status = job.stage = "completed"
        job.progress_percent = 100
        job.message = "완료"
        job.result = result
        job.total_games = job.analyzed_games = total_games
        self._finish(job)


tactical_job_store = TacticalJobStore()
