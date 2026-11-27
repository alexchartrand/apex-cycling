"""Whole-account operations: "export my data" and "delete my account".

Both walk every table holding a user's or their athlete's rows. **Any new
table with a user_id/athlete_id (or hanging off one) must be added to both
`build_export` and `delete_account`** — `tests/test_account.py` checks the
deletion leaves no row pointing at the user or athlete.
"""

import csv
import io
import json
import uuid
import zipfile
from collections.abc import Sequence
from datetime import date, datetime, timezone
from typing import Any

from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.activities import streams
from app.activities.models import Activity, ActivityBestEffort, ActivityPowerCurve, ActivityStream
from app.activities.storage import delete_originals_after_commit
from app.aero.models import AeroTest
from app.athletes.models import Athlete, AthleteClub, AthleteLift, AthleteMetric, CoachAthlete
from app.auth.models import PasswordResetToken, RefreshToken, User
from app.clubs.models import ClubInvite, ClubMembership
from app.coach_ai.models import (
    AiCoachAccess,
    AiCoachProfile,
    AiConversation,
    AiMessage,
    AiProposal,
    AiReport,
    AiUsage,
)
from app.clubs.service import delete_empty_clubs_of
from app.connections.models import DataSourceConnection, IngestionRun, RawSnapshot, TransponderAssignment
from app.db.base import Base
from app.equipment.models import Bike, GearSetup
from app.goals.models import Goal
from app.notifications.models import Notification, NotificationPreference, PushSubscription
from app.planning.models import IntervalsPlanEvent, PlannedSession
from app.training_plans.models import TrainingPlan
from app.workouts.models import Workout
from app.seasons.models import CalendarFeed, Competition, Season
from app.training.models import (
    EventClass,
    EventTrack,
    LapSegmentTime,
    ManualResult,
    PersonalRecord,
    SessionComment,
    SessionCommentRead,
    Track,
    TrackLoop,
    TrainingEvent,
    TrainingLap,
)

# Never exported: secrets, and other people's/opaque bookkeeping.
_EXCLUDED_COLUMNS = {"hashed_password", "credentials", "credentials_changed_at"}


def _plain(value: Any) -> Any:
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    if isinstance(value, uuid.UUID):
        return str(value)
    if hasattr(value, "value"):  # enums
        return value.value
    if isinstance(value, list):  # e.g. session tags
        return json.dumps(value, ensure_ascii=False)
    return value


def _row_dict(row: Base) -> dict[str, Any]:
    return {
        column.key: _plain(getattr(row, column.key))
        for column in row.__table__.columns
        if column.key not in _EXCLUDED_COLUMNS
    }


def _csv(model: type[Base], rows: Sequence[Base]) -> str:
    columns = [c.key for c in model.__table__.columns if c.key not in _EXCLUDED_COLUMNS]
    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, fieldnames=columns)
    writer.writeheader()
    for row in rows:
        writer.writerow(_row_dict(row))
    return buffer.getvalue()


async def _self_athlete(db: AsyncSession, user: User) -> Athlete | None:
    return await db.scalar(select(Athlete).where(Athlete.user_id == user.id))


