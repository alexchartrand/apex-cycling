"""Running workouts: sport rules, pace and heart-rate targets, estimates,
exports (.fit sport 1 with speed targets, no trainer files), the
Intervals.icu text and pace steps scored against a run."""

import io
import uuid
from datetime import date, datetime, timezone

import fitdecode
import pytest
from pydantic import TypeAdapter, ValidationError

from app.athletes.models import AthleteMetric
from app.core.config import get_settings
from app.ingestion.intervals.workout_text import event_payload, step_line
from app.planning.power_matching import StepStatus, score_steps
from app.workouts.export import ExportContext, ExportFormat, NeedsThresholdPace, NotForSport, export_workout
from app.workouts.schemas import WorkoutItem, WorkoutStep, WorkoutWrite
from app.workouts.structure import Thresholds, estimate, estimate_with, expand, infer_sport
from tests.fit_builder import build_fit
from tests.test_account import _signup
from tests.test_activity_fusion import _upload
from tests.test_planning import _plan

_ITEMS = TypeAdapter(list[WorkoutItem])
CREATED = datetime(2026, 6, 1, tzinfo=timezone.utc)

CRUISE = [
    {"kind": "warmup", "duration_s": 600, "pace": {"unit": "threshold_pct", "low": 70, "high": 78}},
    {
        "type": "repeat",
        "count": 3,
        "steps": [
            {"label": "1 km", "distance_m": 1000, "pace": {"unit": "threshold_pct", "low": 100}},
            {"kind": "recovery", "duration_s": 90, "pace": {"unit": "s_per_km", "low": 360, "high": 400}},
        ],
    },
    {"kind": "cooldown", "duration_s": 300, "heart_rate": {"unit": "lthr_pct", "low": 70, "high": 80}},
]


@pytest.fixture(autouse=True)
def uploads_dir(tmp_path, monkeypatch):
    monkeypatch.setattr(get_settings(), "uploads_dir", str(tmp_path))


def _items(steps=CRUISE):
    return _ITEMS.validate_python(steps)


# --- schema ------------------------------------------------------------------------


def test_a_run_has_no_track_steps_and_a_ride_no_pace():
    with pytest.raises(ValidationError, match="no laps"):
        WorkoutWrite(name="x", sport="running", steps=[{"laps": 4}])
    with pytest.raises(ValidationError, match="cadence"):
        WorkoutWrite(name="x", sport="running", steps=[{"duration_s": 60, "cadence": {"low": 170}}])
    with pytest.raises(ValidationError, match="pace target"):
        WorkoutWrite(name="x", steps=[{"duration_s": 60, "pace": {"unit": "threshold_pct", "low": 90}}])
    with pytest.raises(ValidationError, match="2:00–15:00"):
        WorkoutStep.model_validate({"pace": {"unit": "s_per_km", "low": 60}})
    assert WorkoutWrite(name="x", sport="running", steps=CRUISE).sport == "running"


def test_pace_targets_as_speeds():
    pace = WorkoutStep.model_validate({"pace": {"unit": "s_per_km", "low": 270, "high": 280}}).pace
    assert pace.speeds_mps(None) == pytest.approx((1000 / 280, 1000 / 270))
    assert pace.speed_fractions(280) == pytest.approx((1.0, 280 / 270))
    pct = WorkoutStep.model_validate({"pace": {"unit": "threshold_pct", "low": 90, "high": 95}}).pace
    assert pct.speeds_mps(250) == pytest.approx((0.9 * 4, 0.95 * 4))
    assert pct.speeds_mps(None) is None


# --- estimate ----------------------------------------------------------------------


