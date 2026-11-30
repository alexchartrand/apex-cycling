"""Persists power metrics and answers the load / power-curve questions.

The arithmetic lives in `app/analysis/metrics.py`; this module is the part
that knows about activities, FTP history, sqorz sessions and time zones.
"""

import asyncio
import uuid
from collections.abc import Collection, Sequence
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sqlalchemy import delete, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.activities import streams
from app.activities.kinds import CYCLING_TYPE_VALUES, RUNNING_TYPE_VALUES, ActivityType, is_running
from app.activities.models import Activity, ActivityBestEffort, ActivityPowerCurve, ActivitySource, ActivityStream
from app.activities.summary import gear_cadence, peak
from app.activities.schemas import (
    ActivityAnalysis,
    BestEffortPoint,
    BestEffortRead,
    CriticalSpeedRead,
    RacePredictionRead,
    RunningProfile,
    ThresholdPaceSuggestion,
    LthrSuggestion,
    CriticalPowerRead,
    CurvePoint,
    FtpSuggestion,
    PowerProfile,
    PowerCurvePoint,
    TrainingLoadDay,
    TrainingLoadRead,
    WeeklyLoad,
    WeeklyTypeLoad,
    ZoneDistribution,
)
from app.analysis import critical_power, metrics, physics, running
from app.athletes.models import Athlete, AthleteMetric
from app.athletes.service import DatedValue, metrics_as_of, metrics_at
from app.auth.models import User
from app.clubs.models import Club
from app.equipment.models import GearSetup
from app.planning.models import PlannedSession, PlanStatus
from app.training.models import TrainingEvent
from app.workouts.schemas import ftp_test_in
from app.workouts.structure import Thresholds

# Load older than this before the first day shown is left out: CTL fades with a
# 42-day time constant, so six of them (252 days) leave under 0.25 % of it.
_LOAD_HORIZON_DAYS = 6 * metrics.CTL_DAYS

# A sqorz session window longer than this is a whole-day booking, not training time.
_MAX_SESSION_S = 6 * 3600


async def athlete_timezone(db: AsyncSession, athlete: Athlete) -> ZoneInfo:
    """The club's zone: an evening ride must land on the day it was ridden, not
    on tomorrow's UTC date. With several clubs it is the one joined first; athletes
    outside a club fall back to UTC."""
    club_ids = athlete.club_ids
    name = await db.scalar(select(Club.timezone).where(Club.id == club_ids[0])) if club_ids else None
    try:
        return ZoneInfo(name or "UTC")
    except ZoneInfoNotFoundError:
        return ZoneInfo("UTC")


def local_day(moment: datetime, zone: ZoneInfo) -> date:
    return moment.astimezone(zone).date()


def visible_conditions(athlete: Athlete, viewer: User) -> list:
    """Row filters for the activities `viewer` may see of `athlete`. Strava's
    API terms only allow a user's Strava data to be shown to that user, so
    anyone else (coach, club admin) doesn't get Strava-sourced ones."""
    conditions = [Activity.athlete_id == athlete.id]
    if athlete.user_id != viewer.id:
        conditions.append(Activity.source != ActivitySource.STRAVA)
    return conditions


# --- per activity ----------------------------------------------------------


def _metric_on(metric_rows: Sequence[AthleteMetric], day: date, field: str) -> float | None:
    """The `field` value in force on `day`; before the first one was entered,
    that first one (rides older than the athlete's records still deserve a TSS
    and zones)."""
    current: DatedValue | None = metrics_as_of(list(metric_rows), day)[field]
    if current is None:
        entered = [row for row in metric_rows if getattr(row, field) is not None]
        if entered:
            return float(getattr(min(entered, key=lambda row: row.effective_date), field))
        return None
    return float(current.value)


def _ftp_on(metric_rows: Sequence[AthleteMetric], day: date, *, indoor: bool = False) -> float | None:
    """The FTP on `day`; `indoor` (a ride on a trainer, a trainer file) takes
    the indoor FTP when one was ever entered, else the regular one."""
    if indoor and (value := _metric_on(metric_rows, day, "indoor_ftp_w")) is not None:
        return value
    return _metric_on(metric_rows, day, "ftp_w")


def is_indoor_ride(activity_type: str | None) -> bool:
    return activity_type == ActivityType.INDOOR_CYCLING.value


def thresholds_on(metric_rows: Sequence[AthleteMetric], day: date, *, indoor: bool = False) -> Thresholds:
    """FTP (the indoor one when `indoor`, see `_ftp_on`), threshold pace, LTHR
    and max HR in force on `day` (each the first one entered when `day`
    predates them), for workout estimates."""
    return Thresholds(
        ftp_w=_ftp_on(metric_rows, day, indoor=indoor),
        threshold_pace_s_per_km=_metric_on(metric_rows, day, "threshold_pace_s_per_km"),
        lthr=_metric_on(metric_rows, day, "lthr"),
        max_hr=_metric_on(metric_rows, day, "max_hr"),
    )


