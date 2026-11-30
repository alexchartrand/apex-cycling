import math
import statistics
from dataclasses import dataclass, field
from datetime import datetime, timezone

from app.activities.kinds import classify, is_running

# Bounds on what a sensor can plausibly report; anything outside is a glitch
# (a power meter spiking to 65535 W, a strap reading 0 bpm) and becomes "no reading".
_PLAUSIBLE = {
    "power_w": (0, 3000),
    "heart_rate": (20, 250),
    "cadence": (0, 250),
    "speed_mps": (0, 40),
    "stride_length_m": (0.2, 3.5),
    "vertical_oscillation_mm": (10, 250),
    "ground_contact_ms": (80, 800),
    "vertical_ratio_pct": (1, 30),
}

# Every channel a recording can carry besides time, in storage order.
CHANNELS = (
    "power_w",
    "heart_rate",
    "cadence",
    "speed_mps",
    "distance_m",
    "altitude_m",
    "stride_length_m",
    "vertical_oscillation_mm",
    "ground_contact_ms",
    "vertical_ratio_pct",
)

# Watches count a run's cadence per leg (strides/min, ~80–100); runners speak
# in steps per minute (~160–190). A run whose typical cadence is below this is
# per-leg and doubled; one already in steps/min (some apps) is left alone.
_PER_LEG_CADENCE_BELOW = 120

# GPS: a fix implying a jump faster than this from the last kept one is a
# glitch (multipath, a bad first fix) and adds no distance. After this many
# rejected fixes in a row the trace is trusted again from where it is now
# (the receiver really moved — a lost signal regained far away), without
# counting the jump.
MAX_GPS_SPEED_MPS = 35.0
MAX_REJECTED_FIXES = 5
# Speed derived from distance spans at least this much time on each side of
# the sample, so the metre-scale jitter between 1 Hz fixes doesn't read as
# bursts of speed; never across a pause.
SPEED_HALF_WINDOW_S = 2.0
PAUSE_GAP_S = 10.0

# A day and a half of 1 Hz recording. Stops a crafted file from allocating
# arrays without bound; no real ride comes close.
MAX_SAMPLES = 130_000


class ActivityParseError(ValueError):
    """The file isn't a usable activity (corrupt, empty, wrong format)."""


@dataclass
class Sample:
    time: datetime
    power_w: float | None = None
    heart_rate: float | None = None
    cadence: float | None = None
    speed_mps: float | None = None
    distance_m: float | None = None
    altitude_m: float | None = None
    # Running dynamics (a running watch, HRM-Pro, footpod).
    stride_length_m: float | None = None
    vertical_oscillation_mm: float | None = None
    ground_contact_ms: float | None = None
    vertical_ratio_pct: float | None = None
    # GPX has no distance field: the parser keeps the position to derive it.
    latitude: float | None = None
    longitude: float | None = None


@dataclass
class ParsedActivity:
    """A recording in the shape every source (file or API) is reduced to.

    `time_s` is seconds since `start_time`, strictly increasing; every other
    channel is either absent (the file doesn't carry it) or a list as long as
    `time_s` with `None` where there was no reading.
    """

    start_time: datetime
    time_s: list[float]
    channels: dict[str, list[float | None]]
    sport: str | None = None
    name: str | None = None
    # The device's own timer (excludes pauses) when the file states one.
    timer_s: float | None = None
    extra: dict = field(default_factory=dict)

    @property
    def elapsed_s(self) -> float:
        return self.time_s[-1]


