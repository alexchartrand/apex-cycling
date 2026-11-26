"""Gym loads: sets/reps/load on strength steps, their estimate, cues and
.fit steps, athletes' 1RMs, plans' strength goals, and what the AI coach's
prompt and tools make of them."""

import io
import json
from datetime import date, datetime, timezone

import fitdecode
import pytest
from pydantic import TypeAdapter, ValidationError

from app.coach_ai import context, prompts
from app.ingestion.intervals.workout_text import step_line
from app.training_plans.schemas import TrainingPlanWrite
from app.workouts.cues import step_cue
from app.workouts.export import ExportContext, ExportFormat, export_workout
from app.workouts.lifts import estimated_one_rm
from app.workouts.schemas import WorkoutItem, WorkoutStep, WorkoutWrite
from app.workouts.structure import estimate, infer_sport

_ITEMS = TypeAdapter(list[WorkoutItem])

SQUAT = {
    "lift": "back_squat",
    "sets": 4,
    "reps": 5,
    "load": {"unit": "one_rm_pct", "low": 80},
    "rest_s": 180,
    "tempo": "explosive up",
}
GYM = [
    {"kind": "warmup", "label": "Mobility", "duration_s": 600},
    SQUAT,
    {"label": "Split squat", "sets": 3, "reps": 8, "per_side": True, "load": {"unit": "rir", "low": 2}, "rest_s": 90},
    {"label": "Nordic curl", "sets": 3, "reps": 5},
]


@pytest.fixture(autouse=True)
def _no_presets(monkeypatch):
    monkeypatch.setattr("app.workouts.service.presets", lambda: {})


def test_gym_steps_take_sets_reps_and_loads_only_in_a_gym_workout():
    assert WorkoutWrite(name="Gym A", sport="strength", steps=GYM).sport == "strength"
    with pytest.raises(ValidationError, match="gym workout"):
        WorkoutWrite(name="Ride", sport="cycling", steps=[SQUAT])
    with pytest.raises(ValidationError, match="names its lift"):
        WorkoutStep.model_validate({"sets": 3, "reps": 5, "load": {"unit": "one_rm_pct", "low": 80}})
    with pytest.raises(ValidationError, match="number of reps"):
        WorkoutStep.model_validate({"label": "Squat", "sets": 3, "load": {"unit": "rir", "low": 2}})
    with pytest.raises(ValidationError, match="Unknown lift"):
        WorkoutStep.model_validate({"lift": "curl", "sets": 3, "reps": 5})
    with pytest.raises(ValidationError, match="20-110"):
        WorkoutStep.model_validate({"lift": "deadlift", "reps": 5, "load": {"unit": "one_rm_pct", "low": 150}})
    with pytest.raises(ValidationError, match="0-5"):
        WorkoutStep.model_validate({"reps": 5, "load": {"unit": "rir", "low": 8}})
    assert infer_sport(_ITEMS.validate_python([SQUAT])) == "strength"


def test_a_gym_estimate_times_the_sets_and_rates_them_by_load():
    est = estimate(_ITEMS.validate_python(GYM), sport="strength")
    squat_s = 4 * 5 * 4 + 3 * 180
    split_s = 3 * 16 * 4 + 2 * 90
    nordic_s = 3 * 5 * 4
    assert est.duration_s == 600 + squat_s + split_s + nordic_s
    # The warm-up and the bodyweight Nordic curls carry no load: unrated.
    assert est.unrated_s == 600 + nordic_s
    squat, split = est.segments[1], est.segments[2]
    assert squat.intensity == pytest.approx(0.55 + 0.25 * 30 / 45, abs=1e-3)
    assert split.intensity == pytest.approx(0.72)
    assert est.tss is not None and est.tss > 0


def test_epley_estimates_a_one_rep_max_from_a_set():
    assert estimated_one_rm(100, 5) == pytest.approx(116.667, abs=1e-3)
    assert estimated_one_rm(100, 3, rir=2) == estimated_one_rm(100, 5)
    assert estimated_one_rm(140, 1) == 140
    with pytest.raises(ValueError):
        estimated_one_rm(60, 12)


def test_the_cue_spells_out_sets_reps_load_rest_and_tempo():
    squat = WorkoutStep.model_validate(SQUAT)
    assert step_cue(squat, "en") == "Back squat – 4×5 @ 80 % 1RM – rest 3:00 – explosive up"
    assert step_cue(squat, "en", {"back_squat": 126}) == "Back squat – 4×5 @ 80 % 1RM (≈ 100 kg) – rest 3:00 – explosive up"
    split = WorkoutStep.model_validate(GYM[2])
    assert step_cue(split, "fr") == "Split squat – 3×8 de chaque côté @ 2 RIR – repos 1:30"
    kg = WorkoutStep.model_validate({"label": "Hip thrust", "sets": 3, "reps": 6, "load": {"unit": "kg", "low": 102.5}})
    assert step_cue(kg, "fr") == "Hip thrust – 3×6 @ 102,5 kg"
    # Intervals.icu gets the exercise's time.
    assert " 10m20s " in step_line(squat, "en")