def _tss(activity: Activity, ftp_w: float | None) -> float | None:
    if activity.normalized_power_w is None or ftp_w is None:
        return None
    return metrics.training_stress_score(activity.moving_s or activity.elapsed_s, activity.normalized_power_w, ftp_w)


def _running_tss(activity: Activity, metric_rows: Sequence[AthleteMetric], day: date) -> float | None:
    """rTSS from normalized graded speed and the threshold pace that day, else
    hrTSS, else nothing (sRPE then applies)."""
    threshold = _metric_on(metric_rows, day, "threshold_pace_s_per_km")
    if activity.ngp_mps and threshold:
        seconds = activity.moving_s or activity.elapsed_s
        return running.running_tss(seconds, activity.ngp_mps, running.pace_to_speed(threshold))
    return _hr_tss(activity, metric_rows, day)


def _hr_tss(activity: Activity, metric_rows: Sequence[AthleteMetric], day: date) -> float | None:
    """hrTSS from the average heart rate and the LTHR that day (the one LTHR
    the athlete enters serves every sport; without one, a share of the max HR
    that day), else None."""
    lthr = _metric_on(metric_rows, day, "lthr")
    if not lthr and (max_hr := _metric_on(metric_rows, day, "max_hr")):
        lthr = max_hr * running.LTHR_FROM_MAX_HR
    if not activity.avg_heart_rate or not lthr:
        return None
    seconds = activity.moving_s or activity.elapsed_s
    return running.hr_tss(seconds, activity.avg_heart_rate, lthr, _metric_on(metric_rows, day, "resting_hr"))


def score(activity: Activity, metric_rows: Sequence[AthleteMetric], day: date) -> float | None:
    """The activity's training stress: a run is scored by pace or heart rate
    (its power, if a footpod or watch measured one, is never scored against a
    cycling FTP); anything else by power, else by heart rate. A gym session
    the athlete rated is left to its RPE (None, so sRPE applies), since heart
    rate under-reads strength work."""
    if is_running(activity.activity_type):
        return _running_tss(activity, metric_rows, day)
    power = _tss(activity, _ftp_on(metric_rows, day, indoor=is_indoor_ride(activity.activity_type)))
    if power is not None:
        return power
    if activity.activity_type == ActivityType.STRENGTH.value and activity.rpe is not None:
        return None
    return _hr_tss(activity, metric_rows, day)


async def _metric_rows(db: AsyncSession, athlete_id: uuid.UUID) -> list[AthleteMetric]:
    return list(await db.scalars(select(AthleteMetric).where(AthleteMetric.athlete_id == athlete_id)))


def compute_power_metrics(
    time_s: Sequence[float], power: Sequence[float | None]
) -> tuple[dict[int, float], float | None]:
    """(mean-maximal power curve, normalized power) of a recording. The curve
    counts a stop as 0 W so no effort straddles it; normalized power skips the
    stop so it doesn't dilute the average."""
    curve = metrics.mean_maximal_power(metrics.resample_1hz(time_s, power, pauses="zero"))
    normalized = metrics.normalized_power(metrics.resample_1hz(time_s, power, pauses="skip"))
    return curve, normalized


@dataclass(frozen=True)
class RunningMetrics:
    graded: running.GradedSpeed
    best_efforts: dict[str, float]


def compute_running_metrics(
    time_s: Sequence[float], channels: dict[str, Sequence[float | None]], *, flat: bool
) -> RunningMetrics:
    """Graded speed (no grade on a treadmill: `flat`) and best efforts. Done for
    any recording with a speed or distance, so a ride re-typed as a run has
    them; only runs ever read them."""
    speed, distance = channels.get("speed_mps"), channels.get("distance_m")
    graded = running.GradedSpeed(None, None)
    if speed is not None:
        gap = running.gap_speeds(speed, distance, None if flat else channels.get("altitude_m"))
        graded = running.graded_speed(time_s, gap)
    efforts = running.best_efforts(time_s, distance) if distance is not None else {}
    return RunningMetrics(graded=graded, best_efforts=efforts)


async def _scoring_day(db: AsyncSession, activity: Activity) -> date:
    return local_day(activity.start_time, await athlete_timezone(db, await db.get(Athlete, activity.athlete_id)))