async def build_export(db: AsyncSession, user: User) -> bytes:
    """A zip with account.json (user + athlete profile) and one CSV per
    table of the athlete's data, plus the track/loop definitions it
    references so lap splits are readable on their own."""
    athlete = await _self_athlete(db, user)
    files: dict[str, str] = {}

    account = {"exported_at": datetime.now(timezone.utc).isoformat(), "user": _row_dict(user)}
    account["athlete"] = _row_dict(athlete) if athlete else None
    files["account.json"] = json.dumps(account, indent=2, ensure_ascii=False)

    if athlete is not None:
        events = list(await db.scalars(select(TrainingEvent).where(TrainingEvent.athlete_id == athlete.id)))
        event_ids = [e.id for e in events]
        event_tracks = list(await db.scalars(select(EventTrack).where(EventTrack.training_event_id.in_(event_ids))))
        laps = list(await db.scalars(select(TrainingLap).where(TrainingLap.athlete_id == athlete.id)))
        segments = list(
            await db.scalars(
                select(LapSegmentTime).where(LapSegmentTime.training_lap_id.in_([lap.id for lap in laps]))
            )
        )
        track_ids = {et.track_id for et in event_tracks}
        tables: list[tuple[str, type[Base], Sequence[Base]]] = [
            (
                "metrics.csv",
                AthleteMetric,
                list(
                    await db.scalars(
                        select(AthleteMetric)
                        .where(AthleteMetric.athlete_id == athlete.id)
                        .order_by(AthleteMetric.effective_date)
                    )
                ),
            ),
            (
                "lifts.csv",
                AthleteLift,
                list(
                    await db.scalars(
                        select(AthleteLift)
                        .where(AthleteLift.athlete_id == athlete.id)
                        .order_by(AthleteLift.effective_date, AthleteLift.lift_key)
                    )
                ),
            ),
            ("sessions.csv", TrainingEvent, events),
            (
                "session_classes.csv",
                EventClass,
                list(await db.scalars(select(EventClass).where(EventClass.training_event_id.in_(event_ids)))),
            ),
            ("session_tracks.csv", EventTrack, event_tracks),
            (
                "session_comments.csv",
                SessionComment,
                list(
                    await db.scalars(
                        select(SessionComment)
                        .where(SessionComment.training_event_id.in_(event_ids))
                        .order_by(SessionComment.created_at)
                    )
                ),
            ),
            ("laps.csv", TrainingLap, laps),
            ("lap_splits.csv", LapSegmentTime, segments),
            (
                "records.csv",
                PersonalRecord,
                list(await db.scalars(select(PersonalRecord).where(PersonalRecord.athlete_id == athlete.id))),
            ),
            (
                "manual_results.csv",
                ManualResult,
                list(
                    await db.scalars(
                        select(ManualResult)
                        .where(ManualResult.athlete_id == athlete.id)
                        .order_by(ManualResult.achieved_on)
                    )
                ),
            ),
            (
                "club_memberships.csv",
                ClubMembership,
                list(await db.scalars(select(ClubMembership).where(ClubMembership.user_id == user.id))),
            ),
            (
                "aero_tests.csv",
                AeroTest,
                list(
                    await db.scalars(
                        select(AeroTest).where(AeroTest.athlete_id == athlete.id).order_by(AeroTest.created_at)
                    )
                ),
            ),
            (
                "bikes.csv",
                Bike,
                list(await db.scalars(select(Bike).where(Bike.athlete_id == athlete.id).order_by(Bike.created_at))),
            ),
            (
                "gear_setups.csv",
                GearSetup,
                list(
                    await db.scalars(
                        select(GearSetup).where(GearSetup.athlete_id == athlete.id).order_by(GearSetup.created_at)
                    )
                ),
            ),
            (
                "goals.csv",
                Goal,
                list(await db.scalars(select(Goal).where(Goal.athlete_id == athlete.id).order_by(Goal.target_date))),
            ),
            (
                "training_plans.csv",
                TrainingPlan,
                list(
                    await db.scalars(
                        select(TrainingPlan)
                        .where(TrainingPlan.athlete_id == athlete.id)
                        .order_by(TrainingPlan.start_date)
                    )
                ),
            ),
            (
                "planned_sessions.csv",
                PlannedSession,
                list(
                    await db.scalars(
                        select(PlannedSession)
                        .where(PlannedSession.athlete_id == athlete.id)
                        .order_by(PlannedSession.planned_date)
                    )
                ),
            ),
            (
                "intervals_plan_events.csv",
                IntervalsPlanEvent,
                list(
                    await db.scalars(
                        select(IntervalsPlanEvent)
                        .where(IntervalsPlanEvent.athlete_id == athlete.id)
                        .order_by(IntervalsPlanEvent.created_at)
                    )
                ),
            ),
            (
                "seasons.csv",
                Season,
                list(await db.scalars(select(Season).where(Season.athlete_id == athlete.id).order_by(Season.start_date))),
            ),
            (
                "competitions.csv",
                Competition,
                list(
                    await db.scalars(
                        select(Competition)
                        .where(Competition.athlete_id == athlete.id)
                        .order_by(Competition.competition_date)
                    )
                ),
            ),
            ("tracks.csv", Track, list(await db.scalars(select(Track).where(Track.id.in_(track_ids))))),
            (
                "track_loops.csv",
                TrackLoop,
                list(await db.scalars(select(TrackLoop).where(TrackLoop.track_id.in_(track_ids)))),
            ),
            (
                "transponders.csv",
                TransponderAssignment,
                list(
                    await db.scalars(
                        select(TransponderAssignment).where(TransponderAssignment.athlete_id == athlete.id)
                    )
                ),
            ),
        ]
        for filename, model, rows in tables:
            files[filename] = _csv(model, rows)
        await _add_activities(db, athlete, files)
        await _add_ai_coach(db, athlete, files)

    files["workouts.csv"] = _csv(
        Workout,
        list(await db.scalars(select(Workout).where(Workout.owner_user_id == user.id).order_by(Workout.created_at))),
    )
    files["notifications.csv"] = _csv(
        Notification,
        list(await db.scalars(select(Notification).where(Notification.user_id == user.id).order_by(Notification.created_at))),
    )
    preferences = await db.scalar(select(NotificationPreference).where(NotificationPreference.user_id == user.id))
    files["notification_preferences.json"] = json.dumps(
        preferences.prefs if preferences else {}, indent=2, ensure_ascii=False
    )

    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for filename, content in files.items():
            archive.writestr(filename, content)
    return buffer.getvalue()


