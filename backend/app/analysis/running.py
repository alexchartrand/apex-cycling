"""Running metrics — pure functions over plain lists.

Conventions:
- **Grade-adjusted pace (GAP)**: each sample's speed scaled by how much more
  (or less) energy a metre costs at its grade than on the flat, Minetti et al.
  (2002)'s cost of running, `C(i)` J/kg/m for a gradient `i`. The grade is
  measured over `GRADE_WINDOW_M` of distance so GPS/barometer noise doesn't
  turn into ±40 % slopes, and clamped to ±`MAX_GRADE` (the polynomial's range).
- **Normalized graded speed (NGP)**: the normalized-power algorithm (30 s
  rolling mean, 4th-power mean) over the 1 Hz GAP speed, pauses skipped — so
  intervals weigh more than their average, as for power.
- **rTSS** = hours x (NGP / threshold speed)^2 x 100, threshold speed being
  the pace the runner holds for about an hour. **hrTSS**, the fallback without
  a pace (a treadmill without a footpod), uses the heart-rate reserve share of
  the threshold heart rate (LTHR) as intensity.
- **Zones**: Friel's seven pace zones (as shares of threshold *speed*) and five
  heart-rate zones as shares of LTHR.
- **Best efforts**: the fastest time over each of `RUNNING_DISTANCES`, found
  on the recorded distance (elapsed time, interpolated at the window edges).
- **Critical speed** reuses the critical-power model (`distance = CS·t + D′`)
  on the best efforts; **race predictions** use Riegel's `T2 = T1·(D2/D1)^1.06`.
"""

import math
from bisect import bisect_left
from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from app.analysis import critical_power, metrics

# --- distances ------------------------------------------------------------

# Key → metres. The keys are the vocabulary of best efforts, the pace curve,
# race predictions and running goals; never rename one.
RUNNING_DISTANCES: dict[str, float] = {
    "400m": 400.0,
    "800m": 800.0,
    "1k": 1000.0,
    "1500m": 1500.0,
    "mile": 1609.344,
    "2k": 2000.0,
    "3k": 3000.0,
    "5k": 5000.0,
    "10k": 10000.0,
    "15k": 15000.0,
    "half": 21097.5,
    "marathon": 42195.0,
}

# The races predictions are made for.
PREDICTED_RACES: tuple[str, ...] = ("1500m", "mile", "5k", "10k", "half", "marathon")
# A best effort shorter than this says too little about endurance to predict a race.
MIN_PREDICTION_SOURCE_M = 1500.0
RIEGEL_EXPONENT = 1.06

# Threshold pace ≈ what a runner holds for an hour.
THRESHOLD_DURATION_S = 3600.0
# Critical speed sits near 30–40-minute race pace; one-hour pace is a few
# percent slower.
THRESHOLD_FROM_CS = 0.95
# A suggestion within this share of the current threshold isn't worth a prompt.
SUGGESTION_MARGIN = critical_power.SUGGESTION_MARGIN

# --- grade ------------------------------------------------------------------

GRADE_WINDOW_M = 30.0
MAX_GRADE = 0.45
_FLAT_COST = 3.6


def running_cost(grade: float) -> float:
    """Minetti's energy cost of running, J/kg/m, at gradient `grade` (0.1 = 10 %)."""
    i = max(-MAX_GRADE, min(MAX_GRADE, grade))
    return 155.4 * i**5 - 30.4 * i**4 - 43.3 * i**3 + 46.3 * i**2 + 19.5 * i + _FLAT_COST


def gap_factor(grade: float) -> float:
    """How many flat metres one metre at `grade` is worth."""
    return running_cost(grade) / _FLAT_COST


def _interpolate(xs: Sequence[float], ys: Sequence[float], x: float) -> float:
    k = bisect_left(xs, x)
    if k <= 0:
        return ys[0]
    if k >= len(xs):
        return ys[-1]
    x0, x1 = xs[k - 1], xs[k]
    if x1 == x0:
        return ys[k]
    return ys[k - 1] + (ys[k] - ys[k - 1]) * (x - x0) / (x1 - x0)


