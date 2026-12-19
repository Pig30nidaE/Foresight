"""Console-controlled Explorer collection, independent of draw and match execution."""
import asyncio
import calendar
import logging
import os
from contextlib import asynccontextmanager, suppress
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Literal

from filelock import FileLock, Timeout
from pydantic import AwareDatetime, BaseModel, ConfigDict, ValidationError, model_validator

from app.features.opening_tier.services.opening_tier_service import CACHE_DIR, collect_popular_openings

logger = logging.getLogger(__name__)
KST = timezone(timedelta(hours=9))


class Schedule(BaseModel):
    model_config = ConfigDict(extra="forbid")
    frequency: Literal["off", "once", "weekly", "monthly"]
    start_at: AwareDatetime | None = None

    @model_validator(mode="after")
    def check_start(self):
        if (self.frequency == "off") != (self.start_at is None):
            raise ValueError("예약을 켤 때만 시작 시각이 필요합니다.")
        return self

    def next_after(self, now: datetime) -> datetime | None:
        if self.start_at is None:
            return None
        anchor = self.start_at.astimezone(KST)
        now = now.astimezone(KST)
        if anchor > now:
            return anchor
        if self.frequency == "once":
            return None
        if self.frequency == "weekly":
            return anchor + timedelta(weeks=(now - anchor).days // 7 + 1)
        # Anchor to the original day: Jan 31 → Feb 28 → Mar 31.
        for delta in (0, 1):
            year, month = divmod(now.year * 12 + now.month - 1 + delta, 12)
            day = min(anchor.day, calendar.monthrange(year, month + 1)[1])
            date = anchor.replace(year=year, month=month + 1, day=day)
            if date > now:
                return date


class CollectionState(BaseModel):
    schedule: Schedule = Schedule(frequency="off")
    next_run_at: AwareDatetime | None = None
    status: Literal["idle", "running", "succeeded", "failed", "interrupted"] = "idle"
    trigger: Literal["manual", "scheduled"] | None = None
    started_at: AwareDatetime | None = None
    finished_at: AwareDatetime | None = None
    last_success: AwareDatetime | None = None
    result: dict | None = None

    @model_validator(mode="after")
    def check_reservation(self):
        start = self.schedule.start_at
        if (start is None) != (self.next_run_at is None):
            raise ValueError("Inconsistent collection schedule")
        if start is not None and self.next_run_at is not None:
            if self.next_run_at < start or (self.schedule.frequency == "once" and self.next_run_at != start):
                raise ValueError("Unexpected collection time")
        return self


class OpeningJobs:
    """The schedule lives on the same persistent volume as the published ranking.

    The short state lock serializes edits and claims. A separate run lock survives
    across awaits and is released by the OS even on an unclean API shutdown.
    """

    def __init__(self, directory: Path):
        self.path = directory / "opening_collection.json"
        self.timer: asyncio.Task | None = None
        self.running: asyncio.Task | None = None

    def _state_lock(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        return FileLock(str(self.path) + ".lock", timeout=0.5, thread_local=False)

    def _run_lock(self):
        return FileLock(str(self.path) + ".run.lock", timeout=0, thread_local=False)

    def _read(self) -> CollectionState:
        try:
            return CollectionState.model_validate_json(self.path.read_bytes())
        except FileNotFoundError:
            return CollectionState()

    def _write(self, state: CollectionState):
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(state.model_dump_json(), encoding="utf-8")
        tmp.replace(self.path)

    def status(self) -> CollectionState:
        state = self._read()
        if state.status == "running":
            with suppress(Timeout), self._run_lock():
                state = self._read()
                if state.status == "running":
                    state.status = "interrupted"
        return state

    def configure(self, schedule: Schedule) -> CollectionState:
        with self._state_lock():
            now = datetime.now(KST)
            if schedule.start_at and not now < schedule.start_at <= now + timedelta(days=3660):
                raise ValueError("향후 10년 이내의 예약 시각을 선택하세요.")
            state = self._read()
            state.schedule = schedule
            state.next_run_at = schedule.next_after(now)
            self._write(state)
        self._arm(state.next_run_at)
        return self.status()

    def start(self, *, scheduled: bool = False) -> CollectionState:
        lock = self._run_lock()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        lock.acquire()
        claimed = False
        try:
            with self._state_lock():
                state = self._read()
                now = datetime.now(KST)
                # Another process may have moved or cancelled this reservation.
                due = state.next_run_at is not None and state.next_run_at <= now
                if scheduled and not due:
                    return state
                if due:
                    state.next_run_at = state.schedule.next_after(now)
                    if not state.next_run_at:
                        state.schedule = Schedule(frequency="off")
                state.status = "running"
                state.trigger = "scheduled" if scheduled else "manual"
                state.started_at = now
                state.finished_at = None
                self._write(state)
            self.running = asyncio.create_task(self._collect())
            # A task cancelled before its coroutine starts still releases ownership.
            self.running.add_done_callback(lambda _: lock.release())
            claimed = True
            return state
        finally:
            if not claimed:
                lock.release()

    async def _collect(self):
        status = "interrupted"
        try:
            summary = await collect_popular_openings()
            status = "succeeded"
        except (RuntimeError, OSError, ValueError):
            logger.exception("Opening collection failed; retaining the previous ranking")
            status = "failed"
        finally:
            try:
                with self._state_lock():
                    state = self._read()
                    state.status = status
                    state.finished_at = datetime.now(KST)
                    if status == "succeeded":
                        state.result = summary
                        state.last_success = state.finished_at
                    self._write(state)
            except (OSError, ValidationError, Timeout) as exc:
                logger.error("Cannot record opening collection outcome: %s", type(exc).__name__)

    def _arm(self, when: datetime | None):
        if self.timer:
            self.timer.cancel()
        self.timer = asyncio.create_task(self._wait(when)) if when else None

    async def _wait(self, when: datetime):
        while when:
            await asyncio.sleep(max(0, (when - datetime.now(KST)).total_seconds()))
            try:
                when = self.start(scheduled=True).next_run_at
            except Timeout:
                # A manual collection is in progress. Keep this reservation, but
                # never issue concurrent or burst catch-up requests to Explorer.
                await asyncio.sleep(60)
            except (OSError, ValidationError) as exc:
                logger.error("Opening schedule stopped: %s", type(exc).__name__)
                return

    @asynccontextmanager
    async def lifespan(self):
        if os.getenv("ARENA_LOCAL_ADMIN") == "1" and len(os.getenv("ARENA_ADMIN_TOKEN", "")) >= 32:
            # A damaged operator file must neither trigger a collection nor
            # prevent the independent public API from starting.
            try:
                self._arm(self._read().next_run_at)
            except (OSError, ValidationError) as exc:
                logger.error("Opening schedule not loaded: %s", type(exc).__name__)
        try:
            yield
        finally:
            for task in (self.timer, self.running):
                if task:
                    task.cancel()
                    with suppress(asyncio.CancelledError):
                        await task
            self.timer = self.running = None


opening_jobs = OpeningJobs(CACHE_DIR)