async def _add_activities(db: AsyncSession, athlete: Athlete, files: dict[str, str]) -> None:
    """activities.csv plus one `activity_data/<id>.csv` of samples each. The
    original uploaded files are not included: they hold nothing the samples
    don't, and can be large."""
    activities = list(
        await db.scalars(select(Activity).where(Activity.athlete_id == athlete.id).order_by(Activity.start_time))
    )
    files["activities.csv"] = _csv(Activity, activities)
    activity_ids = [a.id for a in activities]
    curves = list(
        await db.scalars(
            select(ActivityPowerCurve)
            .where(ActivityPowerCurve.activity_id.in_(activity_ids))
            .order_by(ActivityPowerCurve.activity_id, ActivityPowerCurve.duration_s)
        )
    )
    files["activity_power_curves.csv"] = _csv(ActivityPowerCurve, curves)
    efforts = list(
        await db.scalars(
            select(ActivityBestEffort)
            .where(ActivityBestEffort.activity_id.in_(activity_ids))
            .order_by(ActivityBestEffort.activity_id, ActivityBestEffort.distance_key)
        )
    )
    files["activity_best_efforts.csv"] = _csv(ActivityBestEffort, efforts)
    for stream in await db.scalars(select(ActivityStream).where(ActivityStream.activity_id.in_(activity_ids))):
        columns = {
            channel: streams.unpack(channel, blob)
            for channel in streams.CHANNELS
            if (blob := getattr(stream, channel)) is not None
        }
        buffer = io.StringIO()
        writer = csv.writer(buffer)
        writer.writerow(columns)
        for row in zip(*columns.values()):
            writer.writerow("" if value is None else value for value in row)
        files[f"activity_data/{stream.activity_id}.csv"] = buffer.getvalue()


async def _add_ai_coach(db: AsyncSession, athlete: Athlete, files: dict[str, str]) -> None:
    """The AI coach's records: access/consent, intake, every conversation
    message (the tool traffic included: it is what was sent to the model),
    proposals, reports and token usage."""
    conversations = list(
        await db.scalars(
            select(AiConversation).where(AiConversation.athlete_id == athlete.id).order_by(AiConversation.created_at)
        )
    )
    messages = list(
        await db.scalars(
            select(AiMessage)
            .where(AiMessage.conversation_id.in_([c.id for c in conversations]))
            .order_by(AiMessage.conversation_id, AiMessage.seq)
        )
    )
    by_athlete = (
        ("ai_coach_access.csv", AiCoachAccess),
        ("ai_coach_profile.csv", AiCoachProfile),
        ("ai_proposals.csv", AiProposal),
        ("ai_reports.csv", AiReport),
        ("ai_usage.csv", AiUsage),
    )
    for filename, model in by_athlete:
        rows = list(await db.scalars(select(model).where(model.athlete_id == athlete.id).order_by(model.created_at)))
        files[filename] = _csv(model, rows)
    files["ai_conversations.csv"] = _csv(AiConversation, conversations)
    files["ai_messages.csv"] = _csv(AiMessage, messages)