def _fit_steps(context_: ExportContext) -> list[dict]:
    content = export_workout(
        ExportFormat.FIT,
        name="Gym A",
        description=None,
        tags=[],
        items=_ITEMS.validate_python(GYM),
        context=context_,
        created=datetime(2026, 6, 1, tzinfo=timezone.utc),
    ).content
    with fitdecode.FitReader(io.BytesIO(content), check_crc=fitdecode.CrcCheck.RAISE) as reader:
        return [
            {x.name: x.value for x in f.fields}
            for f in reader
            if isinstance(f, fitdecode.FitDataMessage) and f.name == "workout_step"
        ]


def test_a_gym_exercise_downloads_as_reps_steps_with_their_weight_and_rests():
    steps = _fit_steps(ExportContext(locale="en", sport="strength", one_rm_kg={"back_squat": 125}))
    squat, rest, repeat = steps[1], steps[2], steps[3]
    assert squat["wkt_step_name"] == "Back squat"
    assert squat["duration_type"] == "reps" and squat["duration_reps"] == 5
    assert squat["exercise_weight"] == pytest.approx(100.0)
    assert rest["intensity"] == "rest" and rest["duration_time"] == pytest.approx(180)
    assert repeat["duration_type"] == "repeat_until_steps_cmplt" and repeat["repeat_steps"] == 4
    split = steps[4]
    assert split["duration_reps"] == 16 and "exercise_weight" not in {k for k, v in split.items() if v is not None}
    # Without the 1RM the weight is left to the athlete (the cue keeps the %).
    unknown = _fit_steps(ExportContext(locale="en", sport="strength"))[1]
    assert unknown.get("exercise_weight") is None


PLANK = {"label": "Plank", "sets": 3, "hold_s": 30, "rest_s": 45}
SIDE_PLANK = {"label": "Side plank", "sets": 2, "hold_s": 90, "per_side": True}


def test_a_hold_is_sets_of_seconds_instead_of_reps():
    assert WorkoutWrite(name="Core", sport="strength", steps=[PLANK]).sport == "strength"
    with pytest.raises(ValidationError, match="gym workout"):
        WorkoutWrite(name="Ride", sport="cycling", steps=[PLANK])
    for extra in ({"reps": 10}, {"duration_s": 60}):
        with pytest.raises(ValidationError, match="held set"):
            WorkoutStep.model_validate(PLANK | extra)
    with pytest.raises(ValidationError, match="number of reps"):
        WorkoutStep.model_validate(PLANK | {"load": {"unit": "rir", "low": 2}})
    items = _ITEMS.validate_python([PLANK, SIDE_PLANK])
    assert infer_sport(items) == "strength"
    est = estimate(items, sport="strength")
    assert est.duration_s == (3 * 30 + 2 * 45) + 2 * 180
    plank, side = (WorkoutStep.model_validate(s) for s in (PLANK, SIDE_PLANK))
    assert step_cue(plank, "en") == "Plank – 3×30 s – rest 0:45"
    assert step_cue(side, "fr") == "Side plank – 2×1:30 de chaque côté"
    assert " 3m " in step_line(plank, "en")
    content = export_workout(
        ExportFormat.FIT,
        name="Core",
        description=None,
        tags=[],
        items=items,
        context=ExportContext(locale="en", sport="strength"),
        created=datetime(2026, 6, 1, tzinfo=timezone.utc),
    ).content
    with fitdecode.FitReader(io.BytesIO(content), check_crc=fitdecode.CrcCheck.RAISE) as reader:
        steps = [
            {x.name: x.value for x in f.fields}
            for f in reader
            if isinstance(f, fitdecode.FitDataMessage) and f.name == "workout_step"
        ]
    hold, rest, repeat, side_hold, side_repeat = steps
    assert hold["duration_type"] == "time" and hold["duration_time"] == pytest.approx(30)
    assert rest["intensity"] == "rest" and rest["duration_time"] == pytest.approx(45)
    assert repeat["repeat_steps"] == 3
    assert side_hold["duration_time"] == pytest.approx(180) and side_repeat["repeat_steps"] == 2


def test_the_prompt_writes_holds_with_hold_s():
    assert '"hold_s"' in prompts.STEP_FORMAT


def test_training_plans_carry_known_strength_goals_by_priority():
    plan = TrainingPlanWrite(
        name="Hiver",
        sport="track_cycling",
        start_date=date(2026, 12, 1),
        end_date=date(2027, 3, 1),
        strength_goals=["peak_power", "injury_prevention", "peak_power"],
    )
    assert plan.strength_goals == ["peak_power", "injury_prevention"]
    with pytest.raises(ValidationError, match="Unknown strength goal"):
        TrainingPlanWrite(name="x", sport="running", start_date=date(2026, 12, 1), end_date=date(2027, 1, 1), strength_goals=["abs"])


