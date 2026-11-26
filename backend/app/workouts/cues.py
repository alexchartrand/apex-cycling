"""What a step tells the rider, as one line of text: label, event and start,
laps, target time, gear, RPE and notes ("Flying – flying 200 (flying
start) – 11.200 s – 50×15"); a gym step's exercise, sets × reps (or × a hold), load,
rest and tempo ("Back squat – 4×5 @ 80 % 1RM (≈ 100 kg) – rest 2:00 –
explosive up"). The Intervals.icu text, the FIT step notes,
Zwift's text events and the ERG/MRC course text all show it. Pure.
"""

from app.notifications.messages import DEFAULT_LOCALE, event_name, format_time
from app.workouts.lifts import lift_name
from app.workouts.schemas import WorkoutStep

_WORDS = {
    "en": {
        "standing": "standing start",
        "flying": "flying start",
        "laps": "{n} laps",
        "lap": "1 lap",
        "per_side": "each side",
        "rest": "rest {t}",
        "rir": "{n} RIR",
        "one_rm": "{n} % 1RM",
    },
    "fr": {
        "standing": "départ arrêté",
        "flying": "départ lancé",
        "laps": "{n} tours",
        "lap": "1 tour",
        "per_side": "de chaque côté",
        "rest": "repos {t}",
        "rir": "{n} RIR",
        "one_rm": "{n} % 1RM",
    },
}


def _num(value: float, locale: str) -> str:
    text = f"{value:g}"
    return text.replace(".", ",") if locale == "fr" else text


def _span(low: float, high: float | None, locale: str) -> str:
    return _num(low, locale) if high is None or high == low else f"{_num(low, locale)}–{_num(high, locale)}"


def _clock(seconds: int) -> str:
    return f"{seconds // 60}:{seconds % 60:02d}"


def load_text(step: WorkoutStep, locale: str = DEFAULT_LOCALE, one_rm_kg: float | None = None) -> str | None:
    """"80 % 1RM (≈ 100 kg)", "60 kg", "2 RIR"; the kg of a % load only when
    the lift's 1RM is known, rounded to 2.5 kg (the smallest plate pair)."""
    load = step.load
    if load is None:
        return None
    words = _WORDS.get(locale, _WORDS[DEFAULT_LOCALE])
    span = _span(load.low, load.high, locale)
    if load.unit == "kg":
        return f"{span} kg"
    if load.unit == "rir":
        return words["rir"].format(n=span)
    text = words["one_rm"].format(n=span)
    if one_rm_kg:
        kg = [round(one_rm_kg * v / 100 / 2.5) * 2.5 for v in (load.low, load.high or load.low)]
        text += f" (≈ {_span(kg[0], kg[1] if kg[1] != kg[0] else None, locale)} kg)"
    return text


def gym_parts(step: WorkoutStep, locale: str = DEFAULT_LOCALE, one_rm_kg: float | None = None) -> list[str]:
    """Sets × reps @ load, rest, tempo — empty for a step that isn't an exercise."""
    words = _WORDS.get(locale, _WORDS[DEFAULT_LOCALE])
    parts: list[str] = []
    volume = ""
    hold = f"{step.hold_s} s" if step.hold_s is not None and step.hold_s < 60 else None
    if step.hold_s is not None and hold is None:
        hold = _clock(step.hold_s)
    if step.sets is not None or step.reps is not None or hold:
        volume = "×".join(str(n) for n in (step.sets, step.reps, hold) if n is not None)
        if step.per_side:
            volume += f" {words['per_side']}"
    load = load_text(step, locale, one_rm_kg)
    if volume or load:
        parts.append(" @ ".join(p for p in (volume, load) if p))
    if step.rest_s:
        parts.append(words["rest"].format(t=_clock(step.rest_s)))
    if step.tempo:
        parts.append(step.tempo)
    return parts


def language(locale: str | None) -> str:
    """A saved locale ("fr-CA", None…) as one of the languages cues are written in."""
    return locale[:2] if locale and locale[:2] in _WORDS else DEFAULT_LOCALE


def step_name(step: WorkoutStep, locale: str = DEFAULT_LOCALE) -> str | None:
    """A short title: the label, else the event or the lift."""
    if step.label:
        return step.label
    if step.lift:
        return lift_name(step.lift, locale)
    return event_name(step.event_key, locale) if step.event_key else None


def step_cue(step: WorkoutStep, locale: str = DEFAULT_LOCALE, one_rms: dict[str, float] | None = None) -> str:
    """`one_rms`: the athlete's 1RM per lift, to show a % load in kg."""
    words = _WORDS.get(locale, _WORDS[DEFAULT_LOCALE])
    parts: list[str] = []
    if step.label:
        parts.append(step.label)
    elif step.lift:
        parts.append(lift_name(step.lift, locale))
    if step.event_key:
        event = event_name(step.event_key, locale)
        if step.start_type is not None and step.start_type.value in words:
            event = f"{event} ({words[step.start_type.value]})"
        parts.append(event)
    if step.laps is not None and step.duration_s is None:
        parts.append(words["lap"] if step.laps == 1 else words["laps"].format(n=step.laps))
    if step.target_time_ms is not None:
        parts.append(format_time(step.target_time_ms))
    if step.gear is not None:
        parts.append(f"{step.gear.chainring_teeth}×{step.gear.cog_teeth}")
    parts.extend(gym_parts(step, locale, (one_rms or {}).get(step.lift) if step.lift else None))
    if step.rpe is not None:
        parts.append(f"RPE {step.rpe}")
    if step.notes:
        parts.append(step.notes)
    return " ".join(" – ".join(parts).split())
