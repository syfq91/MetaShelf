"""Background scheduler for cron-based rescans and optional filesystem watching."""

from __future__ import annotations

import asyncio
import contextlib
import logging
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from watchfiles import awatch

from metashelf.db.models import Job, Library
from metashelf.domain.models import JobStatus, JobType
from metashelf.jobs.queue import enqueue_scan_library_job
from metashelf.services.fs import path_exists, resolve_path

logger = logging.getLogger(__name__)


_CRON_ALIASES = {
    "@hourly": 3600,
    "@daily": 86400,
    "@weekly": 604800,
    "@monthly": 2592000,
    "@yearly": 31536000,
    "@annually": 31536000,
}


def _step_seconds(field: str, unit: int) -> int | None:
    if not field.startswith("*/"):
        return None
    step = field[2:]
    if not step.isdigit() or int(step) <= 0:
        return None
    return int(step) * unit


def _calendar_interval(
    minute: str,
    hour: str,
    dom: str,
    dow: str,
) -> int | None:
    if not (minute.isdigit() and hour.isdigit()):
        return None
    if dom.isdigit() and dow == "*":
        return 2592000  # monthly
    if dom == "*" and dow.isdigit():
        return 604800  # weekly
    return None


def parse_cron_interval_seconds(cron_expr: str) -> int | None:
    """Parse common 5-field cron expressions or @aliases into an approximate interval in seconds.

    Supports step patterns (``*/15 * * * *``), fixed times (``0 3 * * *``), weekly
    schedules (``0 3 * * 1``), and monthly schedules (``0 3 1 * *``). Anything else
    returns ``None`` so callers can reject it at save time instead of silently
    never scanning.
    """
    expr = cron_expr.strip()
    if not expr:
        return None
    if expr in _CRON_ALIASES:
        return _CRON_ALIASES[expr]

    parts = expr.split()
    if len(parts) != 5:
        return None
    minute, hour, dom, month, dow = parts
    if month != "*" or (dom != "*" and dow != "*"):
        return None

    calendar = _calendar_interval(minute, hour, dom, dow)
    if calendar is not None:
        return calendar

    if hour == "*" and minute.startswith("*/"):
        return _step_seconds(minute, 60)
    if minute.isdigit() and hour.startswith("*/"):
        return _step_seconds(hour, 3600)
    if minute.isdigit() and hour == "*":
        return 3600
    if minute.isdigit() and hour.isdigit():
        return 86400
    return None


def _job_library_predicate(library_id: int) -> Any:
    """SQL predicate matching scan jobs whose JSON payload targets ``library_id``."""
    return func.json_extract(Job.payload_json, "$.library_id") == library_id


async def _has_active_scan_job(session: AsyncSession, library_id: int) -> bool:
    found = await session.scalar(
        select(Job.id)
        .where(
            Job.type == JobType.SCAN_LIBRARY.value,
            Job.status.in_([JobStatus.PENDING.value, JobStatus.RUNNING.value]),
            _job_library_predicate(library_id),
        )
        .limit(1)
    )
    return found is not None


async def _last_scan_time(session: AsyncSession, library_id: int) -> datetime | None:
    job = await session.scalar(
        select(Job)
        .where(Job.type == JobType.SCAN_LIBRARY.value, _job_library_predicate(library_id))
        .order_by(Job.id.desc())
        .limit(1)
    )
    if job is None:
        return None
    dt = job.finished_at or job.created_at
    if dt.tzinfo is None:
        return dt.replace(tzinfo=UTC)
    return dt


class LibraryScheduler:
    """Periodically checks libraries with `scan_cron` and enqueues `scan_library` jobs."""

    def __init__(
        self,
        session_factory: async_sessionmaker[AsyncSession],
        poll_interval: float = 60.0,
    ) -> None:
        self._session_factory = session_factory
        self._poll_interval = poll_interval
        self._task: asyncio.Task[None] | None = None
        self._stop_event = asyncio.Event()

    async def tick(self, now: datetime | None = None) -> list[int]:
        """Check all enabled libraries with a cron schedule and enqueue due scans."""
        current = now or datetime.now(UTC)
        enqueued_ids: list[int] = []
        async with self._session_factory() as session:
            libraries = list(
                (await session.scalars(select(Library).where(Library.enabled.is_(True)))).all()
            )
            for lib in libraries:
                interval = parse_cron_interval_seconds(lib.scan_cron or "")
                if interval is None:
                    continue
                if await _has_active_scan_job(session, lib.id):
                    continue
                last_run = await _last_scan_time(session, lib.id)
                if last_run is None or (current - last_run).total_seconds() >= interval:
                    job = await enqueue_scan_library_job(session, lib.id)
                    if job is not None:
                        enqueued_ids.append(lib.id)
        return enqueued_ids

    async def start(self) -> None:
        if self._task is None:
            self._stop_event.clear()
            self._task = asyncio.create_task(self._loop())

    async def stop(self) -> None:
        self._stop_event.set()
        if self._task is not None:
            self._task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._task
            self._task = None

    async def _loop(self) -> None:
        while not self._stop_event.is_set():
            try:
                await self.tick()
            except Exception:
                logger.exception("Scheduler tick failed")
            with contextlib.suppress(TimeoutError):
                await asyncio.wait_for(self._stop_event.wait(), timeout=self._poll_interval)


class LibraryWatcher:
    """Optional filesystem watcher that enqueues library scans on disk changes."""

    def __init__(
        self,
        session_factory: async_sessionmaker[AsyncSession],
        debounce_ms: int = 2000,
    ) -> None:
        self._session_factory = session_factory
        self._debounce_ms = debounce_ms
        self._task: asyncio.Task[None] | None = None
        self._stop_event = asyncio.Event()

    async def start(self) -> None:
        if self._task is None:
            self._stop_event.clear()
            self._task = asyncio.create_task(self._loop())

    async def stop(self) -> None:
        self._stop_event.set()
        if self._task is not None:
            self._task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._task
            self._task = None

    async def _load_roots(self) -> list[tuple[int, Path]]:
        async with self._session_factory() as session:
            libraries = list(
                (await session.scalars(select(Library).where(Library.enabled.is_(True)))).all()
            )
        roots: list[tuple[int, Path]] = []
        for lib in libraries:
            if await path_exists(lib.root_path):
                roots.append((lib.id, await resolve_path(lib.root_path)))
        return roots

    async def _loop(self) -> None:
        # Reload roots on every watch session and restart after failures so
        # libraries added/removed at runtime are picked up without a restart.
        while not self._stop_event.is_set():
            try:
                roots = await self._load_roots()
                if not roots:
                    with contextlib.suppress(TimeoutError):
                        await asyncio.wait_for(self._stop_event.wait(), timeout=5.0)
                    continue
                watch_paths = [str(path) for _, path in roots]
                async for changes in awatch(
                    *watch_paths,
                    stop_event=self._stop_event,
                    debounce=self._debounce_ms,
                ):
                    changed_paths = [await resolve_path(p) for _, p in changes]
                    async with self._session_factory() as session:
                        for lib_id, root_path in roots:
                            if any(
                                cp == root_path or root_path in cp.parents for cp in changed_paths
                            ):
                                await enqueue_scan_library_job(session, lib_id)
            except asyncio.CancelledError:
                raise
            except Exception:
                logger.exception("Filesystem watcher failed; restarting")
                with contextlib.suppress(TimeoutError):
                    await asyncio.wait_for(self._stop_event.wait(), timeout=5.0)
