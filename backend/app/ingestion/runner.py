import asyncio
import logging
from datetime import datetime, timezone

from apscheduler.schedulers.asyncio import AsyncIOScheduler

import app.db.models  # noqa: F401 -- registers all models on Base.metadata before mapper configuration
from app.core.config import get_settings
from app.core.logging import configure_logging
from app.db.session import AsyncSessionLocal
from app.ingestion.jobs import (
    poll_active_connections,
    poll_intervals_connections,
    poll_strava_connections,
    push_intervals_plans,
)
from app.coach_ai.jobs import run_ai_coach_round
from app.auth.sessions import purge_expired
from app.notifications.service import deliver_pending
from app.ops.heartbeat import record_beat, touch_heartbeat_file

logger = logging.getLogger("ingestion.runner")

STARTED_AT = datetime.now(timezone.utc)


async def beat(**poll_fields) -> None:
    """Refresh the container-healthcheck file and the DB heartbeat. A DB
    hiccup is logged, not fatal: the next beat retries.
    """
    touch_heartbeat_file()
    try:
        async with AsyncSessionLocal() as db:
            await record_beat(db, started_at=STARTED_AT, **poll_fields)
    except Exception:
        logger.exception("Could not record the worker heartbeat")


async def poll_and_record() -> None:
    started = datetime.now(timezone.utc)
    try:
        result = await poll_active_connections()
    except Exception as exc:
        logger.exception("Polling run failed")
        await beat(
            poll=True,
            poll_started_at=started,
            poll_finished_at=datetime.now(timezone.utc),
            error=f"{type(exc).__name__}: {exc}"[:500],
        )
        return
    await beat(
        poll=True,
        poll_started_at=started,
        poll_finished_at=datetime.now(timezone.utc),
        connections=result.connections,
        failures=result.failures,
        error=result.last_error,
    )


async def sync_intervals() -> None:
    try:
        await poll_intervals_connections()
    except Exception:
        logger.exception("Intervals.icu sync run failed")


async def push_plans() -> None:
    try:
        await push_intervals_plans()
    except Exception:
        logger.exception("Pushing plans to Intervals.icu failed")


async def sync_strava() -> None:
    if not (get_settings().strava_client_id and get_settings().strava_client_secret):
        return
    try:
        await poll_strava_connections()
    except Exception:
        logger.exception("Strava sync run failed")


async def send_notifications() -> None:
    try:
        async with AsyncSessionLocal() as db:
            await deliver_pending(db)
    except Exception:
        logger.exception("Sending notifications failed")


async def ai_coach() -> None:
    try:
        await run_ai_coach_round()
    except Exception:
        logger.exception("AI coach round failed")


async def purge_refresh_tokens() -> None:
    try:
        async with AsyncSessionLocal() as db:
            await purge_expired(db)
    except Exception:
        logger.exception("Purging expired refresh tokens failed")


async def main() -> None:
    configure_logging()
    settings = get_settings()
    scheduler = AsyncIOScheduler()
    scheduler.add_job(
        poll_and_record,
        "interval",
        minutes=settings.sqorz_poll_interval_minutes,
        jitter=60,
        # A slow poll must not pile up behind itself.
        max_instances=1,
        coalesce=True,
    )
    scheduler.add_job(
        sync_intervals,
        "interval",
        minutes=settings.intervals_poll_interval_minutes,
        jitter=120,
        max_instances=1,
        coalesce=True,
    )
    scheduler.add_job(
        sync_strava,
        "interval",
        minutes=settings.strava_poll_interval_minutes,
        jitter=300,
        max_instances=1,
        coalesce=True,
    )
    scheduler.add_job(send_notifications, "interval", seconds=60, max_instances=1, coalesce=True)
    scheduler.add_job(push_plans, "interval", seconds=60, max_instances=1, coalesce=True)
    # Weekly reports at each athlete's chosen hour, and missed-session replans.
    scheduler.add_job(ai_coach, "interval", minutes=15, max_instances=1, coalesce=True)
    scheduler.add_job(purge_refresh_tokens, "interval", hours=24, max_instances=1, coalesce=True)
    scheduler.add_job(beat, "interval", seconds=60)
    scheduler.start()
    logger.info(
        "Sqorz ingestion worker started (interval=%d min)", settings.sqorz_poll_interval_minutes
    )

    touch_heartbeat_file()
    # Run once immediately on startup, then let the interval trigger take over.
    await poll_and_record()

    try:
        await asyncio.Event().wait()
    except (KeyboardInterrupt, SystemExit):
        pass
    finally:
        scheduler.shutdown()


if __name__ == "__main__":
    asyncio.run(main())
