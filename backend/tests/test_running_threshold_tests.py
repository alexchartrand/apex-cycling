"""Planned threshold-pace tests: a done running plan whose workout marks a
`run_*` test step, linked to a run, suggests the threshold pace."""

from datetime import datetime, timedelta, timezone

import pytest

from app.analysis import running
from tests.fit_builder import build_fit
from tests.test_activity_metrics import _post_upload, _rider, uploads_dir  # noqa: F401

THIRTY_MIN_TEST = [
    {"kind": "warmup", "duration_s": 900, "pace": {"unit": "threshold_pct", "low": 75}},
    {"duration_s": 1800, "label": "Time trial", "test": "run_30min"},
]
THREE_K_TEST = [
    {"kind": "warmup", "duration_s": 600, "pace": {"unit": "threshold_pct", "low": 75}},
    {"distance_m": 3000, "label": "3 km time trial", "test": "run_3k"},
]


def _run(start: datetime, *pieces: tuple[int, float] | tuple[int, float, int]) -> bytes:
    """Back-to-back (seconds, m/s[, bpm]) pieces on the flat."""
    records, t, distance = [], 0, 0.0
    for seconds, speed, *bpm in pieces:
        for _ in range(seconds):
            records.append({"t": t, "speed": speed, "distance": distance, "altitude": 100.0, "heart_rate": bpm[0] if bpm else 165})
            t += 1
            distance += speed
    return build_fit(start, records, sport=1)


async def _done_test(client, athlete_id: str, day: datetime, workout: list, run_id: str) -> str:
    url = f"/athletes/{athlete_id}/planned-sessions"
    plan = await client.post(
        url,
        json={"planned_date": day.date().isoformat(), "title": "Test", "targets": [], "sport": "running", "workout": workout},
    )
    assert plan.status_code == 201, plan.text
    linked = await client.put(f"{url}/{plan.json()['id']}/activity", json={"activity_id": run_id})
    assert linked.status_code == 200, linked.text
    return plan.json()["id"]


# --- pure ------------------------------------------------------------------------


def test_a_test_run_gives_the_threshold_of_its_protocol():
    thirty = running.threshold_from_test("run_30min", efforts={}, best_window_mps=4.0)
    assert (thirty.basis, thirty.speed_mps, thirty.source_time_s) == ("test_30min", 4.0, 1200)

    five = running.threshold_from_test("run_5k", efforts={"5k": 1200.0}, best_window_mps=None)
    assert five.basis == "test_5k" and five.source_distance_key == "5k"
    assert five.speed_mps == pytest.approx(running.riegel_distance(5000, 1200, 3600) / 3600)
    assert five.speed_mps < 5000 / 1200  # an hour is slower than a 5 km

    assert running.threshold_from_test("run_30min", efforts={}, best_window_mps=None) is None
    assert running.threshold_from_test("run_3k", efforts={"5k": 1200.0}, best_window_mps=None) is None
    assert running.threshold_from_test("20min", efforts={"5k": 1200.0}, best_window_mps=4.0) is None


def test_the_best_window_cannot_straddle_a_pause():
    time_s = [float(t) for t in range(600)] + [float(t) for t in range(700, 1300)]
    window = running.best_test_window(time_s, [4.0] * 1200, window_s=1000)
    assert window.speed_mps == pytest.approx(4.0 * 900 / 1000, rel=0.01)  # 100 s of the pause
    assert running.best_test_window(time_s[:600], [4.0] * 600) is None


def test_the_best_window_heart_rate_is_over_the_same_seconds():
    time_s = [float(t) for t in range(1800)]
    speed = [3.0] * 600 + [4.0] * 1200
    heart_rate = [140.0] * 600 + [None] * 100 + [170.0] * 1100  # a dropout is left out
    window = running.best_test_window(time_s, speed, heart_rate)
    assert window.speed_mps == pytest.approx(4.0) and window.avg_heart_rate == pytest.approx(170.0)
    assert running.best_test_window(time_s, speed, [None] * 1300 + [170.0] * 500).avg_heart_rate is None


# --- through the running profile ---------------------------------------------------------


