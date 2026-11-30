import uuid
from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.activities.kinds import ActivityType
from app.activities.models import ActivitySource


class ActivityRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    athlete_id: uuid.UUID
    source: ActivitySource
    name: str | None
    sport: str | None
    activity_type: ActivityType
    # True when the athlete chose the type; otherwise it follows the source
    # (and becomes track cycling while linked to a sqorz session).
    activity_type_manual: bool
    start_time: datetime
    elapsed_s: float
    moving_s: float | None
    distance_m: float | None
    elevation_gain_m: float | None
    has_power: bool
    has_heart_rate: bool
    has_cadence: bool
    avg_power_w: float | None
    max_power_w: float | None
    normalized_power_w: float | None
    ngp_mps: float | None = None
    avg_gap_mps: float | None = None
    tss: float | None
    avg_heart_rate: float | None
    max_heart_rate: float | None
    avg_cadence: float | None
    max_cadence: float | None = None
    avg_speed_mps: float | None
    max_speed_mps: float | None = None
    notes: str | None
    rpe: int | None
    file_format: str | None
    created_at: datetime
    # The sqorz session this ride contains; `clock_offset_s` is added to the
    # device's timestamps to get sqorz time. Filled in by the router.
    external_event_id: str | None = None
    # Where the ride lives on its source (Strava requires linking back to it).
    external_url: str | None = None
    clock_offset_s: float = 0.0
    session_link_manual: bool = False
    # The gear ridden (cadence estimated from the recorded speed); an unlinked ride's own.
    gear_setup_id: uuid.UUID | None = None


class ActivityUpdate(BaseModel):
    """Only the fields sent change; null clears one."""

    name: str | None = Field(default=None, max_length=255)
    notes: str | None = Field(default=None, max_length=5000)
    rpe: int | None = Field(default=None, ge=1, le=10)
    # A type is the athlete's choice from then on; null goes back to the detected one.
    activity_type: ActivityType | None = None


class PowerCurvePoint(BaseModel):
    duration_s: int
    power_w: float
    activity_id: uuid.UUID
    start_time: datetime


class CriticalPowerRead(BaseModel):
    cp_w: float
    w_prime_j: float
    r_squared: float
    # Efforts (standard durations between 3 and 20 min) the line went through.
    points: int


class FtpSuggestion(BaseModel):
    ftp_w: float
    # "best_20min": 95 % of the best power over `source_duration_s` (the source_*
    # fields); "best_60min": the best hour itself, when it is higher;
    # "critical_power": 96 % of `cp_w`, when there is no 20-minute effort;
    # "ramp_test" / "test_8min" / "test_20min": a done planned test
    # (`source_plan_id`) on `source_activity_id`, when it gives the higher FTP.
    basis: Literal["best_20min", "best_60min", "critical_power", "ramp_test", "test_8min", "test_20min"] = (
        "best_20min"
    )
    source_duration_s: int | None = None
    source_activity_id: uuid.UUID | None = None
    source_power_w: float | None = None
    source_plan_id: uuid.UUID | None = None
    source_date: date | None = None
    cp_w: float | None = None
    cp_r_squared: float | None = None
    cp_points: int | None = None


class BestEffortPoint(BaseModel):
    """The fastest time over one standard running distance, with the run that set it."""

    distance_key: str
    distance_m: float
    time_s: float
    activity_id: uuid.UUID
    start_time: datetime


class CriticalSpeedRead(BaseModel):
    cs_mps: float
    d_prime_m: float
    r_squared: float
    points: int


class ThresholdPaceSuggestion(BaseModel):
    threshold_pace_s_per_km: float
    # "critical_speed" (95 % of CS) or "riegel" (one-hour pace from the best
    # effort nearest an hour); "test_30min" / "test_5k" / "test_3k": a done
    # planned test (`source_plan_id`) on the run `source_activity_id`, when it
    # gives the faster threshold. For a test, `source_pace_s_per_km` over
    # `source_time_s` is what the run did: its best 20 minutes of grade-adjusted
    # pace (30-minute test) or its best `source_distance_key`.
    basis: str
    source_plan_id: uuid.UUID | None = None
    source_activity_id: uuid.UUID | None = None
    source_date: date | None = None
    source_distance_key: str | None = None
    source_time_s: float | None = None
    source_pace_s_per_km: float | None = None


class LthrSuggestion(BaseModel):
    """The threshold heart rate a done test gives: a 30-minute running test's
    average heart rate over its best 20 minutes (Friel), or 95 % of a cycling
    20-minute FTP test's over its best 20 minutes of power."""

    lthr: int
    source_plan_id: uuid.UUID
    source_activity_id: uuid.UUID
    source_date: date


class RacePredictionRead(BaseModel):
    distance_key: str
    distance_m: float
    time_s: float
    # The best effort it is extrapolated from.
    source_key: str