async def _signup(client, email="lifter@example.com") -> str:
    resp = await client.post(
        "/auth/signup", json={"email": email, "password": "Correcthorse123!", "display_name": "Lifter"}
    )
    assert resp.status_code == 201
    return (await client.get("/athletes/me")).json()["id"]


async def test_an_athlete_records_one_rep_maxes_and_sets(client, db_session):
    athlete_id = await _signup(client)
    url = f"/athletes/{athlete_id}/lifts"
    tested = await client.post(url, json={"lift_key": "deadlift", "effective_date": "2026-10-01", "one_rm_kg": 160})
    assert tested.status_code == 201 and tested.json()["source"] == "tested"
    logged = await client.post(
        url, json={"lift_key": "back_squat", "effective_date": "2026-10-02", "set_kg": 100, "set_reps": 3, "set_rir": 2}
    )
    assert logged.json()["source"] == "estimated" and logged.json()["one_rm_kg"] == pytest.approx(116.7)
    # Logging the same lift the same day replaces that day's entry.
    again = await client.post(url, json={"lift_key": "back_squat", "effective_date": "2026-10-02", "one_rm_kg": 120})
    assert again.json()["id"] == logged.json()["id"] and again.json()["source"] == "tested"
    assert (await client.post(url, json={"lift_key": "back_squat", "effective_date": "2026-10-02"})).status_code == 422
    assert (await client.post(url, json={"lift_key": "curl", "effective_date": "2026-10-02", "one_rm_kg": 40})).status_code == 422
    rows = (await client.get(url)).json()
    assert [(r["lift_key"], r["one_rm_kg"]) for r in rows] == [("back_squat", 120), ("deadlift", 160)]
    assert (await client.delete(f"{url}/{rows[0]['id']}")).status_code == 204
    assert len((await client.get(url)).json()) == 1


async def test_someone_else_can_neither_read_nor_write_my_lifts(client, db_session):
    athlete_id = await _signup(client)
    await client.post("/auth/logout")
    await _signup(client, "stranger@example.com")
    url = f"/athletes/{athlete_id}/lifts"
    assert (await client.get(url)).status_code in (403, 404)
    assert (await client.post(url, json={"lift_key": "deadlift", "effective_date": "2026-10-01", "one_rm_kg": 100})).status_code in (403, 404)


def test_the_prompt_writes_workouts_and_includes_only_the_athletes_sports():
    every = prompts.system_prompt("intake", locale="en", brief_json="{}")
    assert "Prefer existing library workouts" not in every
    assert "Write each session's workout yourself" in every
    assert all(marker in every for marker in ("Track cycling (velodrome", "Road and indoor", "Running (runs", "Strength training"))
    assert "NEVER put \"rpe\" on a gym step" in every
    runner = prompts.system_prompt("chat", locale="en", brief_json="{}", sports={"running", "strength"})
    assert "Running (runs" in runner and "Strength training" in runner
    assert "Track cycling (velodrome" not in runner and "Road and indoor" not in runner


def test_prompt_sports_come_from_the_brief():
    assert context.prompt_sports({}) == set(context.PROMPT_SPORTS)
    brief = {
        "athlete": {"sports": ["running"], "lifts": {}},
        "intake": {"gym": True},
        "training_plans": [],
        "recent_training": [{"type": "track"}],
    }
    assert context.prompt_sports(brief) == {"running", "strength", "track_cycling"}
    plans = {"training_plans": [{"sport": "cycling", "strength_goals": ["injury_prevention"]}]}
    assert context.prompt_sports(plans) == {"cycling", "strength"}


async def test_the_ai_saves_the_lifts_the_athlete_tells(client, db_session):
    import uuid

    from app.athletes.models import Athlete
    from app.coach_ai.tools import ToolContext, run_tool

    athlete_id = await _signup(client)
    async with db_session() as session:
        athlete = await session.get(Athlete, uuid.UUID(athlete_id))
        ctx = ToolContext(db=session, athlete=athlete, conversation_id=None, proposal_kind=None, allow_profile=True)
        args = {"fields": {"gym": True, "lifts": [{"lift": "back_squat", "kg": 90, "reps": 5}, {"lift": "deadlift", "one_rm_kg": 140}]}}
        answer = json.loads(await run_tool(ctx, "save_profile", json.dumps(args)))
        assert answer["lifts"]["deadlift"] == {"one_rm_kg": 140, "source": "reported"}
        assert answer["lifts"]["back_squat"]["source"] == "estimated" and "lifts" in answer["saved"]
        bad = json.loads(await run_tool(ctx, "save_profile", json.dumps({"fields": {"lifts": [{"lift": "curl", "one_rm_kg": 40}]}})))
        assert "error" in bad
        await session.commit()
        brief = await context.build_brief(session, athlete, locale="en")
    assert brief["athlete"]["lifts"]["back_squat"]["from_set"] == "90 kg × 5"
    assert context.prompt_sports(brief) >= {"strength"}