def _haversine_m(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    radius = 6_371_000.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    a = math.sin((p2 - p1) / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(math.radians(lon2 - lon1) / 2) ** 2
    return 2 * radius * math.asin(math.sqrt(a))


def _as_utc(moment: datetime) -> datetime:
    return moment.replace(tzinfo=timezone.utc) if moment.tzinfo is None else moment.astimezone(timezone.utc)


def build_activity(
    samples: list[Sample], *, sport: str | None = None, name: str | None = None, timer_s: float | None = None
) -> ParsedActivity:
    """Turns raw per-point samples into a `ParsedActivity`: orders them in
    time, drops repeated timestamps, blanks implausible readings, and fills in
    distance (from positions) and speed (from distance) when the file lacks
    them. A run's cadence is brought to steps per minute."""
    if len(samples) > MAX_SAMPLES:
        raise ActivityParseError(f"too many samples ({len(samples)})")
    timed = sorted(samples, key=lambda s: _as_utc(s.time))
    unique: list[Sample] = []
    for sample in timed:
        if not unique or _as_utc(sample.time) > _as_utc(unique[-1].time):
            unique.append(sample)
    if len(unique) < 2:
        raise ActivityParseError("the file has fewer than two timestamped points")

    start = _as_utc(unique[0].time)
    time_s = [(_as_utc(s.time) - start).total_seconds() for s in unique]

    for sample in unique:
        for channel, (low, high) in _PLAUSIBLE.items():
            value = getattr(sample, channel)
            if value is not None and not low <= value <= high:
                setattr(sample, channel, None)

    if not any(s.distance_m is not None for s in unique) and any(s.latitude is not None for s in unique):
        _distance_from_positions(unique)
    if not any(s.speed_mps is not None for s in unique) and any(s.distance_m is not None for s in unique):
        _speed_from_distance(unique, time_s)

    channels: dict[str, list[float | None]] = {}
    for channel in CHANNELS:
        values = [getattr(s, channel) for s in unique]
        if any(v is not None for v in values):
            channels[channel] = values
    if "cadence" in channels and is_running(classify(sport).value):
        channels["cadence"] = steps_per_minute(channels["cadence"])
    return ParsedActivity(start_time=start, time_s=time_s, channels=channels, sport=sport, name=name, timer_s=timer_s)


def steps_per_minute(cadence: list[float | None]) -> list[float | None]:
    """A run's cadence in steps per minute: doubled when it is per leg."""
    moving = [c for c in cadence if c]
    if not moving or statistics.median(moving) >= _PER_LEG_CADENCE_BELOW:
        return cadence
    return [None if c is None else c * 2 for c in cadence]


def _distance_from_positions(samples: list[Sample]) -> None:
    """Cumulative distance along the kept fixes. A rejected fix (and a sample
    without a position) gets the distance interpolated in time between the kept
    fixes around it, so a glitch reads as steady riding rather than a stop."""
    kept: list[tuple[int, float]] = []  # (sample index, distance there)
    total = 0.0
    anchor: Sample | None = None
    rejected = 0
    for i, sample in enumerate(samples):
        if sample.latitude is None or sample.longitude is None:
            continue
        if anchor is not None:
            step = _haversine_m(anchor.latitude, anchor.longitude, sample.latitude, sample.longitude)
            seconds = (_as_utc(sample.time) - _as_utc(anchor.time)).total_seconds()
            if step > MAX_GPS_SPEED_MPS * seconds:
                rejected += 1
                if rejected < MAX_REJECTED_FIXES:
                    continue
                step = 0.0  # trusted again from here, the jump itself not counted
            total += step
        anchor, rejected = sample, 0
        kept.append((i, total))

    if not kept:
        return
    times = [(_as_utc(s.time) - _as_utc(samples[0].time)).total_seconds() for s in samples]
    k = 0
    for i, sample in enumerate(samples):
        while k + 1 < len(kept) and kept[k + 1][0] <= i:
            k += 1
        i0, d0 = kept[k]
        if i <= i0 or k + 1 == len(kept):
            sample.distance_m = d0 if i >= i0 else 0.0
        else:
            i1, d1 = kept[k + 1]
            sample.distance_m = d0 + (d1 - d0) * (times[i] - times[i0]) / (times[i1] - times[i0])


def _speed_from_distance(samples: list[Sample], time_s: list[float]) -> None:
    """Speed over a window of about `2 × SPEED_HALF_WINDOW_S` centred on each
    sample, kept inside the stretch of recording between pauses."""
    count = len(samples)
    # First and last index of the pause-free stretch each sample belongs to.
    stretch_start = [0] * count
    for i in range(1, count):
        stretch_start[i] = i if time_s[i] - time_s[i - 1] > PAUSE_GAP_S else stretch_start[i - 1]
    stretch_end = [count - 1] * count
    for i in range(count - 2, -1, -1):
        stretch_end[i] = i if time_s[i + 1] - time_s[i] > PAUSE_GAP_S else stretch_end[i + 1]

    before = after = 0
    for i in range(count):
        # Both ends only move forward: linear overall.
        before = max(before, stretch_start[i])
        while before + 1 <= i and time_s[i] - time_s[before + 1] >= SPEED_HALF_WINDOW_S:
            before += 1
        after = max(after, i)
        while after < stretch_end[i] and time_s[after] - time_s[i] < SPEED_HALF_WINDOW_S:
            after += 1
        low, high = samples[before].distance_m, samples[after].distance_m
        if before == after or low is None or high is None:
            continue
        speed = (high - low) / (time_s[after] - time_s[before])
        samples[i].speed_mps = speed if speed >= 0 else None


def detect_format(content: bytes) -> str | None:
    if content[8:12] == b".FIT":
        return "fit"
    head = content[:4096].lstrip(b"\xef\xbb\xbf \t\r\n").lower()
    if b"<trainingcenterdatabase" in head:
        return "tcx"
    if b"<gpx" in head:
        return "gpx"
    return None


def parse_activity_file(content: bytes) -> ParsedActivity:
    """Detects the format from the content (not the file name) and parses it."""
    from app.activities.parsers import fit, gpx, tcx

    file_format = detect_format(content)
    parser = {"fit": fit.parse, "tcx": tcx.parse, "gpx": gpx.parse}.get(file_format)
    if parser is None:
        raise ActivityParseError("unsupported file: expected a FIT, TCX or GPX activity")
    parsed = parser(content)
    parsed.extra["format"] = file_format
    return parsed
