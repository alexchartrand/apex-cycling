"""What the gym part of a training plan is for. Stored as keys on
`TrainingPlan.strength_goals` (in priority order): never rename one, only add.
The AI coach's rules per goal are `coach_ai/prompts.STRENGTH_GOALS`."""

STRENGTH_GOALS: tuple[str, ...] = (
    "max_strength",
    "peak_power",
    "start_explosiveness",
    "running_speed",
    "running_economy",
    "strength_endurance",
    "hypertrophy",
    "general_base",
    "injury_prevention",
    "core_stability",
    "mobility",
    "bone_health",
    "return_to_training",
    "maintenance",
)

MAX_STRENGTH_GOALS = 3


def check_strength_goals(goals: list[str]) -> list[str]:
    cleaned: list[str] = []
    for goal in goals:
        if goal not in STRENGTH_GOALS:
            raise ValueError(f"Unknown strength goal {goal!r}")
        if goal not in cleaned:
            cleaned.append(goal)
    if len(cleaned) > MAX_STRENGTH_GOALS:
        raise ValueError(f"At most {MAX_STRENGTH_GOALS} strength goals")
    return cleaned
