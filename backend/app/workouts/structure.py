"""What a workout's step tree adds up to: the steps in riding order, how
long they take and the training stress. Pure; the library uses it on every
read and the editor through `POST /workouts/estimate`.

Distances become time at a nominal speed (a step's own target time wins),
and laps become distance on `DEFAULT_TRACK_LENGTH_M` unless the caller
knows the track. These are rough on purpose: a library workout belongs to
no athlete and no track; exports refine them with the athlete's data.

A running workout's distances become time at its pace target, else at a
share of the runner's threshold pace (`DEFAULT_THRESHOLD_PACE_S_PER_KM`
when unknown); its intensity is the share of threshold speed (rTSS), else of
LTHR, else the RPE's.

A gym step without a time of its own lasts its sets (`GYM_SECONDS_PER_REP`
a rep, or its `hold_s`, each side for unilateral work, plus the rests); its intensity comes
from its load (`gym_intensity`, a heuristic in the sRPE range).
"""

from collections.abc import Iterator, Sequence
from dataclasses import dataclass

from app.analysis.metrics import srpe_training_stress, training_stress_score
from app.training.distances import STANDARD_EVENTS_BY_KEY
from app.workouts.schemas import (
    InnerRepeat,
    ProfileSegment,
    RepeatBlock,
    StepKind,
    WorkoutEstimate,
    WorkoutStep,
)

DEFAULT_TRACK_LENGTH_M = 250.0
# m/s: about 50 km/h for an effort, 36 km/h for anything else.
NOMINAL_SPEED_MPS = {StepKind.WORK: 14.0}
EASY_SPEED_MPS = 10.0
# Running: a runner without a threshold pace is taken at 5:00/km; efforts at
# threshold speed, anything else (warm-up, recovery, easy) at this share of it.
DEFAULT_THRESHOLD_PACE_S_PER_KM = 300.0
EASY_RUN_SHARE = 0.78
# Without an LTHR, it is about this share of max HR.
LTHR_FROM_MAX_HR = 0.9
# What an open step (ends on the lap button) counts for where a step needs
# a length — Intervals.icu, trainer files.
OPEN_STEP_S = 60
# Gym: a rep with its set-up takes about this long; a load in kg with no
# 1RM to compare with counts as a moderate session.
GYM_SECONDS_PER_REP = 4.0
GYM_KG_INTENSITY = 0.65


def expand(items: Sequence[WorkoutStep | RepeatBlock | InnerRepeat]) -> Iterator[WorkoutStep]:
    """The steps in the order they are ridden, repeats unrolled."""
    for item in items:
        if isinstance(item, WorkoutStep):
            yield item
        else:
            for _ in range(item.count):
                yield from expand(item.steps)


def is_track(items: Sequence[WorkoutStep | RepeatBlock | InnerRepeat]) -> bool:
    return any(step.is_track for step in expand(items))


def step_distance_m(step: WorkoutStep, track_length_m: float) -> float | None:
    """Its own distance or laps, else its event's; None for a timed or open step."""
    if step.distance_m is not None:
        return step.distance_m
    if step.laps is not None:
        return step.laps * track_length_m
    if step.duration_s is None and step.event_key is not None:
        event = STANDARD_EVENTS_BY_KEY[step.event_key]
        return event.distance_m if event.distance_m is not None else track_length_m
    return None


def run_speed_mps(step: WorkoutStep, threshold_pace_s_per_km: float | None) -> float:
    """The speed a running step is run at: its pace target's middle, else a
    share of threshold."""
    threshold = threshold_pace_s_per_km or DEFAULT_THRESHOLD_PACE_S_PER_KM
    if step.pace is not None:
        slow, fast = step.pace.speeds_mps(threshold)
        return (slow + fast) / 2
    share = 1.0 if step.kind == StepKind.WORK else EASY_RUN_SHARE
    return share * 1000 / threshold


def step_duration_s(
    step: WorkoutStep,
    track_length_m: float,
    *,
    sport: str = "cycling",
    threshold_pace_s_per_km: float | None = None,
) -> float | None:
    """None for an open step."""
    if step.duration_s is not None:
        return float(step.duration_s)
    if step.hold_s is not None or (step.sets is not None and step.reps is not None):
        sets = step.sets or 1
        per_set = step.hold_s if step.hold_s is not None else step.reps * GYM_SECONDS_PER_REP
        per_set *= 2 if step.per_side else 1
        return sets * per_set + (sets - 1) * (step.rest_s or 0)
    distance = step_distance_m(step, track_length_m)
    if distance is None:
        return None
    if sport == "running":
        return distance / run_speed_mps(step, threshold_pace_s_per_km)
    if step.target_time_ms is not None and step.event_key is not None:
        event = STANDARD_EVENTS_BY_KEY[step.event_key]
        event_distance = event.distance_m if event.distance_m is not None else track_length_m
        return distance / (event_distance / (step.target_time_ms / 1000))
    return distance / NOMINAL_SPEED_MPS.get(step.kind, EASY_SPEED_MPS)


def _power_fractions(step: WorkoutStep, ftp_w: float | None) -> tuple[float, float] | None:
    """The power target as fractions of FTP (low, high); None without one,
    or for watts when the FTP isn't known."""
    if step.power is None:
        return None
    high = step.power.high if step.power.high is not None else step.power.low
    if step.power.unit == "ftp_pct":
        return step.power.low / 100, high / 100
    if ftp_w is None:
        return None
    return step.power.low / ftp_w, high / ftp_w