async def apply_recording_metrics(
    db: AsyncSession, activity: Activity, time_s: Sequence[float], channels: dict[str, Sequence[float | None]]
) -> None:
    """(Re)computes everything derived from an activity's samples — power curve
    and normalized power, graded speed and best efforts — and its training
    stress, for an activity already added to the session. Doesn't commit."""
    activity.max_speed_mps = peak(channels.get("speed_mps"))
    activity.max_cadence = peak(channels.get("cadence"))
    power = channels.get("power_w")
    curve: dict[int, float] = {}
    if power is not None:
        curve, activity.normalized_power_w = await asyncio.to_thread(compute_power_metrics, time_s, power)
    run = await asyncio.to_thread(
        compute_running_metrics, time_s, channels, flat=activity.activity_type == ActivityType.TREADMILL.value
    )
    activity.ngp_mps, activity.avg_gap_mps = run.graded.ngp_mps, run.graded.avg_gap_mps
    activity.tss = score(activity, await _metric_rows(db, activity.athlete_id), await _scoring_day(db, activity))

    await db.flush()  # the activity row must exist before curve rows point at it
    await db.execute(delete(ActivityPowerCurve).where(ActivityPowerCurve.activity_id == activity.id))
    await db.execute(delete(ActivityBestEffort).where(ActivityBestEffort.activity_id == activity.id))
    db.add_all(
        ActivityPowerCurve(activity_id=activity.id, duration_s=duration, power_w=watts) for duration, watts in curve.items()
    )
    db.add_all(
        ActivityBestEffort(activity_id=activity.id, distance_key=key, time_s=seconds)
        for key, seconds in run.best_efforts.items()
    )


async def rebuild_metrics(db: AsyncSession, activity: Activity) -> bool:
    """Recomputes from the stored stream; False when there is none."""
    stream = await db.get(ActivityStream, activity.id)
    if stream is None:
        return False
    channels = {
        channel: streams.unpack(channel, blob)
        for channel in streams.CHANNELS
        if channel != "time_s" and (blob := getattr(stream, channel)) is not None
    }
    await apply_recording_metrics(db, activity, streams.unpack("time_s", stream.time_s), channels)
    return True


async def rescore(db: AsyncSession, activity: Activity) -> None:
    """Re-derives one activity's training stress after its type changed (a ride
    re-typed as a run is scored by pace from then on). Doesn't commit."""
    activity.tss = score(activity, await _metric_rows(db, activity.athlete_id), await _scoring_day(db, activity))


async def refresh_tss(db: AsyncSession, athlete: Athlete) -> None:
    """Re-derives training stress from the stored normalized power / graded
    speed / average heart rate, after the athlete's FTP, threshold pace, LTHR,
    max or resting heart-rate history changed. Doesn't commit."""
    rows = await _metric_rows(db, athlete.id)
    zone = await athlete_timezone(db, athlete)
    scored = await db.scalars(
        select(Activity).where(
            Activity.athlete_id == athlete.id,
            or_(
                Activity.normalized_power_w.is_not(None),
                Activity.avg_heart_rate.is_not(None),
                Activity.activity_type.in_(RUNNING_TYPE_VALUES),
            ),
        )
    )
    for activity in scored:
        activity.tss = score(activity, rows, local_day(activity.start_time, zone))


# --- reading ---------------------------------------------------------------


def _session_seconds(event: TrainingEvent) -> float | None:
    if event.start_timestamp and event.end_timestamp:
        seconds = (event.end_timestamp - event.start_timestamp).total_seconds()
        if 0 < seconds <= _MAX_SESSION_S:
            return seconds
    return None


@dataclass(frozen=True)
class _LoadEntry:
    """One piece of training on a local day: its kind, the time it took, and
    its load (None when there is nothing to score it by)."""

    day: date
    activity_type: str
    seconds: float
    load: float | None
    # An activity could be given an RPE; a sqorz session is rated on its page.
    is_activity: bool = False


async def _load_entries(
    db: AsyncSession, athlete: Athlete, viewer: User, zone: ZoneInfo, *, since_day: date
) -> list[_LoadEntry]:
    """Every activity and sqorz session from `since_day` on.

    An activity counts its power-based TSS, else duration x RPE, else nothing;
    a sqorz session (track cycling) counts duration x RPE when rated — unless a
    recording of it already carries load — and its time unless a recording of
    it already counts that time."""
    entries: list[_LoadEntry] = []
    sessions_with_load: set[uuid.UUID] = set()
    sessions_recorded: set[uuid.UUID] = set()

    # A day of slack on the instant: the cut is on the local day, checked below.
    since = datetime.combine(since_day - timedelta(days=1), datetime.min.time(), tzinfo=timezone.utc)
    for activity in await db.scalars(
        select(Activity).where(*visible_conditions(athlete, viewer), Activity.start_time >= since)
    ):
        day = local_day(activity.start_time, zone)
        if day < since_day:
            continue
        seconds = activity.moving_s or activity.elapsed_s
        if activity.tss is not None:
            load = activity.tss
        elif activity.rpe is not None:
            load = metrics.srpe_training_stress(activity.rpe, seconds)
        else:
            load = None
        entries.append(_LoadEntry(day, activity.activity_type, seconds, load, is_activity=True))
        if activity.training_event_id is not None:
            sessions_recorded.add(activity.training_event_id)
            if load is not None:
                sessions_with_load.add(activity.training_event_id)

    sessions = await db.scalars(
        select(TrainingEvent).where(TrainingEvent.athlete_id == athlete.id, TrainingEvent.event_date >= since_day)
    )
    for event in sessions:
        seconds = _session_seconds(event)
        if seconds is None:
            continue
        load = None
        if event.rpe is not None and event.id not in sessions_with_load:
            load = metrics.srpe_training_stress(event.rpe, seconds)
        counted_s = 0.0 if event.id in sessions_recorded else seconds
        if load is not None or counted_s:
            entries.append(_LoadEntry(event.event_date, ActivityType.TRACK_CYCLING.value, counted_s, load))
    return entries