def grades(distance_m: Sequence[float | None], altitude_m: Sequence[float | None]) -> list[float | None]:
    """The gradient at each sample, over `GRADE_WINDOW_M` centred on it; None
    where there is no distance. Without altitude every grade is 0."""
    points = [(d, a) for d, a in zip(distance_m, altitude_m) if d is not None and a is not None]
    # Distance never decreases; keep the first altitude of a repeated distance.
    xs: list[float] = []
    ys: list[float] = []
    for d, a in points:
        if not xs or d > xs[-1]:
            xs.append(d)
            ys.append(a)
    out: list[float | None] = []
    for d in distance_m:
        if d is None:
            out.append(None)
        elif len(xs) < 2:
            out.append(0.0)
        else:
            low, high = max(xs[0], d - GRADE_WINDOW_M / 2), min(xs[-1], d + GRADE_WINDOW_M / 2)
            span = high - low
            if span < GRADE_WINDOW_M / 3:
                out.append(0.0)
            else:
                grade = (_interpolate(xs, ys, high) - _interpolate(xs, ys, low)) / span
                out.append(max(-MAX_GRADE, min(MAX_GRADE, grade)))
    return out


def gap_speeds(
    speed_mps: Sequence[float | None], distance_m: Sequence[float | None] | None, altitude_m: Sequence[float | None] | None
) -> list[float | None]:
    """Grade-adjusted speed per sample (the recorded speed when there's no
    elevation to adjust for)."""
    if distance_m is None or altitude_m is None:
        return list(speed_mps)
    slope = grades(distance_m, altitude_m)
    return [None if v is None else v * (gap_factor(g) if g is not None else 1.0) for v, g in zip(speed_mps, slope)]


@dataclass(frozen=True)
class GradedSpeed:
    ngp_mps: float | None
    avg_gap_mps: float | None


MOVING_SPEED_MPS = 0.5


def graded_speed(time_s: Sequence[float], gap: Sequence[float | None]) -> GradedSpeed:
    """Normalized graded speed and the average grade-adjusted speed while
    moving."""
    series = metrics.resample_1hz(time_s, gap, pauses="skip")
    moving = [v for v in series if v > MOVING_SPEED_MPS]
    return GradedSpeed(
        ngp_mps=metrics.normalized_power(series),
        avg_gap_mps=sum(moving) / len(moving) if moving else None,
    )


# --- load ---------------------------------------------------------------------

DEFAULT_RESTING_HR = 60.0
# Without an entered LTHR, it is taken as about this share of max HR (heart-rate
# TSS and workout estimates).
LTHR_FROM_MAX_HR = 0.9


def pace_to_speed(seconds_per_km: float) -> float:
    return 1000.0 / seconds_per_km


def speed_to_pace(speed_mps: float) -> float:
    return 1000.0 / speed_mps


def running_tss(duration_s: float, ngp_mps: float, threshold_speed_mps: float) -> float:
    return duration_s / 3600 * (ngp_mps / threshold_speed_mps) ** 2 * 100


def hr_tss(duration_s: float, avg_hr: float, lthr: float, resting_hr: float | None) -> float | None:
    """Intensity = the share of the heart-rate reserve up to LTHR that the
    average reached; None when LTHR isn't above rest."""
    rest = resting_hr or DEFAULT_RESTING_HR
    if lthr <= rest:
        return None
    intensity = max(0.0, (avg_hr - rest) / (lthr - rest))
    return duration_s / 3600 * intensity**2 * 100


# --- zones --------------------------------------------------------------------

# Friel's run pace zones (1, 2, 3, 4, 5a, 5b, 5c) as upper bounds in shares of
# threshold *speed*: zone 1 is slower than 129 % of threshold pace time, etc.
PACE_ZONE_LIMITS = (1 / 1.29, 1 / 1.14, 1 / 1.06, 1 / 1.01, 1 / 0.97, 1 / 0.90)
# Heart-rate zones 1–4 as shares of LTHR (zone 5 is above it).
LTHR_ZONE_LIMITS = (0.85, 0.90, 0.95, 1.00)


def pace_zone_limits(threshold_speed_mps: float) -> list[float]:
    return [share * threshold_speed_mps for share in PACE_ZONE_LIMITS]


def lthr_zone_limits(lthr: float) -> list[float]:
    return [share * lthr for share in LTHR_ZONE_LIMITS]


def moving_series(time_s: Sequence[float], speed: Sequence[float | None]) -> list[float]:
    """1 Hz speed while moving (for time in pace zones; standing still isn't zone 1)."""
    return [v for v in metrics.resample_1hz(time_s, speed, pauses="skip") if v > MOVING_SPEED_MPS]


# --- best efforts ---------------------------------------------------------------


