"""Operator commands for imported activities, run on the server:

    python -m app.activities.cli recompute-metrics [--athlete ATHLETE_ID]

Rebuilds the power curve, normalized power, graded speed, best efforts,
maximum speed/cadence and training stress of every activity with stored
samples (or just one athlete's),
and re-scores those without (summaries: heart rate or RPE).
Metrics are computed on import and TSS follows FTP / threshold-pace / LTHR
changes by itself, so this is for backfilling after a change to how they are
computed (runs imported before running metrics existed need it once).

    python -m app.activities.cli reclassify [--athlete ATHLETE_ID]

Re-derives every activity's type (cycling, indoor, track, strength…) from its
source, re-reading stored FIT originals for their sub-sport (which rows
imported before types existed don't carry). Types the athlete chose are kept.
"""

import argparse
import asyncio
import uuid

from sqlalchemy import select

import app.db.models  # noqa: F401 -- registers all models on Base.metadata
from app.activities import storage
from app.activities.kinds import refresh_type, source_sport
from app.activities.metrics_service import rebuild_metrics, rescore
from app.activities.models import Activity
from app.activities.parsers import ActivityParseError, parse_activity_file
from app.db.session import AsyncSessionLocal


async def _recompute_metrics(athlete_id: uuid.UUID | None) -> int:
    rebuilt = rescored = 0
    async with AsyncSessionLocal() as db:
        query = select(Activity)
        if athlete_id is not None:
            query = query.where(Activity.athlete_id == athlete_id)
        for activity in list(await db.scalars(query)):
            if await rebuild_metrics(db, activity):
                rebuilt += 1
            else:
                await rescore(db, activity)  # no samples (a summary): heart rate or RPE only
                rescored += 1
        await db.commit()
    print(f"Recomputed metrics for {rebuilt} activities, re-scored {rescored} without samples.")
    return 0


async def _reclassify(athlete_id: uuid.UUID | None) -> int:
    changed = 0
    async with AsyncSessionLocal() as db:
        query = select(Activity)
        if athlete_id is not None:
            query = query.where(Activity.athlete_id == athlete_id)
        for activity in list(await db.scalars(query)):
            if activity.file_path and activity.file_format == "fit":
                try:
                    content = await asyncio.to_thread(storage.read_original, activity.file_path)
                    parsed = await asyncio.to_thread(parse_activity_file, content)
                except (OSError, ActivityParseError) as exc:
                    print(f"  {activity.id}: original unreadable ({exc}), type from the stored sport")
                else:
                    activity.sport = source_sport(parsed.sport, activity.sport)
            before = activity.activity_type
            refresh_type(activity)
            if activity.activity_type != before:
                changed += 1
                await rescore(db, activity)
        await db.commit()
    print(f"Reclassified {changed} activities.")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(prog="python -m app.activities.cli")
    commands = parser.add_subparsers(dest="command", required=True)
    recompute = commands.add_parser("recompute-metrics", help="rebuild power curves, graded speed, best efforts and TSS")
    recompute.add_argument("--athlete", type=uuid.UUID, help="only this athlete (default: everyone)")
    reclassify = commands.add_parser("reclassify", help="re-derive activity types from their source")
    reclassify.add_argument("--athlete", type=uuid.UUID, help="only this athlete (default: everyone)")
    args = parser.parse_args()
    if args.command == "reclassify":
        return asyncio.run(_reclassify(args.athlete))
    return asyncio.run(_recompute_metrics(args.athlete))


if __name__ == "__main__":
    raise SystemExit(main())