async def training_load(
    db: AsyncSession, athlete: Athlete, viewer: User, *, through: date, days: int
) -> TrainingLoadRead:
    """Daily load, fitness, fatigue and form for the last `days` days (load per
    `_load_entries`). The curves are computed from the first day with load
    inside the horizon (`_LOAD_HORIZON_DAYS` before the window), so the window
    shows the state those days really had, and a long history isn't read for a
    short window."""
    zone = await athlete_timezone(db, athlete)
    first_shown = through - timedelta(days=days - 1)
    horizon = first_shown - timedelta(days=_LOAD_HORIZON_DAYS)
    entries = await _load_entries(db, athlete, viewer, zone, since_day=horizon)
    daily: dict[date, float] = {}
    for entry in entries:
        if entry.load is not None:
            daily[entry.day] = daily.get(entry.day, 0.0) + entry.load

    unrated = sum(
        1 for entry in entries if entry.is_activity and entry.load is None and first_shown <= entry.day <= through
    )
    series = [d for d in metrics.training_load(daily, through) if d.day >= first_shown]
    return TrainingLoadRead(
        days=[TrainingLoadDay(day=d.day, tss=d.tss, ctl=d.ctl, atl=d.atl, tsb=d.tsb) for d in series],
        unrated_activities=unrated,
    )


async def weekly_load_by_type(
    db: AsyncSession, athlete: Athlete, viewer: User, *, through: date, weeks: int
) -> list[WeeklyLoad]:
    """Per Monday-start week (oldest first, the last one holding `through`),
    the time and load of each kind of training."""
    zone = await athlete_timezone(db, athlete)
    last_monday = through - timedelta(days=through.weekday())
    first_monday = last_monday - timedelta(weeks=weeks - 1)
    totals: dict[date, dict[str, list[float]]] = {first_monday + timedelta(weeks=i): {} for i in range(weeks)}
    for entry in await _load_entries(db, athlete, viewer, zone, since_day=first_monday):
        if entry.day > through:
            continue
        week = totals[entry.day - timedelta(days=entry.day.weekday())]
        seconds, load = week.setdefault(entry.activity_type, [0.0, 0.0])
        week[entry.activity_type] = [seconds + entry.seconds, load + (entry.load or 0.0)]
    return [
        WeeklyLoad(
            week_start=monday,
            types=[
                WeeklyTypeLoad(activity_type=kind, seconds=round(seconds), tss=round(load, 1))
                for kind, (seconds, load) in sorted(by_type.items())
            ],
        )
        for monday, by_type in totals.items()
    ]


async def best_power_curve(
    db: AsyncSession,
    athlete: Athlete,
    viewer: User,
    *,
    start: datetime | None,
    end: datetime | None,
    types: Collection[str] = CYCLING_TYPE_VALUES,
) -> list[PowerCurvePoint]:
    """The athlete's best power at each standard duration over a date range,
    with the activity that set it, over the rides of `types` (every cycling
    type by default)."""
    query = (
        select(ActivityPowerCurve.duration_s, ActivityPowerCurve.power_w, Activity.id, Activity.start_time)
        .join(Activity, Activity.id == ActivityPowerCurve.activity_id)
        # Only rides: a gym session's (or, later, a run's) power isn't cycling power.
        .where(*visible_conditions(athlete, viewer), Activity.activity_type.in_(list(types)))
    )
    if start is not None:
        query = query.where(Activity.start_time >= start)
    if end is not None:
        query = query.where(Activity.start_time < end)
    best: dict[int, PowerCurvePoint] = {}
    for duration_s, power_w, activity_id, start_time in await db.execute(query):
        if duration_s not in best or power_w > best[duration_s].power_w:
            best[duration_s] = PowerCurvePoint(
                duration_s=duration_s, power_w=power_w, activity_id=activity_id, start_time=start_time
            )
    return [best[duration] for duration in sorted(best)]


@dataclass(frozen=True)
class _FtpTestResult:
    estimate: critical_power.FtpEstimate
    plan_id: uuid.UUID
    activity_id: uuid.UUID
    day: date
    indoor: bool
    # A 20-minute test's LTHR (`running.lthr_from_ride_test`).
    lthr: float | None = None


async def _ride_test_lthr(db: AsyncSession, ride: Activity) -> float | None:
    stream = await db.get(ActivityStream, ride.id)
    if stream is None or stream.power_w is None or stream.heart_rate is None:
        return None
    return await asyncio.to_thread(
        running.lthr_from_ride_test,
        streams.unpack("time_s", stream.time_s),
        streams.unpack("power_w", stream.power_w),
        streams.unpack("heart_rate", stream.heart_rate),
    )