class RunningProfile(BaseModel):
    """What the last `days` days of runs say: best efforts, critical speed,
    a threshold-pace suggestion and race predictions."""

    days: int
    best_efforts: list[BestEffortPoint]
    critical_speed: CriticalSpeedRead | None
    threshold_pace_current_s_per_km: float | None
    # Set only when it differs from the current threshold by more than a couple of percent.
    threshold_pace_suggestion: ThresholdPaceSuggestion | None
    lthr_current: int | None = None
    # From the newest done 30-minute test, when it differs by more than a couple of percent.
    lthr_suggestion: LthrSuggestion | None = None
    predictions: list[RacePredictionRead]


class PowerProfile(BaseModel):
    """What the last `days` days of power say about threshold. Each part is
    null when the data can't support it."""

    days: int
    critical_power: CriticalPowerRead | None
    ftp_current_w: float | None
    # From the rides that weren't indoors; set only when it differs from the
    # current FTP by more than a couple of percent.
    ftp_suggestion: FtpSuggestion | None
    # The indoor FTP in force (null = none set, the regular one applies) and a
    # suggestion from indoor rides, against it (else against the regular FTP).
    indoor_ftp_current_w: float | None = None
    indoor_ftp_suggestion: FtpSuggestion | None = None
    # The LTHR in force and the one the newest done 20-minute FTP test in the
    # window gives, when it differs from it by more than a couple of percent.
    lthr_current: int | None = None
    lthr_suggestion: LthrSuggestion | None = None


class TrainingLoadDay(BaseModel):
    day: date
    tss: float
    ctl: float
    atl: float
    tsb: float


class TrainingLoadRead(BaseModel):
    days: list[TrainingLoadDay]
    # Activities in the window with neither power-based TSS nor an RPE: they
    # add no load, and rating their effort would.
    unrated_activities: int


class WeeklyTypeLoad(BaseModel):
    activity_type: ActivityType
    seconds: int
    tss: float


class WeeklyLoad(BaseModel):
    """One Monday-start week, split by kind of training (kinds with nothing
    that week are left out)."""

    week_start: date
    types: list[WeeklyTypeLoad]


class UploadResult(BaseModel):
    filename: str
    status: Literal["created", "duplicate", "failed"]
    # The new activity, or the one already stored when `duplicate`.
    activity: ActivityRead | None = None
    error: str | None = None


class SessionLinkWrite(BaseModel):
    external_event_id: str
    # Omitted: estimated from the lap times, else 0.
    clock_offset_s: float | None = Field(default=None, ge=-3600, le=3600)


class SessionSuggestion(BaseModel):
    """What auto-linking would do for this activity. `clock_offset_s` is null
    when the laps can't pin it down; `confident` says it is safe to apply
    without asking."""

    external_event_id: str | None
    event_name: str | None
    clock_offset_s: float | None
    correlation: float | None
    margin: float | None
    laps_used: int | None
    confident: bool


class ActivityStreamsRead(BaseModel):
    """The recording thinned to at most `max_points` samples for charting.
    Channels the file doesn't carry are null; `null` entries are gaps."""

    sample_count: int
    point_count: int
    time_s: list[float | None]
    power_w: list[float | None] | None
    heart_rate: list[float | None] | None
    cadence: list[float | None] | None
    speed_mps: list[float | None] | None
    distance_m: list[float | None] | None
    altitude_m: list[float | None] | None
    stride_length_m: list[float | None] | None = None
    vertical_oscillation_mm: list[float | None] | None = None
    ground_contact_ms: list[float | None] | None = None
    vertical_ratio_pct: list[float | None] | None = None


class ZoneDistribution(BaseModel):
    """Seconds in each zone; `limits` are the upper bounds of all but the last."""

    limits: list[float]
    seconds: list[int]


class CurvePoint(BaseModel):
    duration_s: int
    power_w: float


class BestEffortRead(BaseModel):
    distance_key: str
    distance_m: float
    time_s: float


class ActivityAnalysis(BaseModel):
    ftp_w: float | None
    weight_kg: float | None
    max_hr: int | None
    intensity_factor: float | None
    variability_index: float | None
    avg_power_w_per_kg: float | None
    normalized_power_w_per_kg: float | None
    work_kj: float | None
    power_zones: ZoneDistribution | None
    hr_zones: ZoneDistribution | None
    power_curve: list[CurvePoint]
    # Running: thresholds that day, zones by grade-adjusted pace, the heart-rate
    # zones' basis ("lthr" for a run with an LTHR, else "max_hr") and the run's best efforts.
    threshold_pace_s_per_km: float | None = None
    lthr: int | None = None
    pace_zones: ZoneDistribution | None = None
    hr_zone_basis: str = "max_hr"
    best_efforts: list[BestEffortRead] = []
    # A ride without a cadence sensor on a known fixed gear (its own, else its
    # sqorz session's): cadence worked out from the recorded speed.
    est_avg_cadence_rpm: float | None = None
    est_max_cadence_rpm: float | None = None