def test_a_run_estimate_uses_its_paces_and_threshold():
    est = estimate(_items(), sport="running", threshold_pace_s_per_km=250)
    one_km = [s for s in est.segments if s.label == "1 km"]
    assert one_km[0].duration_s == pytest.approx(250)  # 1 km at threshold
    assert one_km[0].intensity == pytest.approx(1.0) and one_km[0].pace_low == pytest.approx(1.0)
    # warm-up 600 + 3 × (250 + 90) + cool-down 300
    assert est.duration_s == pytest.approx(600 + 3 * 340 + 300)
    assert est.unrated_s == 0
    rtss = 600 / 3600 * 0.74**2 * 100 + 3 * (250 / 3600 * 100 + 90 / 3600 * (250 / 380) ** 2 * 100) + 300 / 3600 * 0.75**2 * 100
    assert est.tss == pytest.approx(round(rtss, 1), abs=0.1)

    # Without a threshold: 5:00/km, and the s/km targets still say how long.
    est = estimate(_items(), sport="running")
    assert [s for s in est.segments if s.label == "1 km"][0].duration_s == pytest.approx(300)


def test_estimate_with_thresholds_and_sport_inference():
    items = _items()
    assert infer_sport(items) == "running"
    assert infer_sport(_items([{"duration_s": 60, "rpe": 4}])) == "cycling"
    a = estimate_with(items, "running", Thresholds(threshold_pace_s_per_km=250, lthr=170))
    assert a.duration_s == estimate(items, sport="running", threshold_pace_s_per_km=250).duration_s


# --- exports -----------------------------------------------------------------------


def _fit(content: bytes) -> list[tuple[str, dict]]:
    with fitdecode.FitReader(io.BytesIO(content), check_crc=fitdecode.CrcCheck.RAISE) as reader:
        return [(f.name, {x.name: x.value for x in f.fields}) for f in reader if isinstance(f, fitdecode.FitDataMessage)]


def _export(fmt: ExportFormat, **context):
    return export_workout(
        fmt,
        name="Cruise",
        description=None,
        tags=[],
        items=_items(),
        context=ExportContext(locale="en", sport="running", **context),
        created=CREATED,
    )


def test_a_run_downloads_as_a_fit_running_workout_with_speed_targets():
    messages = _fit(_export(ExportFormat.FIT, threshold_pace_s_per_km=250, lthr=170).content)
    (workout,) = [m for name, m in messages if name == "workout"]
    assert workout["sport"] == "running"
    steps = [m for name, m in messages if name == "workout_step"]
    km = next(s for s in steps if s.get("wkt_step_name") == "1 km")
    assert km["duration_type"] == "distance" and km["target_type"] == "speed"
    # 4 m/s ± 5 % in mm/s, fitdecode scales them to m/s.
    assert km["custom_target_speed_low"] == pytest.approx(3.8, abs=0.01)
    assert km["custom_target_speed_high"] == pytest.approx(4.2, abs=0.01)
    cooldown = steps[-1]
    assert cooldown["target_type"] == "heart_rate"
    assert cooldown["custom_target_heart_rate_low"] == round(0.7 * 170) + 100


def test_a_run_without_a_threshold_or_as_a_trainer_file_is_refused():
    with pytest.raises(NeedsThresholdPace):
        _export(ExportFormat.FIT)
    for fmt in (ExportFormat.ZWO, ExportFormat.ERG, ExportFormat.MRC):
        with pytest.raises(NotForSport):
            _export(fmt, threshold_pace_s_per_km=250)


def test_intervals_text_for_a_run():
    km = WorkoutStep.model_validate({"label": "Rep", "distance_m": 1000, "pace": {"unit": "threshold_pct", "low": 98, "high": 102}})
    assert step_line(km) == "- Rep 1km 98-102% Pace intensity=interval"
    easy = WorkoutStep.model_validate({"duration_s": 600, "pace": {"unit": "s_per_km", "low": 330, "high": 345}, "heart_rate": {"unit": "lthr_pct", "low": 75}})
    assert step_line(easy) == "- 10m 5:30-5:45/km Pace 75% LTHR intensity=interval"
    bpm = WorkoutStep.model_validate({"duration_s": 600, "heart_rate": {"unit": "bpm", "low": 140, "high": 150}})
    assert step_line(bpm) == "- 140–150 bpm 10m intensity=interval"
    payload = event_payload(
        plan_id=uuid.uuid4(), title="Run", planned_date=date(2026, 6, 1), description=None, items=_items(), locale="en", sport="running"
    )
    assert payload["type"] == "Run"