async def _test_recording(db: AsyncSession, conditions: list, plan: PlannedSession) -> Activity | None:
    """The recording a done plan was done as, among those matching `conditions`:
    its own recording, else the first one linked to its session."""
    if plan.activity_id is not None:
        return await db.scalar(select(Activity).where(*conditions, Activity.id == plan.activity_id))
    if plan.training_event_id is None:
        return None
    return await db.scalar(
        select(Activity)
        .where(*conditions, Activity.training_event_id == plan.training_event_id)
        .order_by(Activity.start_time)
        .limit(1)
    )


async def _done_tests(db: AsyncSession, athlete: Athlete, since: date, protocols: Collection[str]):
    """(plan, protocol) for each done plan since `since` whose workout has a
    step marked with one of `protocols`."""
    plans = await db.scalars(
        select(PlannedSession)
        .where(
            PlannedSession.athlete_id == athlete.id,
            PlannedSession.status == PlanStatus.DONE.value,
            PlannedSession.planned_date >= since,
        )
        .order_by(PlannedSession.planned_date)
    )
    for plan in plans:
        protocol = ftp_test_in(plan.workout)
        if protocol in protocols:
            yield plan, protocol


async def _ftp_tests(db: AsyncSession, athlete: Athlete, viewer: User, since: date) -> list[_FtpTestResult]:
    """The FTP each done planned test since `since` gives (its workout has a
    step marked `test`), from the ride it was linked to (`visible_conditions`,
    so a coach never gets a Strava-derived FTP)."""
    rides = [
        *visible_conditions(athlete, viewer),
        Activity.has_power.is_(True),
        Activity.activity_type.in_(CYCLING_TYPE_VALUES),
    ]
    results: list[_FtpTestResult] = []
    async for plan, protocol in _done_tests(db, athlete, since, critical_power.TEST_PROTOCOLS):
        ride = await _test_recording(db, rides, plan)
        if ride is None:
            continue
        points = await db.scalars(select(ActivityPowerCurve).where(ActivityPowerCurve.activity_id == ride.id))
        estimate = critical_power.ftp_from_test(protocol, [(point.duration_s, point.power_w) for point in points])
        if estimate is not None:
            results.append(
                _FtpTestResult(
                    estimate=estimate,
                    plan_id=plan.id,
                    activity_id=ride.id,
                    day=plan.planned_date,
                    indoor=is_indoor_ride(ride.activity_type),
                    lthr=await _ride_test_lthr(db, ride) if protocol == "20min" else None,
                )
            )
    return results


def _ftp_suggestion(
    curve: list[PowerCurvePoint], current_w: float | None, tests: Sequence[_FtpTestResult] = ()
) -> FtpSuggestion | None:
    """The highest of the curve's FTP estimate (best 20 min or best hour, else
    CP) and the planned tests' results, unless within a couple of percent of
    `current_w`."""
    from_curve = critical_power.estimate_ftp([(point.duration_s, point.power_w) for point in curve])
    estimate = critical_power.highest([from_curve, *(test.estimate for test in tests)])
    if estimate is None or not critical_power.worth_suggesting(estimate.ftp_w, current_w):
        return None
    test = next((test for test in tests if test.estimate is estimate), None)
    if test is not None:
        return FtpSuggestion(
            ftp_w=estimate.ftp_w,
            basis=estimate.basis,
            source_duration_s=estimate.source_duration_s,
            source_activity_id=test.activity_id,
            source_power_w=estimate.source_power_w,
            source_plan_id=test.plan_id,
            source_date=test.day,
        )
    if estimate.fit is not None:
        return FtpSuggestion(
            ftp_w=estimate.ftp_w,
            basis="critical_power",
            cp_w=estimate.fit.cp_w,
            cp_r_squared=estimate.fit.r_squared,
            cp_points=estimate.fit.points,
        )
    source = next(point for point in curve if point.duration_s == estimate.source_duration_s)
    return FtpSuggestion(
        ftp_w=estimate.ftp_w,
        basis=estimate.basis,
        source_duration_s=source.duration_s,
        source_activity_id=source.activity_id,
        source_power_w=source.power_w,
        source_date=source.start_time.date() if source.start_time else None,
    )


