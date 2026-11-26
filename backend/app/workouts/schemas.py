import enum
import uuid
from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, Discriminator, Field, Tag, field_validator, model_validator

from app.training.distances import STANDARD_EVENTS_BY_KEY
from app.training.efforts import StartType
from app.workouts.lifts import LIFTS

# Head units count every step and repeat marker; Garmin refuses workouts of
# more than about a hundred.
MAX_STRUCTURE_STEPS = 100
MAX_STEP_DURATION_S = 6 * 3600


class StepKind(str, enum.Enum):
    WARMUP = "warmup"
    WORK = "work"
    RECOVERY = "recovery"
    COOLDOWN = "cooldown"


class FtpTest(str, enum.Enum):
    """The test protocol a step is the effort of. A ride's (ramp / 20min / 8min)
    is an FTP test: a done plan with one, linked to a powered ride, suggests an
    FTP from it (`critical_power.TEST_PROTOCOLS`). A run's (`run_*`) is a
    threshold-pace test: a done plan linked to a run suggests a threshold pace
    (`running.TEST_PROTOCOLS`)."""

    RAMP = "ramp"
    TWENTY_MIN = "20min"
    EIGHT_MIN = "8min"
    RUN_30MIN = "run_30min"
    RUN_5K = "run_5k"
    RUN_3K = "run_3k"


RIDE_TESTS = frozenset({FtpTest.RAMP, FtpTest.TWENTY_MIN, FtpTest.EIGHT_MIN})
RUN_TESTS = frozenset({FtpTest.RUN_30MIN, FtpTest.RUN_5K, FtpTest.RUN_3K})


def ftp_test_in(raw_items: list[dict] | None) -> str | None:
    """The protocol of the first test step in a stored step tree (plain JSON, as
    `PlannedSession.workout` keeps it), else None."""
    for item in raw_items or []:
        if not isinstance(item, dict):
            continue
        if item.get("test"):
            return str(item["test"])
        found = ftp_test_in(item.get("steps"))
        if found:
            return found
    return None


def _blank_is_none(value: str | None) -> str | None:
    value = value.strip() if value else None
    return value or None


class PowerTarget(BaseModel):
    """A single value (`high` null) or a range, in % of FTP or watts."""

    unit: Literal["ftp_pct", "watts"]
    low: float = Field(gt=0, le=3000)
    high: float | None = Field(default=None, gt=0, le=3000)

    @model_validator(mode="after")
    def _check(self) -> "PowerTarget":
        if self.high is not None and self.high < self.low:
            raise ValueError("The top of a power range is below its bottom")
        if self.unit == "ftp_pct" and max(self.low, self.high or 0) > 300:
            raise ValueError("A power target is at most 300 % of FTP")
        return self

    def mid(self) -> float:
        return self.low if self.high is None else (self.low + self.high) / 2


class PaceTarget(BaseModel):
    """A running pace: a single value (`high` null) or a range, in % of
    threshold *speed* (`threshold_pct`: 105 is faster than threshold) or in
    seconds per km (`s_per_km`: `low` is the faster end, so 270–280 is
    4:30–4:40/km)."""

    unit: Literal["threshold_pct", "s_per_km"]
    low: float = Field(gt=0, le=900)
    high: float | None = Field(default=None, gt=0, le=900)

    @model_validator(mode="after")
    def _check(self) -> "PaceTarget":
        if self.high is not None and self.high < self.low:
            raise ValueError("The top of a pace range is below its bottom")
        values = (self.low, self.high or self.low)
        if self.unit == "threshold_pct" and not all(40 <= v <= 150 for v in values):
            raise ValueError("A pace target is 40–150 % of threshold")
        if self.unit == "s_per_km" and not all(120 <= v <= 900 for v in values):
            raise ValueError("A pace target is 2:00–15:00 per km")
        return self

    def speed_fractions(self, threshold_s_per_km: float | None) -> tuple[float, float] | None:
        """(slow, fast) as shares of threshold speed; None for an absolute
        pace without a threshold to compare it with."""
        if self.unit == "threshold_pct":
            high = self.high if self.high is not None else self.low
            return self.low / 100, high / 100
        if threshold_s_per_km is None:
            return None
        slow = self.high if self.high is not None else self.low
        return threshold_s_per_km / slow, threshold_s_per_km / self.low

    def speeds_mps(self, threshold_s_per_km: float | None) -> tuple[float, float] | None:
        """(slow, fast) in m/s; None for a % target without a threshold."""
        if self.unit == "s_per_km":
            slow = self.high if self.high is not None else self.low
            return 1000 / slow, 1000 / self.low
        if threshold_s_per_km is None:
            return None
        fractions = self.speed_fractions(threshold_s_per_km)
        threshold_speed = 1000 / threshold_s_per_km
        return fractions[0] * threshold_speed, fractions[1] * threshold_speed