def _hr_intensity(step: WorkoutStep, lthr: float | None, max_hr: float | None) -> float | None:
    """A heart-rate target's middle as a share of LTHR (≈ the intensity factor)."""
    if step.heart_rate is None:
        return None
    threshold = lthr or (max_hr * LTHR_FROM_MAX_HR if max_hr else None)
    if step.heart_rate.unit == "lthr_pct":
        high = step.heart_rate.high if step.heart_rate.high is not None else step.heart_rate.low
        return (step.heart_rate.low + high) / 200
    bpm = step.heart_rate.bpm(lthr=lthr, max_hr=max_hr)
    if bpm is None or threshold is None:
        return None
    return (bpm[0] + bpm[1]) / 2 / threshold


def gym_intensity(step: WorkoutStep) -> float | None:
    """A gym load as an intensity factor: 0.55 at 50 % of 1RM or less up to
    0.80 at 95 % or more; 5 reps in reserve 0.60 up to 0.80 at failure;
    kilograms (no 1RM here) `GYM_KG_INTENSITY`."""
    if step.load is None:
        return None
    value = step.load.mid()
    if step.load.unit == "one_rm_pct":
        share = min(max((value - 50) / 45, 0.0), 1.0)
        return round(0.55 + 0.25 * share, 3)
    if step.load.unit == "rir":
        return round(0.80 - 0.04 * min(value, 5), 3)
    return GYM_KG_INTENSITY


def estimate(
    items: Sequence[WorkoutStep | RepeatBlock | InnerRepeat],
    *,
    track_length_m: float | None = None,
    ftp_w: float | None = None,
    sport: str = "cycling",
    threshold_pace_s_per_km: float | None = None,
    lthr: float | None = None,
    max_hr: float | None = None,
) -> WorkoutEstimate:
    track_length = track_length_m or DEFAULT_TRACK_LENGTH_M
    running = sport == "running"
    segments: list[ProfileSegment] = []
    elapsed = tss = unrated = 0.0
    rated = False
    open_steps = 0
    for step in expand(items):
        duration = step_duration_s(
            step, track_length, sport=sport, threshold_pace_s_per_km=threshold_pace_s_per_km
        )
        if duration is None:
            open_steps += 1
            continue
        # A run is rated by pace (its power, if any, isn't scored); a ride by power.
        fractions = None if running else _power_fractions(step, ftp_w)
        pace = step.pace.speed_fractions(threshold_pace_s_per_km) if running and step.pace else None
        if pace is None and running and step.pace is not None and threshold_pace_s_per_km is None:
            pace = step.pace.speed_fractions(DEFAULT_THRESHOLD_PACE_S_PER_KM)
        hr = _hr_intensity(step, lthr, max_hr)
        gym = gym_intensity(step)
        if fractions is not None or pace is not None:
            low, high = fractions or pace
            intensity = (low + high) / 2
            tss += training_stress_score(duration, intensity, 1.0)
        elif gym is not None:
            intensity = gym
            tss += training_stress_score(duration, intensity, 1.0)
        elif hr is not None:
            intensity = hr
            tss += training_stress_score(duration, intensity, 1.0)
        elif step.rpe is not None:
            intensity = 0.30 + 0.08 * step.rpe  # the IF behind `srpe_training_stress`
            tss += srpe_training_stress(step.rpe, duration)
        else:
            intensity = None
            unrated += duration
        rated = rated or intensity is not None
        segments.append(
            ProfileSegment(
                start_s=elapsed,
                duration_s=duration,
                kind=step.kind,
                label=step.label,
                intensity=intensity,
                power_low=fractions[0] if fractions else None,
                power_high=fractions[1] if fractions else None,
                is_track=step.is_track,
                pace_low=pace[0] if pace else None,
                pace_high=pace[1] if pace else None,
            )
        )
        elapsed += duration
    return WorkoutEstimate(
        duration_s=elapsed,
        tss=round(tss, 1) if rated else None,
        unrated_s=unrated,
        open_steps=open_steps,
        segments=segments,
    )


@dataclass(frozen=True)
class Thresholds:
    """An athlete's numbers on a day, for estimating a scheduled workout."""

    ftp_w: float | None = None
    threshold_pace_s_per_km: float | None = None
    lthr: float | None = None
    max_hr: float | None = None


def estimate_with(
    items: Sequence[WorkoutStep | RepeatBlock | InnerRepeat],
    sport: str | None,
    thresholds: Thresholds,
    *,
    track_length_m: float | None = None,
) -> WorkoutEstimate:
    return estimate(
        items,
        track_length_m=track_length_m,
        ftp_w=thresholds.ftp_w,
        sport=sport or "cycling",
        threshold_pace_s_per_km=thresholds.threshold_pace_s_per_km,
        lthr=thresholds.lthr,
        max_hr=thresholds.max_hr,
    )


def infer_sport(items: Sequence[WorkoutStep | RepeatBlock | InnerRepeat]) -> str:
    """Strength for a tree with a gym exercise, running for one with a pace
    target, else cycling."""
    steps = list(expand(items))
    if any(step.is_gym for step in steps):
        return "strength"
    return "running" if any(step.pace is not None for step in steps) else "cycling"