def best_efforts(
    time_s: Sequence[float], distance_m: Sequence[float | None], distances: Mapping[str, float] = RUNNING_DISTANCES
) -> dict[str, float]:
    """Key → the fastest elapsed seconds the recording covers that distance in.
    Two pointers over the (time, distance) samples; the start of each window is
    interpolated to where exactly `distance` before its end was reached."""
    points = [(t, d) for t, d in zip(time_s, distance_m) if d is not None]
    clean: list[tuple[float, float]] = []
    for t, d in points:
        if not clean or d >= clean[-1][1]:
            clean.append((t, d))
    if len(clean) < 2:
        return {}
    times = [t for t, _ in clean]
    dists = [d for _, d in clean]
    total = dists[-1] - dists[0]
    out: dict[str, float] = {}
    for key, target in distances.items():
        if target > total:
            continue
        best = math.inf
        i = 0
        for j in range(1, len(clean)):
            # Advance `i` to the last sample still at least `target` before `j`.
            while i + 1 < j and dists[j] - dists[i + 1] >= target:
                i += 1
            if dists[j] - dists[i] < target:
                continue
            start_d = dists[j] - target
            span = dists[i + 1] - dists[i]
            start_t = times[i] + (times[i + 1] - times[i]) * ((start_d - dists[i]) / span if span > 0 else 0.0)
            best = min(best, times[j] - start_t)
        if best < math.inf and best > 0:
            out[key] = best
    return out


# --- profile ----------------------------------------------------------------------


@dataclass(frozen=True)
class CriticalSpeedFit:
    cs_mps: float
    d_prime_m: float
    r_squared: float
    points: int


def fit_critical_speed(efforts: Mapping[str, float]) -> CriticalSpeedFit | None:
    """`distance = CS·t + D′` through the best efforts that lasted 3–20 min —
    the critical-power fit with speed in place of power."""
    pairs = []
    for key, seconds in efforts.items():
        meters = RUNNING_DISTANCES.get(key)
        if meters and seconds > 0:
            pairs.append((round(seconds), meters / seconds))
    fit = critical_power.fit_critical_power(pairs)
    if fit is None:
        return None
    return CriticalSpeedFit(cs_mps=fit.cp_w, d_prime_m=fit.w_prime_j, r_squared=fit.r_squared, points=fit.points)


def riegel_time(source_m: float, source_s: float, target_m: float) -> float:
    return source_s * (target_m / source_m) ** RIEGEL_EXPONENT


def riegel_distance(source_m: float, source_s: float, target_s: float) -> float:
    return source_m * (target_s / source_s) ** (1 / RIEGEL_EXPONENT)


@dataclass(frozen=True)
class RacePrediction:
    key: str
    time_s: float
    source_key: str


def _nearest_source(efforts: Mapping[str, float], target_m: float) -> str | None:
    usable = [k for k in efforts if RUNNING_DISTANCES.get(k, 0) >= MIN_PREDICTION_SOURCE_M]
    if not usable:
        return None
    return min(usable, key=lambda k: abs(math.log(RUNNING_DISTANCES[k] / target_m)))


def predict_races(efforts: Mapping[str, float], races: Sequence[str] = PREDICTED_RACES) -> list[RacePrediction]:
    """A time per race from the best effort nearest to it in distance (on a
    log scale: a 10 km says more about a half than a mile does)."""
    out = []
    for key in races:
        source = _nearest_source(efforts, RUNNING_DISTANCES[key])
        if source is None:
            continue
        time_s = riegel_time(RUNNING_DISTANCES[source], efforts[source], RUNNING_DISTANCES[key])
        out.append(RacePrediction(key=key, time_s=time_s, source_key=source))
    return out


def predict_time(efforts: Mapping[str, float], target_m: float) -> tuple[float, str] | None:
    """(seconds, source key) for any distance."""
    source = _nearest_source(efforts, target_m)
    if source is None:
        return None
    return riegel_time(RUNNING_DISTANCES[source], efforts[source], target_m), source


def suggest_threshold_speed(efforts: Mapping[str, float], fit: CriticalSpeedFit | None) -> tuple[float, str] | None:
    """(speed, basis) — `THRESHOLD_FROM_CS` of critical speed when the fit
    exists ("critical_speed"), else the one-hour pace Riegel gives from the
    best effort nearest an hour ("riegel")."""
    if fit is not None:
        return fit.cs_mps * THRESHOLD_FROM_CS, "critical_speed"
    usable = [k for k in efforts if RUNNING_DISTANCES[k] >= 3000.0]
    if not usable:
        return None
    source = min(usable, key=lambda k: abs(math.log(efforts[k] / THRESHOLD_DURATION_S)))
    meters = riegel_distance(RUNNING_DISTANCES[source], efforts[source], THRESHOLD_DURATION_S)
    return meters / THRESHOLD_DURATION_S, "riegel"