class HeartRateTarget(BaseModel):
    """A heart rate in % of LTHR, % of max HR, or beats per minute."""

    unit: Literal["lthr_pct", "max_hr_pct", "bpm"]
    low: int = Field(ge=30, le=250)
    high: int | None = Field(default=None, ge=30, le=250)

    @model_validator(mode="after")
    def _check(self) -> "HeartRateTarget":
        if self.high is not None and self.high < self.low:
            raise ValueError("The top of a heart-rate range is below its bottom")
        if self.unit != "bpm" and max(self.low, self.high or 0) > 120:
            raise ValueError("A heart-rate target is at most 120 %")
        return self

    def bpm(self, *, lthr: float | None, max_hr: float | None) -> tuple[float, float] | None:
        high = self.high if self.high is not None else self.low
        if self.unit == "bpm":
            return float(self.low), float(high)
        base = lthr if self.unit == "lthr_pct" else max_hr
        if base is None:
            return None
        return self.low / 100 * base, high / 100 * base


class CadenceTarget(BaseModel):
    low: int = Field(ge=20, le=250)
    high: int | None = Field(default=None, ge=20, le=250)

    @model_validator(mode="after")
    def _check(self) -> "CadenceTarget":
        if self.high is not None and self.high < self.low:
            raise ValueError("The top of a cadence range is below its bottom")
        return self


class LoadTarget(BaseModel):
    """A gym load: % of the lift's 1RM, kilograms, or reps in reserve (the
    athlete picks the weight that leaves that many reps; for someone who
    doesn't know their 1RM)."""

    unit: Literal["one_rm_pct", "kg", "rir"]
    low: float = Field(ge=0, le=500)
    high: float | None = Field(default=None, ge=0, le=500)

    @model_validator(mode="after")
    def _check(self) -> "LoadTarget":
        if self.high is not None and self.high < self.low:
            raise ValueError("The top of a load range is below its bottom")
        values = (self.low, self.high if self.high is not None else self.low)
        bounds = {"one_rm_pct": (20, 110), "kg": (0.5, 500), "rir": (0, 5)}[self.unit]
        if not all(bounds[0] <= v <= bounds[1] for v in values):
            raise ValueError(f"A {self.unit} load is {bounds[0]}-{bounds[1]}")
        return self

    def mid(self) -> float:
        return self.low if self.high is None else (self.low + self.high) / 2


class GearRatio(BaseModel):
    """Teeth only: a library workout isn't anyone's, so it can't name an
    athlete's saved gear; scheduling it finds the athlete's matching one."""

    chainring_teeth: int = Field(ge=10, le=100)
    cog_teeth: int = Field(ge=5, le=60)


class WorkoutStep(BaseModel):
    """One step. Its length is a time, a distance or a number of laps, or
    none (open: ends on the lap button) — a step with a standard event and
    no length of its own lasts the event's distance. Targets are all
    optional: power, cadence, pace (running), heart rate, an RPE, or just
    the label and notes. Cadence is rpm on a bike, steps/min on foot.
    A gym step is one exercise: sets × reps (each side when `per_side`) at
    a load, with a rest between sets and a plain-words tempo; a hold (plank,
    wall sit…) has `hold_s` seconds per set instead of reps."""

    type: Literal["step"] = "step"
    kind: StepKind = StepKind.WORK
    label: str | None = Field(default=None, max_length=100)
    notes: str | None = Field(default=None, max_length=500)
    duration_s: int | None = Field(default=None, ge=1, le=MAX_STEP_DURATION_S)
    distance_m: float | None = Field(default=None, gt=0, le=100_000)
    laps: int | None = Field(default=None, ge=1, le=400)
    power: PowerTarget | None = None
    cadence: CadenceTarget | None = None
    pace: PaceTarget | None = None
    heart_rate: HeartRateTarget | None = None
    rpe: int | None = Field(default=None, ge=1, le=10)
    # Track: a standard event ridden from this start, aiming at a time, in a gear.
    event_key: str | None = None
    start_type: StartType | None = None
    target_time_ms: int | None = Field(default=None, gt=0, le=7_200_000)
    gear: GearRatio | None = None
    # Gym.
    lift: str | None = None
    sets: int | None = Field(default=None, ge=1, le=20)
    reps: int | None = Field(default=None, ge=1, le=100)
    hold_s: int | None = Field(default=None, ge=1, le=600)  # a held set: seconds instead of reps
    per_side: bool | None = None  # reps are each side (unilateral work)
    load: LoadTarget | None = None
    rest_s: int | None = Field(default=None, ge=0, le=900)
    tempo: str | None = Field(default=None, max_length=80)
    # The effort of a test: FTP (rides) or threshold pace (runs, `run_*`).
    test: FtpTest | None = None

    _clean_text = field_validator("label", "notes", "tempo")(_blank_is_none)

    @model_validator(mode="after")
    def _check(self) -> "WorkoutStep":
        lengths = [v for v in (self.duration_s, self.distance_m, self.laps) if v is not None]
        if len(lengths) > 1:
            raise ValueError("A step lasts a time, a distance or a number of laps, not several")
        if self.hold_s is not None and (self.reps is not None or lengths):
            raise ValueError("A held set lasts its hold: no reps, time, distance or laps with it")
        if self.lift is not None and self.lift not in LIFTS:
            raise ValueError(f"Unknown lift {self.lift!r}")
        if self.load is not None and self.load.unit == "one_rm_pct" and self.lift is None:
            raise ValueError("A load in % of 1RM names its lift")
        if self.load is not None and self.load.unit == "rir" and self.reps is None:
            raise ValueError("A load in reps in reserve goes with a number of reps")
        if self.event_key is None:
            if self.start_type is not None or self.target_time_ms is not None:
                raise ValueError("A start or a target time goes with an event")
            return self
        event = STANDARD_EVENTS_BY_KEY.get(self.event_key)
        if event is None:
            raise ValueError(f"Unknown event {self.event_key!r}")
        if self.start_type is not None and self.start_type not in event.start_types:
            raise ValueError(f"{self.event_key} has no {self.start_type.value} start")
        return self

    @property
    def is_track(self) -> bool:
        return self.laps is not None or self.event_key is not None

    @property
    def is_gym(self) -> bool:
        return (
            self.lift is not None
            or self.sets is not None
            or self.reps is not None
            or self.hold_s is not None
            or self.load is not None
            or self.rest_s is not None
            or self.tempo is not None
            or bool(self.per_side)
        )