async def power_profile(db: AsyncSession, athlete: Athlete, viewer: User, *, days: int) -> PowerProfile:
    """Critical power / W′ from the best power of every ride of the last `days`
    days, and two FTP suggestions: the regular FTP from the rides that weren't
    indoors, the indoor FTP from the indoor ones. Each is left out when it is
    within a couple of percent of the FTP it would replace (for the indoor one,
    the regular FTP while no indoor FTP is set)."""
    now = datetime.now(timezone.utc)
    start = now - timedelta(days=days)
    curve = await best_power_curve(db, athlete, viewer, start=start, end=None)
    indoor_types = [ActivityType.INDOOR_CYCLING.value]
    outdoor_types = [kind for kind in CYCLING_TYPE_VALUES if kind not in indoor_types]
    outdoor_curve = await best_power_curve(db, athlete, viewer, start=start, end=None, types=outdoor_types)
    indoor_curve = await best_power_curve(db, athlete, viewer, start=start, end=None, types=indoor_types)

    fit = critical_power.fit_critical_power([(point.duration_s, point.power_w) for point in curve])
    zone = await athlete_timezone(db, athlete)
    today = local_day(now, zone)
    tests = await _ftp_tests(db, athlete, viewer, local_day(start, zone))
    values = await metrics_at(db, athlete.id, today)
    current_w = float(values["ftp_w"].value) if values["ftp_w"] is not None else None
    indoor_w = float(values["indoor_ftp_w"].value) if values["indoor_ftp_w"] is not None else None
    current_lthr = int(values["lthr"].value) if values["lthr"] is not None else None
    return PowerProfile(
        lthr_current=current_lthr,
        lthr_suggestion=_lthr_suggestion(tests, current_lthr),
        days=days,
        critical_power=CriticalPowerRead(
            cp_w=fit.cp_w, w_prime_j=fit.w_prime_j, r_squared=fit.r_squared, points=fit.points
        )
        if fit
        else None,
        ftp_current_w=current_w,
        ftp_suggestion=_ftp_suggestion(outdoor_curve, current_w, [test for test in tests if not test.indoor]),
        indoor_ftp_current_w=indoor_w,
        indoor_ftp_suggestion=_ftp_suggestion(
            indoor_curve, indoor_w if indoor_w is not None else current_w, [test for test in tests if test.indoor]
        ),
    )


async def best_pace_curve(
    db: AsyncSession, athlete: Athlete, viewer: User, *, start: datetime | None, end: datetime | None
) -> list[BestEffortPoint]:
    """The athlete's fastest run over each standard distance in a date range,
    with the run that set it (runs only: a ride covers 10 km faster)."""
    query = (
        select(ActivityBestEffort.distance_key, ActivityBestEffort.time_s, Activity.id, Activity.start_time)
        .join(Activity, Activity.id == ActivityBestEffort.activity_id)
        .where(*visible_conditions(athlete, viewer), Activity.activity_type.in_(RUNNING_TYPE_VALUES))
    )
    if start is not None:
        query = query.where(Activity.start_time >= start)
    if end is not None:
        query = query.where(Activity.start_time < end)
    best: dict[str, BestEffortPoint] = {}
    for key, time_s, activity_id, start_time in await db.execute(query):
        if key in running.RUNNING_DISTANCES and (key not in best or time_s < best[key].time_s):
            best[key] = BestEffortPoint(
                distance_key=key,
                distance_m=running.RUNNING_DISTANCES[key],
                time_s=time_s,
                activity_id=activity_id,
                start_time=start_time,
            )
    return sorted(best.values(), key=lambda point: point.distance_m)


@dataclass(frozen=True)
class _ThresholdTestResult:
    estimate: running.ThresholdEstimate
    plan_id: uuid.UUID
    activity_id: uuid.UUID
    day: date
    # The 30-minute test's average heart rate over its best 20 minutes (LTHR).
    lthr: float | None = None


async def _best_test_window(db: AsyncSession, run: Activity) -> running.TestWindow | None:
    """The run's best `running.TEST_WINDOW_S` of grade-adjusted speed (plain
    speed on a treadmill) and its heart rate, from its stored stream."""
    stream = await db.get(ActivityStream, run.id)
    if stream is None or stream.speed_mps is None:
        return None
    time_s = streams.unpack("time_s", stream.time_s)
    speed = streams.unpack("speed_mps", stream.speed_mps)
    flat = run.activity_type == ActivityType.TREADMILL.value
    distance = streams.unpack("distance_m", stream.distance_m) if stream.distance_m is not None else None
    altitude = streams.unpack("altitude_m", stream.altitude_m) if stream.altitude_m is not None and not flat else None
    gap = running.gap_speeds(speed, distance, altitude)
    heart_rate = streams.unpack("heart_rate", stream.heart_rate) if stream.heart_rate is not None else None
    return await asyncio.to_thread(running.best_test_window, time_s, gap, heart_rate)


async def _threshold_tests(
    db: AsyncSession, athlete: Athlete, viewer: User, since: date
) -> list[_ThresholdTestResult]:
    """The threshold speed each done planned running test since `since` gives,
    from the run it was linked to (`visible_conditions`: no Strava for a coach)."""
    runs = [*visible_conditions(athlete, viewer), Activity.activity_type.in_(RUNNING_TYPE_VALUES)]
    results: list[_ThresholdTestResult] = []
    async for plan, protocol in _done_tests(db, athlete, since, running.TEST_PROTOCOLS):
        run = await _test_recording(db, runs, plan)
        if run is None:
            continue
        window: running.TestWindow | None = None
        if protocol in running.TEST_DISTANCES:
            rows = await db.scalars(select(ActivityBestEffort).where(ActivityBestEffort.activity_id == run.id))
            efforts = {row.distance_key: row.time_s for row in rows}
        else:
            efforts, window = {}, await _best_test_window(db, run)
        estimate = running.threshold_from_test(
            protocol, efforts=efforts, best_window_mps=window.speed_mps if window else None
        )
        if estimate is not None:
            lthr = window.avg_heart_rate if window else None
            results.append(_ThresholdTestResult(estimate, plan.id, run.id, plan.planned_date, lthr))
    return results


