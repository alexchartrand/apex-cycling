"""The lifts a gym step can name, so a load in % of 1RM resolves to kg
with the athlete's recorded 1RM. Keys are stored in workouts, plans and
`athlete_lifts`: never rename one, only add."""

LIFTS: dict[str, dict[str, str]] = {
    "back_squat": {"en": "Back squat", "fr": "Squat arrière"},
    "front_squat": {"en": "Front squat", "fr": "Squat avant"},
    "deadlift": {"en": "Deadlift", "fr": "Soulevé de terre"},
    "trap_bar_deadlift": {"en": "Trap-bar deadlift", "fr": "Soulevé de terre trap bar"},
    "romanian_deadlift": {"en": "Romanian deadlift", "fr": "Soulevé de terre roumain"},
    "hip_thrust": {"en": "Hip thrust", "fr": "Hip thrust"},
    "bulgarian_split_squat": {"en": "Bulgarian split squat", "fr": "Squat bulgare"},
    "step_up": {"en": "Step-up", "fr": "Montée sur banc"},
    "leg_press": {"en": "Leg press", "fr": "Presse à cuisses"},
    "bench_press": {"en": "Bench press", "fr": "Développé couché"},
    "overhead_press": {"en": "Overhead press", "fr": "Développé militaire"},
    "row": {"en": "Barbell row", "fr": "Rowing barre"},
    "pull_up": {"en": "Weighted pull-up", "fr": "Traction lestée"},
    "power_clean": {"en": "Power clean", "fr": "Épaulé en puissance"},
    "hang_clean": {"en": "Hang clean", "fr": "Épaulé suspendu"},
}

LIFT_KEYS: tuple[str, ...] = tuple(LIFTS)

# Epley is only trusted up to about ten reps to failure.
MAX_ESTIMATE_REPS = 10


def lift_name(key: str, locale: str | None) -> str:
    names = LIFTS.get(key)
    if names is None:
        return key
    return names.get(locale or "fr", names["fr"])


def estimated_one_rm(kg: float, reps: int, rir: int = 0) -> float:
    """Epley: the 1RM a set of `reps` at `kg` with `rir` reps left in reserve
    points to. A single to failure is the 1RM itself."""
    to_failure = reps + rir
    if to_failure < 1 or to_failure > MAX_ESTIMATE_REPS:
        raise ValueError(f"An estimate needs 1-{MAX_ESTIMATE_REPS} reps to failure (reps + reps in reserve)")
    if to_failure == 1:
        return kg
    return kg * (1 + to_failure / 30)
