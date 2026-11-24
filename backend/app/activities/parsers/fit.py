import io
from datetime import datetime

import fitdecode

from app.activities.kinds import source_sport

from app.activities.parsers.base import ActivityParseError, Sample, build_activity, ParsedActivity


def _number(message: fitdecode.FitDataMessage, *names: str) -> float | None:
    for name in names:
        if message.has_field(name):
            value = message.get_value(name, fallback=None)
            if isinstance(value, (int, float)) and not isinstance(value, bool):
                return float(value)
    return None


def parse(content: bytes) -> ParsedActivity:
    samples: list[Sample] = []
    sport: str | None = None
    sub_sport: str | None = None
    timer_s: float | None = None
    try:
        with fitdecode.FitReader(
            io.BytesIO(content), check_crc=fitdecode.CrcCheck.RAISE, error_handling=fitdecode.ErrorHandling.RAISE
        ) as reader:
            for frame in reader:
                if not isinstance(frame, fitdecode.FitDataMessage):
                    continue
                if frame.name == "record":
                    moment = frame.get_value("timestamp", fallback=None)
                    if not isinstance(moment, datetime):
                        continue
                    cadence = _number(frame, "cadence")
                    fraction = _number(frame, "fractional_cadence")
                    if cadence is not None and fraction is not None:
                        cadence += fraction
                    step_mm = _number(frame, "step_length")
                    samples.append(
                        Sample(
                            time=moment,
                            power_w=_number(frame, "power"),
                            heart_rate=_number(frame, "heart_rate"),
                            cadence=cadence,
                            speed_mps=_number(frame, "enhanced_speed", "speed"),
                            distance_m=_number(frame, "distance"),
                            altitude_m=_number(frame, "enhanced_altitude", "altitude"),
                            stride_length_m=step_mm / 1000 if step_mm is not None else None,
                            vertical_oscillation_mm=_number(frame, "vertical_oscillation"),
                            ground_contact_ms=_number(frame, "stance_time"),
                            vertical_ratio_pct=_number(frame, "vertical_ratio"),
                        )
                    )
                elif frame.name == "session":
                    sport = sport or frame.get_value("sport", fallback=None)
                    sub_sport = sub_sport or frame.get_value("sub_sport", fallback=None)
                    timer = _number(frame, "total_timer_time")
                    if timer is not None:
                        timer_s = (timer_s or 0.0) + timer
    except fitdecode.FitError as exc:
        raise ActivityParseError(f"corrupt FIT file: {exc}") from exc
    return build_activity(
        samples, sport=source_sport(str(sport) if sport else None, str(sub_sport) if sub_sport else None), timer_s=timer_s
    )