def _threshold_suggestion(
    efforts: dict[str, float],
    fit: running.CriticalSpeedFit | None,
    current_pace: float | None,
    tests: Sequence[_ThresholdTestResult],
) -> ThresholdPaceSuggestion | None:
    """The fastest of the best efforts' threshold (95 % of CS, else Riegel's
    hour) and the planned tests' results, unless within a couple of percent of
    the current threshold pace."""
    # Tests first: on a tie (a 3 km test is also the effort Riegel reads) the
    # test, which names its source, wins.
    candidates: list[tuple[float, str, _ThresholdTestResult | None]] = [
        (test.estimate.speed_mps, test.estimate.basis, test) for test in tests
    ]
    from_efforts = running.suggest_threshold_speed(efforts, fit)
    if from_efforts is not None:
        candidates.append((from_efforts[0], from_efforts[1], None))
    if not candidates:
        return None
    speed, basis, test = max(candidates, key=lambda candidate: candidate[0])
    if not running.worth_suggesting(speed, running.pace_to_speed(current_pace) if current_pace else None):
        return None
    if test is None:
        return ThresholdPaceSuggestion(threshold_pace_s_per_km=running.speed_to_pace(speed), basis=basis)
    return ThresholdPaceSuggestion(
        threshold_pace_s_per_km=running.speed_to_pace(speed),
        basis=basis,
        source_plan_id=test.plan_id,
        source_activity_id=test.activity_id,
        source_date=test.day,
        source_distance_key=test.estimate.source_distance_key,
        source_time_s=test.estimate.source_time_s,
        source_pace_s_per_km=running.speed_to_pace(test.estimate.source_speed_mps),
    )


def _lthr_suggestion(
    tests: Sequence[_ThresholdTestResult] | Sequence[_FtpTestResult], current: float | None
) -> LthrSuggestion | None:
    """The LTHR of the newest test that gives one (a running 30-minute test, a
    cycling 20-minute FTP test; tests are in date order), unless within a
    couple of percent of `current`. The
    newest, not the highest: a higher LTHR isn't a better one."""
    test = next((test for test in reversed(tests) if test.lthr is not None), None)
    if test is None or not running.worth_suggesting(test.lthr, current):
        return None
    return LthrSuggestion(
        lthr=round(test.lthr), source_plan_id=test.plan_id, source_activity_id=test.activity_id, source_date=test.day
    )


async def running_profile(db: AsyncSession, athlete: Athlete, viewer: User, *, days: int) -> RunningProfile:
    """Critical speed, a threshold-pace suggestion and race predictions from the
    best runs of the last `days` days, and the planned threshold tests done in
    them."""
    now = datetime.now(timezone.utc)
    start = now - timedelta(days=days)
    curve = await best_pace_curve(db, athlete, viewer, start=start, end=None)
    efforts = {point.distance_key: point.time_s for point in curve}
    fit = running.fit_critical_speed(efforts)

    zone = await athlete_timezone(db, athlete)
    today = local_day(now, zone)
    values = await metrics_at(db, athlete.id, today)
    current = values["threshold_pace_s_per_km"]
    current_pace = float(current.value) if current is not None else None
    current_lthr = int(values["lthr"].value) if values["lthr"] is not None else None
    tests = await _threshold_tests(db, athlete, viewer, local_day(start, zone))
    return RunningProfile(
        days=days,
        best_efforts=curve,
        critical_speed=CriticalSpeedRead(cs_mps=fit.cs_mps, d_prime_m=fit.d_prime_m, r_squared=fit.r_squared, points=fit.points)
        if fit
        else None,
        threshold_pace_current_s_per_km=current_pace,
        threshold_pace_suggestion=_threshold_suggestion(efforts, fit, current_pace, tests),
        lthr_current=current_lthr,
        lthr_suggestion=_lthr_suggestion(tests, current_lthr),
        predictions=[
            RacePredictionRead(
                distance_key=p.key, distance_m=running.RUNNING_DISTANCES[p.key], time_s=p.time_s, source_key=p.source_key
            )
            for p in running.predict_races(efforts)
        ],
    )