async def _delete_ai_coach(db: AsyncSession, athlete_id: uuid.UUID) -> None:
    conversation_ids = select(AiConversation.id).where(AiConversation.athlete_id == athlete_id)
    await db.execute(delete(AiReport).where(AiReport.athlete_id == athlete_id))
    await db.execute(delete(AiProposal).where(AiProposal.athlete_id == athlete_id))
    await db.execute(delete(AiMessage).where(AiMessage.conversation_id.in_(conversation_ids)))
    await db.execute(delete(AiConversation).where(AiConversation.athlete_id == athlete_id))
    await db.execute(delete(AiCoachProfile).where(AiCoachProfile.athlete_id == athlete_id))
    await db.execute(delete(AiUsage).where(AiUsage.athlete_id == athlete_id))
    await db.execute(delete(AiCoachAccess).where(AiCoachAccess.athlete_id == athlete_id))


async def delete_athlete(db: AsyncSession, athlete: Athlete) -> None:
    """Deletes an athlete profile and everything hanging off it: training
    data, imported activities, records, metrics, transponder assignments,
    personal connections and coach links. Shared rows stay (sqorz connections and their snapshots,
    tracks). Doesn't commit."""
    await _delete_ai_coach(db, athlete.id)
    # Plans first (they point at sessions and activities), then imported
    # activities (they point at sessions): rows now, original files once the deletion commits.
    await db.execute(delete(IntervalsPlanEvent).where(IntervalsPlanEvent.athlete_id == athlete.id))
    await db.execute(delete(PlannedSession).where(PlannedSession.athlete_id == athlete.id))
    await db.execute(delete(TrainingPlan).where(TrainingPlan.athlete_id == athlete.id))  # they point at goals and races
    activity_ids = select(Activity.id).where(Activity.athlete_id == athlete.id)
    delete_originals_after_commit(
        db,
        list(
            await db.scalars(
                select(Activity.file_path).where(Activity.athlete_id == athlete.id, Activity.file_path.is_not(None))
            )
        ),
    )
    await db.execute(delete(ActivityPowerCurve).where(ActivityPowerCurve.activity_id.in_(activity_ids)))
    await db.execute(delete(ActivityBestEffort).where(ActivityBestEffort.activity_id.in_(activity_ids)))
    await db.execute(delete(ActivityStream).where(ActivityStream.activity_id.in_(activity_ids)))
    await db.execute(delete(Activity).where(Activity.athlete_id == athlete.id))

    await db.execute(delete(AeroTest).where(AeroTest.athlete_id == athlete.id))  # they point at sessions too
    event_ids = select(TrainingEvent.id).where(TrainingEvent.athlete_id == athlete.id)
    lap_ids = select(TrainingLap.id).where(TrainingLap.athlete_id == athlete.id)
    await db.execute(delete(SessionComment).where(SessionComment.training_event_id.in_(event_ids)))
    await db.execute(delete(SessionCommentRead).where(SessionCommentRead.training_event_id.in_(event_ids)))
    await db.execute(delete(PersonalRecord).where(PersonalRecord.athlete_id == athlete.id))
    await db.execute(delete(ManualResult).where(ManualResult.athlete_id == athlete.id))
    await db.execute(delete(LapSegmentTime).where(LapSegmentTime.training_lap_id.in_(lap_ids)))
    await db.execute(delete(TrainingLap).where(TrainingLap.athlete_id == athlete.id))
    await db.execute(delete(EventTrack).where(EventTrack.training_event_id.in_(event_ids)))
    await db.execute(delete(EventClass).where(EventClass.training_event_id.in_(event_ids)))
    await db.execute(delete(TrainingEvent).where(TrainingEvent.athlete_id == athlete.id))
    await db.execute(delete(Competition).where(Competition.athlete_id == athlete.id))  # they point at goals
    await db.execute(delete(Season).where(Season.athlete_id == athlete.id))
    await db.execute(delete(CalendarFeed).where(CalendarFeed.athlete_id == athlete.id))
    await db.execute(delete(Goal).where(Goal.athlete_id == athlete.id))
    await db.execute(delete(GearSetup).where(GearSetup.athlete_id == athlete.id))  # sessions and laps pointed at them
    await db.execute(delete(Bike).where(Bike.athlete_id == athlete.id))
    await db.execute(delete(AthleteMetric).where(AthleteMetric.athlete_id == athlete.id))
    await db.execute(delete(AthleteLift).where(AthleteLift.athlete_id == athlete.id))
    await db.execute(delete(TransponderAssignment).where(TransponderAssignment.athlete_id == athlete.id))
    # Syncs of a shared transponder stay; only the pointer to whoever asked goes.
    await db.execute(
        update(IngestionRun).where(IngestionRun.requested_for_athlete_id == athlete.id).values(requested_for_athlete_id=None)
    )
    await db.execute(delete(CoachAthlete).where(CoachAthlete.athlete_id == athlete.id))

    # Personal (non-sqorz) connections belong to the athlete outright.
    connection_ids = select(DataSourceConnection.id).where(DataSourceConnection.athlete_id == athlete.id)
    run_ids = select(IngestionRun.id).where(IngestionRun.data_source_connection_id.in_(connection_ids))
    await db.execute(delete(RawSnapshot).where(RawSnapshot.ingestion_run_id.in_(run_ids)))
    await db.execute(delete(IngestionRun).where(IngestionRun.data_source_connection_id.in_(connection_ids)))
    await db.execute(delete(DataSourceConnection).where(DataSourceConnection.athlete_id == athlete.id))
    await db.execute(delete(AthleteClub).where(AthleteClub.athlete_id == athlete.id))
    await db.execute(delete(Athlete).where(Athlete.id == athlete.id))