def _item_type(value) -> str:
    """A step may leave out `"type": "step"`; a repeat must say so."""
    raw = value.get("type", "step") if isinstance(value, dict) else getattr(value, "type", "step")
    return raw if raw in ("step", "repeat") else "unknown"


class InnerRepeat(BaseModel):
    """A repeat inside a repeat: steps only, so nesting stops at one level."""

    type: Literal["repeat"] = "repeat"
    count: int = Field(ge=2, le=50)
    steps: list[WorkoutStep] = Field(min_length=1, max_length=20)


class RepeatBlock(BaseModel):
    type: Literal["repeat"] = "repeat"
    count: int = Field(ge=2, le=50)
    steps: list[
        Annotated[Annotated[WorkoutStep, Tag("step")] | Annotated[InnerRepeat, Tag("repeat")], Discriminator(_item_type)]
    ] = Field(
        min_length=1, max_length=20
    )


WorkoutItem = Annotated[
    Annotated[WorkoutStep, Tag("step")] | Annotated[RepeatBlock, Tag("repeat")], Discriminator(_item_type)
]


WorkoutSport = Literal["cycling", "running", "strength"]


def _all_steps(items: list) -> list[WorkoutStep]:
    out: list[WorkoutStep] = []
    for item in items:
        out.extend([item] if isinstance(item, WorkoutStep) else _all_steps(item.steps))
    return out


def check_sport(sport: str, items: list) -> None:
    """A run has no laps, track events, gears or cadence targets; a ride has no pace; a gym
    session is exercises (sets, reps or holds, load, rest) or timed or open steps with
    heart-rate targets, and only a gym session has exercises. RPE is still
    read on a gym step (workouts made before loads existed)."""
    for step in _all_steps(items):
        if sport == "strength" and (
            step.is_track
            or step.gear is not None
            or step.distance_m is not None
            or step.power is not None
            or step.cadence is not None
        ):
            raise ValueError(
                "A gym workout has no distances, laps, track events, gears, power or cadence targets"
            )
        if sport == "running" and (step.is_track or step.gear is not None or step.cadence is not None):
            raise ValueError("A running workout has no laps, track events, gears or cadence targets")
        if sport != "running" and step.pace is not None:
            raise ValueError("A pace target is for a running workout")
        if sport != "strength" and step.is_gym:
            raise ValueError("Sets, reps, loads and lifts are for a gym workout")
        if sport != "cycling" and step.test in RIDE_TESTS:
            raise ValueError("An FTP test is for a ride")
        if sport != "running" and step.test in RUN_TESTS:
            raise ValueError("A threshold-pace test is for a run")


def structure_size(items: list[WorkoutStep | RepeatBlock | InnerRepeat]) -> int:
    """Steps plus repeat markers, as a head unit counts them."""
    return sum(1 if isinstance(item, WorkoutStep) else 1 + structure_size(item.steps) for item in items)