async def analyze_activity(db: AsyncSession, athlete: Athlete, activity: Activity) -> ActivityAnalysis:
    """Zones, intensity and per-kilogram figures of one activity, from its
    stored samples and the athlete's FTP / weight / max HR on that day."""
    day = local_day(activity.start_time, await athlete_timezone(db, athlete))
    rows = await _metric_rows(db, athlete.id)
    values = metrics_as_of(rows, day)
    ftp = _ftp_on(rows, day, indoor=is_indoor_ride(activity.activity_type))
    weight = float(values["weight_kg"].value) if values["weight_kg"] else None
    max_hr_value = _metric_on(rows, day, "max_hr")
    max_hr = int(max_hr_value) if max_hr_value else None
    is_run = is_running(activity.activity_type)
    threshold_pace = _metric_on(rows, day, "threshold_pace_s_per_km") if is_run else None
    lthr_value = _metric_on(rows, day, "lthr") if is_run else None
    lthr = int(lthr_value) if lthr_value else None

    stream = await db.get(ActivityStream, activity.id)
    power_zones = hr_zones = pace_zones = None
    work_kj = est_avg_cadence = est_max_cadence = None
    if stream is not None:
        time_s = streams.unpack("time_s", stream.time_s)
        if stream.power_w is not None:
            series = metrics.resample_1hz(time_s, streams.unpack("power_w", stream.power_w), pauses="skip")
            work_kj = sum(series) / 1000
            if ftp:
                limits = metrics.power_zone_limits(ftp)
                power_zones = ZoneDistribution(limits=limits, seconds=metrics.time_in_zones(series, limits))
        if stream.heart_rate is not None and (max_hr or lthr):
            beats = metrics.resample_1hz(time_s, streams.unpack("heart_rate", stream.heart_rate), pauses="skip")
            limits = running.lthr_zone_limits(lthr) if lthr else metrics.hr_zone_limits(max_hr)
            hr_zones = ZoneDistribution(limits=limits, seconds=metrics.time_in_zones(beats, limits))
        if is_run and threshold_pace and stream.speed_mps is not None:
            speed = streams.unpack("speed_mps", stream.speed_mps)
            distance = streams.unpack("distance_m", stream.distance_m) if stream.distance_m is not None else None
            altitude = streams.unpack("altitude_m", stream.altitude_m) if stream.altitude_m is not None else None
            flat = activity.activity_type == ActivityType.TREADMILL.value
            gap = running.gap_speeds(speed, distance, None if flat else altitude)
            limits = running.pace_zone_limits(running.pace_to_speed(threshold_pace))
            pace_zones = ZoneDistribution(
                limits=limits, seconds=metrics.time_in_zones(running.moving_series(time_s, gap), limits)
            )

        if stream.speed_mps is not None and (development := await _gear_development(db, activity)):
            est_avg_cadence, est_max_cadence = gear_cadence(
                time_s, streams.unpack("speed_mps", stream.speed_mps), development
            )

    normalized, average = activity.normalized_power_w, activity.avg_power_w
    curve = await db.scalars(
        select(ActivityPowerCurve).where(ActivityPowerCurve.activity_id == activity.id).order_by(ActivityPowerCurve.duration_s)
    )
    efforts = (
        await db.scalars(select(ActivityBestEffort).where(ActivityBestEffort.activity_id == activity.id))
        if is_run
        else []
    )
    return ActivityAnalysis(
        threshold_pace_s_per_km=threshold_pace,
        lthr=lthr,
        pace_zones=pace_zones,
        hr_zone_basis="lthr" if lthr else "max_hr",
        best_efforts=sorted(
            (
                BestEffortRead(distance_key=e.distance_key, distance_m=running.RUNNING_DISTANCES[e.distance_key], time_s=e.time_s)
                for e in efforts
                if e.distance_key in running.RUNNING_DISTANCES
            ),
            key=lambda e: e.distance_m,
        ),
        ftp_w=ftp,
        weight_kg=weight,
        max_hr=max_hr,
        intensity_factor=metrics.intensity_factor(normalized, ftp) if normalized and ftp else None,
        variability_index=normalized / average if normalized and average else None,
        avg_power_w_per_kg=average / weight if average and weight else None,
        normalized_power_w_per_kg=normalized / weight if normalized and weight else None,
        work_kj=work_kj,
        power_zones=power_zones,
        hr_zones=hr_zones,
        power_curve=[CurvePoint(duration_s=c.duration_s, power_w=c.power_w) for c in curve],
        est_avg_cadence_rpm=est_avg_cadence,
        est_max_cadence_rpm=est_max_cadence,
    )


async def _gear_development(db: AsyncSession, activity: Activity) -> float | None:
    """Metres per pedal turn of the fixed gear a ride without a cadence sensor
    was ridden on: its own gear, else its sqorz session's. None for anything
    but a ride, or when the recording measured cadence."""
    if activity.activity_type not in CYCLING_TYPE_VALUES or activity.avg_cadence is not None:
        return None
    gear_id = activity.gear_setup_id
    if gear_id is None and activity.training_event_id is not None:
        event = await db.get(TrainingEvent, activity.training_event_id)
        gear_id = event.gear_setup_id if event is not None else None
    gear = await db.get(GearSetup, gear_id) if gear_id is not None else None
    if gear is None:
        return None
    return physics.development_m(gear.chainring_teeth, gear.cog_teeth, gear.rollout_mm / 1000)