async def test_a_done_30_minute_test_suggests_the_threshold_pace(client):
    athlete_id = await _rider(client)
    day = datetime.now(timezone.utc).replace(microsecond=0) - timedelta(days=5)
    # 10 easy minutes then 20 at 4 m/s (4:10/km): the test reads the 20 minutes.
    (result,) = await _post_upload(client, athlete_id, _run(day, (600, 3.0, 140), (1200, 4.0, 172)))
    run_id = result["activity"]["id"]
    url = f"/athletes/{athlete_id}/running-profile"
    before = (await client.get(url)).json()
    assert before["threshold_pace_suggestion"]["basis"] == "critical_speed"
    assert before["threshold_pace_suggestion"]["source_plan_id"] is None
    assert before["lthr_suggestion"] is None  # only a test says what the LTHR is

    plan_id = await _done_test(client, athlete_id, day, THIRTY_MIN_TEST, run_id)
    suggestion = (await client.get(url)).json()["threshold_pace_suggestion"]
    assert suggestion["basis"] == "test_30min"
    assert suggestion["threshold_pace_s_per_km"] == pytest.approx(250, abs=0.5)
    assert suggestion["source_plan_id"] == plan_id and suggestion["source_activity_id"] == run_id
    assert suggestion["source_date"] == day.date().isoformat()
    assert suggestion["source_time_s"] == 1200 and suggestion["source_distance_key"] is None
    lthr = (await client.get(url)).json()["lthr_suggestion"]
    assert lthr == {"lthr": 172, "source_plan_id": plan_id, "source_activity_id": run_id, "source_date": day.date().isoformat()}

    # Recording them makes the suggestions go away (171 is within 2 % of 172).
    metrics = {"effective_date": "2026-01-01", "threshold_pace_s_per_km": 250, "lthr": 171}
    await client.post(f"/athletes/{athlete_id}/metrics", json=metrics)
    profile = (await client.get(url)).json()
    assert profile["threshold_pace_suggestion"] is None and profile["lthr_suggestion"] is None
    assert profile["lthr_current"] == 171


async def test_a_done_3k_test_suggests_its_one_hour_pace(client):
    athlete_id = await _rider(client)
    day = datetime.now(timezone.utc).replace(microsecond=0) - timedelta(days=3)
    (result,) = await _post_upload(client, athlete_id, _run(day, (600, 3.0), (600, 5.0)))
    await _done_test(client, athlete_id, day, THREE_K_TEST, result["activity"]["id"])

    suggestion = (await client.get(f"/athletes/{athlete_id}/running-profile")).json()["threshold_pace_suggestion"]
    assert suggestion["basis"] == "test_3k" and suggestion["source_distance_key"] == "3k"
    assert suggestion["source_pace_s_per_km"] == pytest.approx(200, abs=0.5)
    expected = running.riegel_distance(3000, suggestion["source_time_s"], 3600) / 3600
    assert suggestion["threshold_pace_s_per_km"] == pytest.approx(1000 / expected, rel=1e-6)
    profile = (await client.get(f"/athletes/{athlete_id}/running-profile")).json()
    assert profile["lthr_suggestion"] is None  # a distance test says nothing of the LTHR


async def test_a_test_linked_to_a_ride_or_not_done_is_ignored(client):
    athlete_id = await _rider(client)
    day = datetime.now(timezone.utc).replace(microsecond=0) - timedelta(days=3)
    ride = [{"t": t, "speed": 10.0, "distance": 10.0 * t} for t in range(1800)]
    (result,) = await _post_upload(client, athlete_id, build_fit(day, ride))
    await _done_test(client, athlete_id, day, THIRTY_MIN_TEST, result["activity"]["id"])
    assert (await client.get(f"/athletes/{athlete_id}/running-profile")).json()["threshold_pace_suggestion"] is None


async def test_a_threshold_test_is_for_a_run(client):
    athlete_id = await _rider(client)
    url = f"/athletes/{athlete_id}/planned-sessions"
    ride = {"planned_date": "2026-12-01", "title": "Ride", "targets": [], "sport": "cycling",
            "workout": [{"duration_s": 1800, "rpe": 9, "test": "run_30min"}]}  # fmt: skip
    assert (await client.post(url, json=ride)).status_code == 422
    run = {"planned_date": "2026-12-01", "title": "Run", "targets": [], "sport": "running", "workout": THIRTY_MIN_TEST}
    assert (await client.post(url, json=run)).status_code == 201