# --- planned vs run -------------------------------------------------------------------------


def _run_trace() -> tuple[list[float], list[float]]:
    """Jogging 60 s, warm-up 600 s at 3 m/s, 3 × (1 km at 4.1 m/s, 90 s at 2.7 m/s), cool-down."""
    speed: list[float] = [2.0] * 60 + [3.0] * 600
    for rep in range(3):
        rep_speed = 4.1 if rep < 2 else 3.6  # the last one fades
        speed += [rep_speed] * round(1000 / rep_speed) + [2.7] * 90
    speed += [2.6] * 300
    distance, total = [], 0.0
    for v in speed:
        distance.append(total)
        total += v
    return speed, distance


def test_pace_steps_are_placed_on_the_speed_and_scored():
    steps = list(expand(_items()))
    speed, distance = _run_trace()
    outcomes = score_steps(
        steps, None, None, distance, ftp_w=None, track_length_m=250, speed=speed, heart_rate=None,
        sport="running", threshold_pace_s_per_km=250,
    )  # fmt: skip
    by_index = {o.step_index: o for o in outcomes}
    assert by_index[0].start_s == 60  # found after the jog
    assert [by_index[i].pace_status for i in (1, 3, 5)] == [StepStatus.HIT, StepStatus.HIT, StepStatus.UNDER]
    assert by_index[1].end_s - by_index[1].start_s == pytest.approx(1000 / 4.1, abs=1)  # the distance, not the pace
    assert by_index[2].pace_status is StepStatus.HIT  # 2.7 m/s inside 6:00–6:40/km
    assert by_index[7].hr_status is StepStatus.UNMEASURED  # no heart rate recorded, no LTHR


# --- through the API -----------------------------------------------------------------------


async def test_a_running_plan_from_a_preset_scores_against_the_run(client, db_session):
    await _signup(client, "runner@example.com")
    athlete_id = (await client.get("/athletes/me")).json()["id"]
    async with db_session() as session:
        session.add(AthleteMetric(athlete_id=uuid.UUID(athlete_id), effective_date=date(2026, 1, 1), threshold_pace_s_per_km=250))
        await session.commit()

    library = (await client.get("/workouts", params={"sport": "running"})).json()
    assert library and all(w["sport"] == "running" for w in library)
    assert all(w["sport"] == "cycling" for w in (await client.get("/workouts", params={"sport": "cycling"})).json())
    created = await client.post("/workouts", json={"name": "Cruise", "sport": "running", "steps": CRUISE})
    assert created.status_code == 201, created.text
    workout = created.json()
    assert workout["sport"] == "running"
    bad = await client.patch(f"/workouts/{workout['id']}", json={"sport": "cycling"})
    assert bad.status_code == 422  # its pace targets don't fit a ride
    assert (await client.get(f"/workouts/{workout['id']}/export/zwo")).status_code == 422
    assert (await client.get(f"/workouts/{workout['id']}/export/fit")).status_code == 200

    url = f"/athletes/{athlete_id}/planned-sessions"
    plan = (
        await client.post(url, json=_plan(targets=[], workout=CRUISE, source_workout_id=workout["id"], planned_date="2026-06-20"))
    ).json()
    assert plan["sport"] == "running"
    assert plan["workout_estimate"]["duration_s"] == pytest.approx(600 + 3 * 340 + 300)

    speed, distance = _run_trace()
    run = build_fit(
        datetime(2026, 6, 20, 9, 0, tzinfo=timezone.utc),
        [{"t": t, "speed": v, "distance": d} for t, (v, d) in enumerate(zip(speed, distance))],
        sport=1,
    )
    activity = await _upload(client, athlete_id, run)
    assert (await client.put(f"{url}/{plan['id']}/activity", json={"activity_id": activity["id"]})).status_code == 200
    body = (await client.get(f"{url}/{plan['id']}/comparison")).json()
    assert body["pace_measured"] == 7 and body["pace_hits"] == 6
    rep = body["steps"][1]
    assert rep["pace_low_mps"] == pytest.approx(4.0) and rep["avg_speed_mps"] == pytest.approx(4.1, abs=0.01)