async def delete_account(db: AsyncSession, user: User) -> None:
    """Deletes the user, their own athlete profile and all of its data.
    Shared rows stay (sqorz transponder connections and their snapshots,
    tracks); rows other people own that merely reference this user lose
    that reference instead (e.g. a transponder assignment this user entered
    for another athlete). Doesn't commit. Callers first make sure the user
    isn't the last admin of a club that still has people in it
    (`clubs.service.clubs_left_without_admin`); clubs they alone made up are
    deleted here.
    """
    athlete = await _self_athlete(db, user)

    # What the user wrote in other people's session threads goes with them.
    await db.execute(delete(SessionComment).where(SessionComment.author_user_id == user.id))
    await db.execute(delete(SessionCommentRead).where(SessionCommentRead.user_id == user.id))
    await db.execute(delete(CoachAthlete).where(CoachAthlete.coach_user_id == user.id))
    await db.execute(
        update(CoachAthlete).where(CoachAthlete.initiated_by_user_id == user.id).values(initiated_by_user_id=None)
    )
    await delete_empty_clubs_of(db, user)
    await db.execute(delete(ClubMembership).where(ClubMembership.user_id == user.id))
    await db.execute(update(ClubInvite).where(ClubInvite.created_by_user_id == user.id).values(created_by_user_id=None))
    await db.execute(
        update(TransponderAssignment)
        .where(TransponderAssignment.created_by_user_id == user.id)
        .values(created_by_user_id=None)
    )
    await db.execute(
        update(PlannedSession).where(PlannedSession.created_by_user_id == user.id).values(created_by_user_id=None)
    )
    await db.execute(
        update(TrainingPlan).where(TrainingPlan.created_by_user_id == user.id).values(created_by_user_id=None)
    )
    # Athletes keep the plans scheduled from these workouts, minus the pointer back.
    await db.execute(
        update(PlannedSession)
        .where(PlannedSession.source_workout_id.in_(select(Workout.id).where(Workout.owner_user_id == user.id)))
        .values(source_workout_id=None)
    )
    await db.execute(delete(Workout).where(Workout.owner_user_id == user.id))
    await db.execute(delete(Notification).where(Notification.user_id == user.id))
    await db.execute(delete(NotificationPreference).where(NotificationPreference.user_id == user.id))
    await db.execute(delete(PushSubscription).where(PushSubscription.user_id == user.id))
    await db.execute(delete(PasswordResetToken).where(PasswordResetToken.user_id == user.id))
    await db.execute(delete(RefreshToken).where(RefreshToken.user_id == user.id))
    await db.execute(
        update(PasswordResetToken)
        .where(PasswordResetToken.created_by_user_id == user.id)
        .values(created_by_user_id=None)
    )
    await db.execute(
        update(AiCoachAccess).where(AiCoachAccess.approved_by_user_id == user.id).values(approved_by_user_id=None)
    )
    if athlete is not None:
        await delete_athlete(db, athlete)
    await db.execute(delete(User).where(User.id == user.id))
