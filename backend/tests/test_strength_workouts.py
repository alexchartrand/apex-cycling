"""Gym workouts: the `strength` workout sport — what its steps may hold, its
estimate, files, Intervals.icu type, the library filter and plan fit."""

import io
import uuid
from datetime import date, datetime, timezone

import fitdecode
import pytest
from pydantic import TypeAdapter, ValidationError

from app.coach_ai.proposals import _sport_conflict
from app.ingestion.intervals.workout_text import event_payload
from app.workouts.export import ExportContext, ExportFormat, NotForSport, export_workout
from app.workouts.schemas import WorkoutItem, WorkoutWrite
from app.workouts.structure import estimate
from tests.test_aero_api import _setup

_ITEMS = TypeAdapter(list[WorkoutItem])

GYM = [
    {"kind": "warmup", "label": "Mobility", "duration_s": 600, "rpe": 3},
    {"label": "Back squat", "notes": "4 × 5 @ 80 % 1RM, 3 min rest", "duration_s": 900, "rpe": 8},
    {"label": "Romanian deadlift", "notes": "3 × 8", "rpe": 7},  # open: lap button
]


@pytest.fixture(autouse=True)
def _no_presets(monkeypatch):
    monkeypatch.setattr("app.workouts.service.presets", lambda: {})


def test_a_gym_workout_is_timed_or_open_steps_with_rpe_or_heart_rate():
    assert WorkoutWrite(name="Gym A", sport="strength", steps=GYM).sport == "strength"
    WorkoutWrite(name="Circuit", sport="strength", steps=[{"duration_s": 600, "heart_rate": {"unit": "lthr_pct", "low": 80}}])
    for step in (
        {"distance_m": 1000},
        {"laps": 4},
        {"event_key": "1km", "start_type": "standing"},
        {"duration_s": 60, "power": {"unit": "ftp_pct", "low": 90}},
        {"duration_s": 60, "cadence": {"low": 90}},
        {"duration_s": 60, "gear": {"chainring_teeth": 50, "cog_teeth": 14}},
    ):
        with pytest.raises(ValidationError, match="gym workout"):
            WorkoutWrite(name="x", sport="strength", steps=[step])
    with pytest.raises(ValidationError, match="pace target"):
        WorkoutWrite(name="x", sport="strength", steps=[{"duration_s": 60, "pace": {"unit": "threshold_pct", "low": 90}}])


def test_a_gym_estimate_is_rated_by_rpe():
    est = estimate(_ITEMS.validate_python(GYM), sport="strength")
    assert est.duration_s == 1500
    assert est.unrated_s == 0 and est.tss is not None and est.tss > 0


def _fit(content: bytes) -> list[tuple[str, dict]]:
    with fitdecode.FitReader(io.BytesIO(content), check_crc=fitdecode.CrcCheck.RAISE) as reader:
        return [(f.name, {x.name: x.value for x in f.fields}) for f in reader if isinstance(f, fitdecode.FitDataMessage)]


def _export(fmt: ExportFormat):
    return export_workout(
        fmt,
        name="Gym A",
        description=None,
        tags=[],
        items=_ITEMS.validate_python(GYM),
        context=ExportContext(locale="en", sport="strength"),
        created=datetime(2026, 6, 1, tzinfo=timezone.utc),
    )


def test_a_gym_workout_downloads_as_a_fit_strength_training_workout_only():
    messages = _fit(_export(ExportFormat.FIT).content)
    (workout,) = [m for name, m in messages if name == "workout"]
    assert workout["sport"] == "training" and workout["sub_sport"] == "strength_training"
    steps = [m for name, m in messages if name == "workout_step"]
    assert [s.get("wkt_step_name") for s in steps] == ["Mobility", "Back squat", "Romanian deadlift"]
    assert steps[-1]["duration_type"] == "open"
    for fmt in (ExportFormat.ZWO, ExportFormat.ERG, ExportFormat.MRC):
        with pytest.raises(NotForSport):
            _export(fmt)


def test_a_gym_plan_goes_to_intervals_as_weight_training():
    payload = event_payload(
        plan_id=uuid.uuid4(),
        title="Gym A",
        planned_date=date(2026, 6, 1),
        description=None,
        items=_ITEMS.validate_python(GYM),
        locale="en",
        sport="strength",
    )
    assert payload["type"] == "WeightTraining"


def test_a_gym_workout_fits_a_plan_of_any_sport():
    class _Resolved:
        name = "Gym A"
        sport = "strength"
        steps = _ITEMS.validate_python(GYM)

    for plan_sport in ("cycling", "track_cycling", "running"):
        assert _sport_conflict(_Resolved, plan_sport) is None


async def test_the_library_filters_gym_workouts(client, db_session):
    await _setup(client, db_session, upload=False)
    for name, sport, steps in (
        ("Gym A", "strength", GYM),
        ("Endurance", "cycling", [{"duration_s": 3600, "power": {"unit": "ftp_pct", "low": 65}}]),
        ("Kilo", "cycling", [{"event_key": "1km", "start_type": "standing"}]),
        ("Easy run", "running", [{"duration_s": 1800, "pace": {"unit": "threshold_pct", "low": 78}}]),
    ):
        created = await client.post("/workouts", json={"name": name, "sport": sport, "steps": steps})
        assert created.status_code == 201, created.text

    async def names(**params):
        return sorted(w["name"] for w in (await client.get("/workouts", params=params)).json())

    assert await names(sport="strength") == ["Gym A"]
    assert await names(sport="cycling", track=False) == ["Endurance"]
    assert await names(sport="cycling", track=True) == ["Kilo"]
    assert await names(sport="running") == ["Easy run"]

    gym = next(w for w in (await client.get("/workouts")).json() if w["name"] == "Gym A")
    assert (await client.get(f"/workouts/{gym['id']}/export/zwo")).status_code == 422
    assert (await client.get(f"/workouts/{gym['id']}/export/fit")).status_code == 200
    # The steps of a gym workout can't become a ride's.
    changed = await client.patch(f"/workouts/{gym['id']}", json={"steps": [{"distance_m": 1000}]})
    assert changed.status_code == 422
