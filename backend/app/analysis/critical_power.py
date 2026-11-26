"""Critical power and W′ from a mean-maximal power curve, and an FTP estimate
— pure functions over (duration, power) pairs.

The two-parameter model: work to exhaustion is linear in time, `W = CP·t + W′`,
so a least-squares line through (t, P·t) gives CP as its slope and W′ as its
intercept. It only holds for efforts of roughly 2–20 minutes (shorter ones draw
on the sprint reserve, longer ones on fatigue), so the fit uses the standard
durations in that band and needs efforts at both ends of it.
"""

from collections.abc import Iterable, Sequence
from dataclasses import dataclass

# The fit band, in seconds.
FIT_MIN_S = 180
FIT_MAX_S = 1200
# The efforts must reach down to short ones and up to long ones, or the slope
# and the intercept can't be told apart.
FIT_SHORTEST_NEEDED_S = 360
FIT_LONGEST_NEEDED_S = 720
MIN_FIT_POINTS = 3

# FTP ≈ 95 % of the best 20-minute power (the usual field-test rule).
FTP_FROM_20_MIN = 0.95
FTP_SOURCE_S = 1200
# The best hour is FTP by definition, and a floor: when it beats 95 % of the
# best 20 minutes (an even-paced hour), it is the estimate.
FTP_HOUR_S = 3600
# Without a 20-minute effort: FTP ≈ 96 % of CP. A CP fitted on 3–20 min efforts
# sits a few percent above the power held for an hour, so it is scaled down;
# only a tight fit is used, the bar the power-profile card trusts a fit at.
FTP_FROM_CP = 0.96
CP_MIN_R_SQUARED = 0.98

# FTP tests: protocol → (the ride's best power over this many seconds, × share).
# Ramp: 75 % of the best minute; 8 min (Carmichael, two efforts): 90 % of the
# better one; 20 min: 95 %. A test is the hardest part of its ride, so the
# ride's own best power at that duration is the test effort.
TEST_PROTOCOLS: dict[str, tuple[int, float]] = {"ramp": (60, 0.75), "8min": (480, 0.90), "20min": (1200, 0.95)}
TEST_BASIS = {"ramp": "ramp_test", "8min": "test_8min", "20min": "test_20min"}
# A suggestion within this share of the current FTP isn't worth a prompt.
SUGGESTION_MARGIN = 0.02


@dataclass(frozen=True)
class CriticalPowerFit:
    cp_w: float
    w_prime_j: float
    r_squared: float
    points: int


def fit_critical_power(curve: Iterable[tuple[int, float]]) -> CriticalPowerFit | None:
    """Fits CP and W′ to the (duration s, best mean power W) pairs inside the
    fit band; None without enough spread or when the line isn't physical
    (a falling slope, or a negative W′ intercept). A loose fit is still returned
    with its R², for the caller to judge."""
    points = sorted((t, p) for t, p in curve if FIT_MIN_S <= t <= FIT_MAX_S and p > 0)
    if len(points) < MIN_FIT_POINTS:
        return None
    if points[0][0] > FIT_SHORTEST_NEEDED_S or points[-1][0] < FIT_LONGEST_NEEDED_S:
        return None

    times = [float(t) for t, _ in points]
    work = [t * p for t, p in points]
    n = len(points)
    mean_t, mean_w = sum(times) / n, sum(work) / n
    spread = sum((t - mean_t) ** 2 for t in times)
    slope = sum((t - mean_t) * (w - mean_w) for t, w in zip(times, work)) / spread
    intercept = mean_w - slope * mean_t
    if slope <= 0 or intercept < 0:
        return None

    residual = sum((w - (slope * t + intercept)) ** 2 for t, w in zip(times, work))
    total = sum((w - mean_w) ** 2 for w in work)
    return CriticalPowerFit(
        cp_w=slope, w_prime_j=intercept, r_squared=1 - residual / total if total else 1.0, points=n
    )


def predicted_power(fit: CriticalPowerFit, duration_s: float) -> float:
    """What the model says the rider can hold for `duration_s`."""
    return fit.cp_w + fit.w_prime_j / duration_s


@dataclass(frozen=True)
class FtpEstimate:
    ftp_w: float
    # "best_20min": FTP_FROM_20_MIN × `source_power_w` over `source_duration_s`;
    # "best_60min": `source_power_w`, the best hour;
    # "critical_power": FTP_FROM_CP × `fit.cp_w`;
    # "ramp_test" / "test_8min" / "test_20min": a planned test's ride, `source_*`
    # its best power over the protocol's duration (`TEST_PROTOCOLS`).
    basis: str
    source_duration_s: int | None = None
    source_power_w: float | None = None
    fit: CriticalPowerFit | None = None


def estimate_ftp(curve: Sequence[tuple[int, float]]) -> FtpEstimate | None:
    """The higher of 95 % of the best 20-minute power and the best hour; without
    a 20-minute effort (so without an hour either), 96 % of CP when the curve
    gives a tight CP fit (which needs an effort of 12 min or more); else None."""
    best = {duration_s: power_w for duration_s, power_w in curve if power_w > 0}
    if FTP_SOURCE_S in best:
        twenty = best[FTP_SOURCE_S] * FTP_FROM_20_MIN
        hour = best.get(FTP_HOUR_S)
        if hour is not None and hour > twenty:
            return FtpEstimate(ftp_w=hour, basis="best_60min", source_duration_s=FTP_HOUR_S, source_power_w=hour)
        return FtpEstimate(
            ftp_w=twenty, basis="best_20min", source_duration_s=FTP_SOURCE_S, source_power_w=best[FTP_SOURCE_S]
        )
    fit = fit_critical_power(curve)
    if fit is not None and fit.r_squared >= CP_MIN_R_SQUARED:
        return FtpEstimate(ftp_w=fit.cp_w * FTP_FROM_CP, basis="critical_power", fit=fit)
    return None


def ftp_from_test(protocol: str, ride_curve: Sequence[tuple[int, float]]) -> FtpEstimate | None:
    """The FTP a test ride gives by its protocol, None for an unknown protocol
    or a ride without power at the protocol's duration."""
    if protocol not in TEST_PROTOCOLS:
        return None
    duration_s, share = TEST_PROTOCOLS[protocol]
    power_w = next((p for t, p in ride_curve if t == duration_s and p > 0), None)
    if power_w is None:
        return None
    return FtpEstimate(
        ftp_w=power_w * share, basis=TEST_BASIS[protocol], source_duration_s=duration_s, source_power_w=power_w
    )


def highest(estimates: Iterable[FtpEstimate | None]) -> FtpEstimate | None:
    """The highest estimate (the first one on a tie), None when there are none."""
    best: FtpEstimate | None = None
    for estimate in estimates:
        if estimate is not None and (best is None or estimate.ftp_w > best.ftp_w):
            best = estimate
    return best


def worth_suggesting(suggested_w: float, current_w: float | None) -> bool:
    """A suggestion is made when there is no FTP yet or the data moved it by
    more than the margin, either way."""
    if current_w is None or current_w <= 0:
        return True
    return abs(suggested_w - current_w) / current_w > SUGGESTION_MARGIN
