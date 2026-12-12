"""Tests for scheduled library rescans and optional filesystem watcher."""

import asyncio
from datetime import UTC, datetime, timedelta
from pathlib import Path

from sqlalchemy import select

from metashelf.db.models import Job, Library
from metashelf.db.session import (
    create_async_engine_with_wal,
    create_session_factory,
    run_migrations,
)
from metashelf.jobs.scheduler import LibraryScheduler, parse_cron_interval_seconds


def test_parse_cron_interval_seconds() -> None:
    assert parse_cron_interval_seconds("") is None
    assert parse_cron_interval_seconds("invalid") is None
    assert parse_cron_interval_seconds("*/15 * * * *") == 900
    assert parse_cron_interval_seconds("0 */6 * * *") == 21600
    assert parse_cron_interval_seconds("0 3 * * *") == 86400
    assert parse_cron_interval_seconds("@hourly") == 3600
    assert parse_cron_interval_seconds("@daily") == 86400


async def test_scheduler_tick_enqueues_due_libraries_without_duplicates(tmp_path: Path) -> None:
    root1 = tmp_path / "movies1"
    root2 = tmp_path / "movies2"
    root3 = tmp_path / "movies3"
    root1.mkdir()
    root2.mkdir()
    root3.mkdir()
    database_url = f"sqlite+aiosqlite:///{tmp_path / 'scheduler.sqlite'}"
    run_migrations(database_url)
    engine = create_async_engine_with_wal(database_url)
    session_factory = create_session_factory(engine)
    try:
        async with session_factory() as session:
            lib_due = Library(
                name="Due",
                type="movie",
                root_path=str(root1),
                enabled=True,
                scan_cron="*/5 * * * *",
            )
            lib_disabled = Library(
                name="Disabled",
                type="movie",
                root_path=str(root2),
                enabled=False,
                scan_cron="*/5 * * * *",
            )
            lib_no_cron = Library(
                name="Manual",
                type="movie",
                root_path=str(root3),
                enabled=True,
                scan_cron=None,
            )
            session.add_all([lib_due, lib_disabled, lib_no_cron])
            await session.commit()
            due_id = lib_due.id

        scheduler = LibraryScheduler(session_factory)
        now = datetime.now(UTC)

        # First tick enqueues due library
        enqueued_1 = await scheduler.tick(now=now)
        assert enqueued_1 == [due_id]

        # Second immediate tick does NOT duplicate pending job
        enqueued_2 = await scheduler.tick(now=now + timedelta(minutes=10))
        assert enqueued_2 == []

        # Mark job done in the past -> next tick after interval enqueues again
        async with session_factory() as session:
            jobs = list((await session.scalars(select(Job))).all())
            assert len(jobs) == 1
            jobs[0].status = "done"
            jobs[0].created_at = now - timedelta(minutes=10)
            jobs[0].finished_at = now - timedelta(minutes=10)
            await session.commit()

        enqueued_3 = await scheduler.tick(now=now)
        assert enqueued_3 == [due_id]
    finally:
        await engine.dispose()


async def test_concurrent_scheduler_ticks_enqueue_a_single_job(tmp_path: Path) -> None:
    library_root = tmp_path / "movies"
    library_root.mkdir()
    database_url = f"sqlite+aiosqlite:///{tmp_path / 'concurrent.sqlite'}"
    run_migrations(database_url)
    engine = create_async_engine_with_wal(database_url)
    session_factory = create_session_factory(engine)
    try:
        async with session_factory() as session:
            session.add(
                Library(
                    name="Due",
                    type="movie",
                    root_path=str(library_root),
                    enabled=True,
                    scan_cron="*/5 * * * *",
                )
            )
            await session.commit()

        scheduler = LibraryScheduler(session_factory)
        await asyncio.gather(*(scheduler.tick(now=datetime.now(UTC)) for _ in range(5)))

        async with session_factory() as session:
            jobs = list((await session.scalars(select(Job))).all())
        assert len(jobs) == 1
    finally:
        await engine.dispose()
