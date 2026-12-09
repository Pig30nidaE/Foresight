"""Short-lived reuse of UCI processes, never of previous review results."""
from __future__ import annotations

import os
import shutil
import threading

from app.ml.review_engine import ReviewEngine


EngineKey = tuple[str, int, int, int, int, int, int, int]


def review_engine_key(executable: str, threads: int, hash_mb: int, capacity: int) -> EngineKey:
    path = shutil.which(executable) or executable
    stat = os.stat(path)
    return (path, threads, hash_mb, capacity, stat.st_dev, stat.st_ino, stat.st_mtime_ns, stat.st_size)


class ReviewEnginePool:
    """Only idle engines are shared; a review owns each borrowed process exclusively."""

    def __init__(self, idle_seconds: float) -> None:
        self._idle_seconds = idle_seconds
        self._lock = threading.Lock()
        self._idle: list[ReviewEngine] = []
        self._key: EngineKey | None = None
        self._timer: threading.Timer | None = None
        self._expiry_token: object | None = None
        self._closed = False
        self._reused_count = 0

    @property
    def reused_count(self) -> int:
        with self._lock:
            return self._reused_count

    def _cancel_timer(self) -> None:
        if self._timer is not None:
            self._timer.cancel()
            self._timer = None
        self._expiry_token = None

    def _detach(self) -> list[ReviewEngine]:
        self._cancel_timer()
        engines, self._idle = self._idle, []
        self._key = None
        return engines

    @staticmethod
    def _close_engines(engines: list[ReviewEngine]) -> None:
        for engine in engines:
            engine.close()

    def _expire(self, token: object) -> None:
        with self._lock:
            if self._expiry_token is not token:
                return
            engines = self._detach()
        self._close_engines(engines)

    def take(self, key: EngineKey, count: int) -> list[ReviewEngine]:
        borrowed: list[ReviewEngine] = []
        discarded: list[ReviewEngine] = []
        with self._lock:
            if self._closed:
                return borrowed
            if self._key != key:
                discarded = self._detach()
            else:
                while self._idle and len(borrowed) < count:
                    engine = self._idle.pop()
                    (discarded if engine.returncode.done() else borrowed).append(engine)
                if not self._idle:
                    self._detach()
                self._reused_count += len(borrowed)
        self._close_engines(discarded)
        return borrowed

    def release(self, key: EngineKey, engines: list[ReviewEngine], capacity: int) -> None:
        discarded: list[ReviewEngine] = []
        with self._lock:
            if self._closed or self._idle_seconds <= 0:
                discarded = engines
            else:
                if self._key != key:
                    discarded = self._detach()
                    self._key = key
                for engine in engines:
                    if engine.returncode.done() or len(self._idle) >= capacity:
                        discarded.append(engine)
                    else:
                        self._idle.append(engine)
                if self._idle:
                    self._cancel_timer()
                    token = self._expiry_token = object()
                    self._timer = threading.Timer(self._idle_seconds, self._expire, args=(token,))
                    self._timer.daemon = True
                    self._timer.start()
        self._close_engines(discarded)

    def close(self) -> None:
        with self._lock:
            self._closed = True
            engines = self._detach()
        self._close_engines(engines)