def check_steps(items: list) -> list:
    if structure_size(items) > MAX_STRUCTURE_STEPS:
        raise ValueError(f"A workout has at most {MAX_STRUCTURE_STEPS} steps and repeats")
    return items


def _clean_tags(tags: list[str]) -> list[str]:
    cleaned: list[str] = []
    for tag in tags:
        tag = tag.strip().lower()
        if len(tag) > 30:
            raise ValueError("A tag is at most 30 characters")
        if tag and tag not in cleaned:
            cleaned.append(tag)
    return cleaned


def _trim_name(value: str) -> str:
    value = value.strip()
    if not value:
        raise ValueError("A workout needs a name")
    return value


class WorkoutSteps(BaseModel):
    """Compute-only body of `POST /workouts/estimate` (the editor's live chart)."""

    sport: WorkoutSport = "cycling"
    steps: list[WorkoutItem] = Field(min_length=1, max_length=50)
    track_length_m: float | None = Field(default=None, gt=0, le=1000)
    ftp_w: float | None = Field(default=None, gt=0, le=1000)
    threshold_pace_s_per_km: float | None = Field(default=None, ge=120, le=900)
    lthr: float | None = Field(default=None, ge=80, le=230)
    max_hr: float | None = Field(default=None, ge=80, le=250)

    _check_steps = field_validator("steps")(check_steps)

    @model_validator(mode="after")
    def _check_sport(self) -> "WorkoutSteps":
        check_sport(self.sport, self.steps)
        return self


class WorkoutWrite(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    description: str | None = Field(default=None, max_length=5000)
    tags: list[str] = Field(default_factory=list, max_length=10)
    sport: WorkoutSport = "cycling"
    steps: list[WorkoutItem] = Field(min_length=1, max_length=50)

    _clean_description = field_validator("description")(_blank_is_none)
    _trim_name = field_validator("name")(_trim_name)
    _clean_tags = field_validator("tags")(_clean_tags)
    _check_steps = field_validator("steps")(check_steps)

    @model_validator(mode="after")
    def _check_sport(self) -> "WorkoutWrite":
        check_sport(self.sport, self.steps)
        return self


class WorkoutUpdate(BaseModel):
    """PATCH body: only the fields sent change."""

    name: str | None = Field(default=None, min_length=1, max_length=120)
    description: str | None = Field(default=None, max_length=5000)
    tags: list[str] | None = Field(default=None, max_length=10)
    sport: WorkoutSport | None = None
    steps: list[WorkoutItem] | None = Field(default=None, min_length=1, max_length=50)

    _clean_description = field_validator("description")(_blank_is_none)

    @field_validator("name", "tags", "sport", "steps")
    @classmethod
    def _not_null(cls, value):
        if value is None:
            raise ValueError("This value can't be cleared")
        return value

    _trim_name = field_validator("name")(_trim_name)
    _clean_tags = field_validator("tags")(_clean_tags)
    _check_steps = field_validator("steps")(check_steps)


class ProfileSegment(BaseModel):
    """One step as ridden, in order (repeats expanded). `intensity` is the
    intensity factor the estimate uses — fraction of FTP on a bike (from
    power, else heart rate, else the RPE), of threshold speed on foot (from
    pace, else heart rate, else the RPE) — and `power_low`/`power_high` /
    `pace_low`/`pace_high` the target as those fractions."""

    start_s: float
    duration_s: float
    kind: StepKind
    label: str | None
    intensity: float | None
    power_low: float | None
    power_high: float | None
    is_track: bool
    pace_low: float | None = None
    pace_high: float | None = None


class WorkoutEstimate(BaseModel):
    """`duration_s` leaves out open steps (`open_steps` counts them); `tss`
    counts only steps with a known intensity (`unrated_s` is the rest), and
    is null when none has one. Distances are turned into time at a nominal
    speed unless the step has a target time."""

    duration_s: float
    tss: float | None
    unrated_s: float
    open_steps: int
    segments: list[ProfileSegment]


class WorkoutSource(str, enum.Enum):
    MINE = "mine"
    COACH = "coach"  # an active coach's library
    PRESET = "preset"  # built in (`presets.json`)


class WorkoutSummary(BaseModel):
    id: uuid.UUID
    source: WorkoutSource
    name: str
    description: str | None
    tags: list[str]
    sport: WorkoutSport = "cycling"
    is_track: bool
    duration_s: float
    tss: float | None
    owner_name: str | None
    # Only the owner edits; everyone who sees it may duplicate it.
    can_edit: bool
    # Null for a preset.
    created_at: datetime | None


class WorkoutRead(WorkoutSummary):
    steps: list[WorkoutItem]
    estimate: WorkoutEstimate
