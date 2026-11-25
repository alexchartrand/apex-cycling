"""Running goals (run_<distance>, no start type) and the AI coach for runners:
running rules in the prompt, running numbers in the brief, sport checks on
proposals, running races becoming running goals."""

import json
import uuid
from datetime import date, datetime, timedelta, timezone

import pytest

from app.athletes.models import AthleteMetric
from app.coach_ai import prompts
from tests.fit_builder import build_fit
from tests.test_activity_metrics import _post_upload, uploads_dir  # noqa: F401
from tests.test_ai_coach import _next, _ready, call, llm, mistral_on, say  # noqa: F401


def _run(start: datetime, seconds: int, speed: float) -> bytes:
    return build_fit(start, [{"t": t, "speed": speed, "distance": speed * t, "heart_rate": 160} for t in range(seconds)], sport=1)


async def _runner(client, db_session) -> str:
    athlete_id = await _ready(client, db_session)
    async with db_session() as session:
        session.add(AthleteMetric(athlete_id=uuid.UUID(athlete_id), effective_date=date(2025, 12, 1), threshold_pace_s_per_km=255))
        await session.commit()
    await client.patch(f"/athletes/{athlete_id}", json={"sports": ["running"]})
    return athlete_id


def _goal(**over) -> dict:
    return {"event_key": "run_10k", "target_time_ms": 40 * 60_000, "target_date": (date.today() + timedelta(days=90)).isoformat(), **over}


async def test_a_running_goal_has_no_start_and_is_measured_on_runs(client, db_session):
    athlete_id = await _runner(client, db_session)
    url = f"/athletes/{athlete_id}/goals"
    assert (await client.post(url, json=_goal(start_type="standing"))).status_code == 422
    assert (await client.post(url, json=_goal(event_key="run_ultra"))).status_code == 422
    assert (await client.post(url, json={**_goal(), "event_key": "1km"})).status_code == 422  # a track event needs its start

    now = datetime.now(timezone.utc).replace(microsecond=0)
    await _post_upload(client, athlete_id, _run(now - timedelta(days=10), 2600, 4.0))  # 10 km in 41:40
    created = await client.post(url, json=_goal())
    assert created.status_code == 201, created.text
    goal = created.json()
    assert (goal["sport"], goal["start_type"], goal["baseline_ms"]) == ("running", None, 2_500_000)
    assert goal["best"]["time_ms"] == 2_500_000 and goal["gap_ms"] == 100_000 and not goal["achieved"]
    assert goal["run_prediction"]["source_distance_key"] == "10k" and goal["prediction"] is None
    assert goal["prediction_problem"] is None

    await _post_upload(client, athlete_id, _run(now - timedelta(days=2), 2600, 4.2))
    (goal,) = (await client.get(url)).json()
    assert goal["achieved"] and goal["progress"] == 1.0

    marathon = (await client.post(url, json=_goal(event_key="run_marathon", target_time_ms=3 * 3600_000))).json()
    assert marathon["best"] is None and marathon["run_prediction"]["source_distance_key"] == "10k"  # the longest run there is


async def test_the_coach_dashboard_follows_running_goals(client, db_session):
    athlete_id = await _runner(client, db_session)
    await _post_upload(client, athlete_id, _run(datetime.now(timezone.utc) - timedelta(days=3), 1300, 4.0))
    await client.post(f"/athletes/{athlete_id}/goals", json=_goal(event_key="run_5k", target_time_ms=20 * 60_000))
    from app.athletes.dashboard import _goal_progress

    async with db_session() as session:
        progress = await _goal_progress(session, [uuid.UUID(athlete_id)], date.today())
    goal = progress[uuid.UUID(athlete_id)]
    assert goal.start_type is None and goal.best_ms == 1_250_000


def test_running_rules_only_for_runners():
    assert "Running (runs" not in prompts.system_prompt("chat", locale="en", brief_json="{}", sports={"cycling"})
    assert "Running (runs" in prompts.system_prompt("chat", locale="en", brief_json="{}", sports={"running"})