# Threshold-pace tests: protocol → basis. "run_30min" (Friel): a 30-minute
# solo time trial, threshold = the average grade-adjusted speed of its best
# `TEST_WINDOW_S` (the last 20 minutes, the first ten being the settling in).
# "run_5k" / "run_3k": an all-out time trial over the distance, threshold = the
# one-hour speed Riegel gives from it. A test is the hardest part of its run,
# so the run's own best is the test effort.
TEST_PROTOCOLS: dict[str, str] = {"run_30min": "test_30min", "run_5k": "test_5k", "run_3k": "test_3k"}
TEST_DISTANCES: dict[str, str] = {"run_5k": "5k", "run_3k": "3k"}
TEST_WINDOW_S = 1200


@dataclass(frozen=True)
class ThresholdEstimate:
    speed_mps: float
    basis: str
    # A distance test: the best effort it reads; the 30-minute test: None and
    # `source_time_s` = `TEST_WINDOW_S`.
    source_distance_key: str | None
    source_time_s: float
    source_speed_mps: float


# The 30-minute test's heart rate counts only when the strap read most of the window.
MIN_HR_COVERAGE = 0.5


@dataclass(frozen=True)
class TestWindow:
    speed_mps: float
    # The average heart rate over the same seconds (dropouts left out): the
    # 30-minute test's LTHR (Friel). None without enough readings.
    avg_heart_rate: float | None


def best_test_window(
    time_s: Sequence[float],
    speed: Sequence[float | None],
    heart_rate: Sequence[float | None] | None = None,
    window_s: int = TEST_WINDOW_S,
) -> TestWindow | None:
    """The `window_s` seconds of best average 1 Hz speed (a pause counts as
    standing still, so the window can't straddle a stop) and the heart rate
    over them."""
    series = metrics.resample_1hz(time_s, speed, pauses="zero")
    if window_s > len(series):
        return None
    total = sum(series[:window_s])
    best, best_start = total, 0
    for start in range(1, len(series) - window_s + 1):
        total += series[start + window_s - 1] - series[start - 1]
        if total > best:
            best, best_start = total, start
    if best <= 0:
        return None
    avg_hr = None
    if heart_rate is not None:
        beats = [b for b in metrics.resample_1hz(time_s, heart_rate, pauses="zero")[best_start : best_start + window_s] if b > 0]
        if len(beats) >= MIN_HR_COVERAGE * window_s:
            avg_hr = sum(beats) / len(beats)
    return TestWindow(best / window_s, avg_hr)


# A cycling 20-minute FTP test's average heart rate runs a little above
# threshold (20 min is shorter than the hour LTHR stands for): its LTHR is
# this share of it.
LTHR_FROM_20MIN_TEST_HR = 0.95


def lthr_from_ride_test(
    time_s: Sequence[float], power: Sequence[float | None], heart_rate: Sequence[float | None]
) -> float | None:
    """The LTHR a cycling 20-minute FTP test gives: 95 % of the average heart
    rate over the ride's best `TEST_WINDOW_S` of power. None without enough
    heart-rate readings in it."""
    window = best_test_window(time_s, power, heart_rate)
    if window is None or window.avg_heart_rate is None:
        return None
    return window.avg_heart_rate * LTHR_FROM_20MIN_TEST_HR


def threshold_from_test(
    protocol: str, *, efforts: Mapping[str, float], best_window_mps: float | None
) -> ThresholdEstimate | None:
    """The threshold speed a test run gives by its protocol: `efforts` are the
    run's best efforts, `best_window_mps` its best `TEST_WINDOW_S` of
    grade-adjusted speed. None for an unknown protocol or a run that didn't
    cover the test."""
    basis = TEST_PROTOCOLS.get(protocol)
    if basis is None:
        return None
    if protocol == "run_30min":
        if best_window_mps is None:
            return None
        return ThresholdEstimate(best_window_mps, basis, None, TEST_WINDOW_S, best_window_mps)
    key = TEST_DISTANCES[protocol]
    seconds = efforts.get(key)
    if not seconds or seconds <= 0:
        return None
    meters = riegel_distance(RUNNING_DISTANCES[key], seconds, THRESHOLD_DURATION_S)
    return ThresholdEstimate(meters / THRESHOLD_DURATION_S, basis, key, seconds, RUNNING_DISTANCES[key] / seconds)


def worth_suggesting(suggested_mps: float, current_mps: float | None) -> bool:
    if current_mps is None or current_mps <= 0:
        return True
    return abs(suggested_mps - current_mps) / current_mps > SUGGESTION_MARGIN