async def test_a_runner_gets_running_rules_and_numbers_and_running_races_become_goals(client, db_session, mistral_on, llm):  # noqa: F811
    athlete_id = await _runner(client, db_session)
    await _post_upload(client, athlete_id, _run(datetime.now(timezone.utc) - timedelta(days=4), 2600, 4.0))
    base = f"/athletes/{athlete_id}/ai-coach"
    tuesday = _next(2)
    race_day = _next(7, after_days=70)
    run_workout = {
        "name": "Seuil",
        "steps": [
            {"kind": "warmup", "duration_s": 900, "pace": {"unit": "threshold_pct", "low": 70, "high": 78}},
            {"type": "repeat", "count": 5, "steps": [
                {"distance_m": 1000, "pace": {"unit": "threshold_pct", "low": 100}},
                {"kind": "recovery", "duration_s": 60, "rpe": 2},
            ]},
        ],
    }  # fmt: skip
    ride = {"name": "Vélo", "steps": [{"duration_s": 3600, "power": {"unit": "ftp_pct", "low": 70}}]}
    plan = {"name": "10 km", "sport": "running", "goal_text": "10 km sous 40 min"}
    race = {"name": "10 km de la ville", "date": race_day.isoformat(), "priority": "A", "event_key": "run_10k", "target_time_ms": 2_400_000}
    outline = [
        {"week_start": (tuesday - timedelta(days=1) + timedelta(weeks=w)).isoformat(), "focus": "Build"}
        for w in range(1, (race_day - tuesday).days // 7 + 1)
    ]

    llm.script = [say("Bonjour !")]
    conversation_id = (await client.post(f"{base}/conversations", json={"kind": "intake"})).json()["conversation_id"]
    system = llm.calls[0]["messages"][0]["content"]
    assert "Running (runs" in system
    brief = json.loads(system.split("Athlete brief (JSON, current as of now):\n", 1)[1])
    assert brief["athlete"]["threshold_pace"] == "4:15/km" and brief["athlete"]["sports"] == ["running"]
    assert brief["running"]["best_efforts"]["10k"] == "41:40"
    (run_entry,) = [t for t in brief["recent_training"] if t["type"] == "running"]
    assert run_entry["pace"] == "4:10/km" and "np_w" not in run_entry

    llm.script = [
        call("propose_changes", {"summary": "v1", "goal": "10 km", "plan": plan, "race": race, "outline": outline,
                                 "ops": [{"op": "create", "date": tuesday.isoformat(), "title": "Vélo", "workout": ride}]}),
        call("propose_changes", {"summary": "v2", "goal": "10 km", "plan": plan, "race": race, "outline": outline,
                                 "ops": [{"op": "create", "date": tuesday.isoformat(), "title": "Seuil", "workout": run_workout}]}, "c2"),
        say("Voici le plan."),
    ]  # fmt: skip
    turn = await client.post(f"{base}/conversations/{conversation_id}/messages", json={"content": "Go"})
    assert turn.status_code == 200, turn.text
    first = json.loads(llm.calls[2]["messages"][-1]["content"])
    assert not first["ok"] and "cycling workout" in first["errors"][0]
    proposal = turn.json()["messages"][-1]["proposal"]
    assert (await client.post(f"{base}/proposals/{proposal['id']}/accept")).status_code == 200

    (session,) = (await client.get(f"/athletes/{athlete_id}/planned-sessions")).json()
    assert session["sport"] == "running" and session["workout_estimate"]["duration_s"] == pytest.approx(900 + 5 * (255 + 60))
    (goal,) = (await client.get(f"/athletes/{athlete_id}/goals")).json()
    assert (goal["event_key"], goal["start_type"], goal["sport"]) == ("run_10k", None, "running")
    (training_plan,) = (await client.get(f"/athletes/{athlete_id}/training-plans")).json()
    assert training_plan["sport"] == "running" and training_plan["goal"]["id"] == goal["id"]
