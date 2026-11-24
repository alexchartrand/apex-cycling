"""Running metrics: GAP, best efforts, critical speed, rTSS/hrTSS, zones, and
how they reach activities, the pace curve and the running profile."""

from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import select

from app.activities.models import Activity, ActivityBestEffort
from app.analysis import running
from tests.fit_builder import build_fit
from tests.test_activity_metrics import _coach_of, _post_upload, _rider, uploads_dir  # noqa: F401

START = datetime(2026, 6, 1, 7, 0, tzinfo=timezone.utc)


# --- pure ------------------------------------------------------------------------


def test_gap_is_the_speed_on_the_flat_and_faster_uphill():
    assert running.gap_factor(0.0) == pytest.approx(1.0)
    assert running.gap_factor(0.10) > 1.3  # 10 % up costs about 40 % more
    assert running.gap_factor(-0.05) < 1.0  # gentle downhill is cheaper
    assert running.gap_factor(-0.30) > running.gap_factor(-0.10)  # steep downhill isn't
    assert running.gap_factor(0.9) == running.gap_factor(running.MAX_GRADE)  # clamped


def test_grades_are_measured_over_a_window():
    distance = [float(d) for d in range(0, 201, 5)]
    altitude = [d * 0.05 for d in distance]  # a steady 5 %
    slope = running.grades(distance, altitude)
    assert slope[20] == pytest.approx(0.05)
    assert running.grades(distance, [100.0] * len(distance))[20] == 0.0


def test_gap_speeds_without_altitude_are_the_recorded_speed():
    assert running.gap_speeds([3.0, None, 3.2], [0, 3, 6], None) == [3.0, None, 3.2]


def test_best_efforts_find_the_fastest_window_and_interpolate_its_start():
    # 2 km at 4 m/s, then 2 km at 5 m/s, sampled every second.
    time_s, distance = [], []
    d = 0.0
    for t in range(901):
        time_s.append(float(t))
        distance.append(d)
        d += 4.0 if d < 2000 else 5.0
    efforts = running.best_efforts(time_s, distance, {"1k": 1000.0, "2k": 2000.0, "5k": 5000.0})
    assert efforts["1k"] == pytest.approx(200.0)  # inside the fast half
    assert efforts["2k"] == pytest.approx(400.0)
    assert "5k" not in efforts  # longer than the run


def test_critical_speed_and_predictions():
    # A runner with CS 4.5 m/s and D′ 200 m: t = (d − D′) / CS.
    efforts = {key: (m - 200) / 4.5 for key, m in running.RUNNING_DISTANCES.items() if m >= 1000}
    fit = running.fit_critical_speed(efforts)
    assert fit is not None
    assert fit.cs_mps == pytest.approx(4.5, rel=1e-4)  # fitted on whole seconds
    assert fit.d_prime_m == pytest.approx(200, rel=1e-2)

    speed, basis = running.suggest_threshold_speed(efforts, fit)
    assert (basis, speed) == ("critical_speed", pytest.approx(4.5 * running.THRESHOLD_FROM_CS, rel=1e-4))

    predictions = {p.key: p for p in running.predict_races({"5k": 1200.0})}
    assert predictions["10k"].time_s == pytest.approx(1200 * 2**1.06)
    assert predictions["10k"].source_key == "5k"
    assert running.predict_races({"400m": 60.0}) == []  # too short to say anything


def test_threshold_from_riegel_without_a_fit():
    speed, basis = running.suggest_threshold_speed({"10k": 2400.0}, None)
    assert basis == "riegel"
    assert 10000 / 2400 > speed > 3.5  # an hour is a little slower than 40 min


def test_rtss_and_hrtss():
    # An hour at threshold is 100.
    assert running.running_tss(3600, 4.0, 4.0) == pytest.approx(100)
    assert running.running_tss(1800, 3.0, 4.0) == pytest.approx(50 * 0.75**2)
    assert running.hr_tss(3600, 170, 170, 50) == pytest.approx(100)
    assert running.hr_tss(3600, 110, 170, 50) == pytest.approx(25)
    assert running.hr_tss(3600, 110, 50, 60) is None


def test_pace_zones_are_shares_of_threshold_speed():
    limits = running.pace_zone_limits(4.0)
    assert len(limits) == 6
    assert limits[3] == pytest.approx(4.0 / 1.01)  # zone 4 ends just under threshold pace


# --- stored and read ------------------------------------------------------------------


def _run(start: datetime = START, *, seconds: int = 1500, speed: float = 4.0, climb: float = 0.0, sub_sport=None) -> bytes:
    records = [
        {
            "t": t,
            "heart_rate": 160,
            "cadence": 88,
            "speed": speed,
            "distance": speed * t,
            "altitude": 100 + climb * speed * t,
        }
        for t in range(seconds)
    ]
    return build_fit(start, records, sport=1, sub_sport=sub_sport)


async def _metrics(client, athlete_id, **values):
    response = await client.post(f"/athletes/{athlete_id}/metrics", json={"effective_date": "2026-01-01", **values})
    assert response.status_code in (200, 201), response.text


async def test_a_run_gets_graded_speed_best_efforts_and_rtss(client, db_session):
    athlete_id = await _rider(client)
    await _metrics(client, athlete_id, threshold_pace_s_per_km=250, lthr=170)  # 4 m/s
    (result,) = await _post_upload(client, athlete_id, _run(climb=0.04))
    activity = result["activity"]

    assert activity["activity_type"] == "running"
    assert activity["avg_cadence"] == 176
    assert activity["avg_gap_mps"] > 4.0  # uphill all the way
    assert activity["ngp_mps"] > 4.0
    assert activity["tss"] == pytest.approx(1499 / 3600 * (activity["ngp_mps"] / 4.0) ** 2 * 100, rel=1e-3)
    async with db_session() as session:
        efforts = {e.distance_key: e.time_s for e in await session.scalars(select(ActivityBestEffort))}
    assert efforts["5k"] == pytest.approx(1250.0)
    assert "10k" not in efforts

    analysis = (await client.get(f"/athletes/{athlete_id}/activities/{activity['id']}/analysis")).json()
    assert analysis["hr_zone_basis"] == "lthr"
    assert analysis["threshold_pace_s_per_km"] == 250
    assert sum(analysis["pace_zones"]["seconds"]) > 1400
    assert [e["distance_key"] for e in analysis["best_efforts"]][:3] == ["400m", "800m", "1k"]


async def test_a_run_with_power_is_never_scored_against_the_cycling_ftp(client):
    athlete_id = await _rider(client)
    await _metrics(client, athlete_id, ftp_w=200)
    records = [{"t": t, "power": 260, "speed": 3.5, "distance": 3.5 * t} for t in range(1200)]
    (result,) = await _post_upload(client, athlete_id, build_fit(START, records, sport=1))
    assert result["activity"]["normalized_power_w"] == pytest.approx(260)
    assert result["activity"]["tss"] is None  # no threshold pace or LTHR yet

    await _metrics(client, athlete_id, threshold_pace_s_per_km=250)
    (activity,) = (await client.get(f"/athletes/{athlete_id}/activities")).json()
    assert activity["tss"] == pytest.approx(1199 / 3600 * (3.5 / 4.0) ** 2 * 100, rel=1e-2)


async def test_hr_tss_without_a_pace_on_a_treadmill(client):
    athlete_id = await _rider(client)
    await _metrics(client, athlete_id, lthr=170, resting_hr=50)
    records = [{"t": t, "heart_rate": 170} for t in range(3601)]
    (result,) = await _post_upload(client, athlete_id, build_fit(START, records, sport=1, sub_sport=1))
    assert result["activity"]["activity_type"] == "treadmill"
    assert result["activity"]["tss"] == pytest.approx(100, rel=1e-2)


async def test_retyping_a_ride_as_a_run_scores_it_by_pace(client):
    athlete_id = await _rider(client)
    await _metrics(client, athlete_id, threshold_pace_s_per_km=250, ftp_w=250)
    records = [{"t": t, "speed": 4.0, "distance": 4.0 * t} for t in range(1800)]
    (result,) = await _post_upload(client, athlete_id, build_fit(START, records))  # says cycling
    url = f"/athletes/{athlete_id}/activities/{result['activity']['id']}"
    assert result["activity"]["tss"] is None

    patched = (await client.patch(url, json={"activity_type": "running"})).json()
    assert patched["tss"] == pytest.approx(1799 / 3600 * 100, rel=1e-2)


async def test_pace_curve_and_running_profile_read_runs_only(client):
    athlete_id = await _rider(client)
    await _metrics(client, athlete_id, threshold_pace_s_per_km=300)
    now = datetime.now(timezone.utc).replace(microsecond=0)
    await _post_upload(client, athlete_id, _run(now - timedelta(days=3), seconds=2700, speed=4.2))
    ride = [{"t": t, "speed": 12.0, "distance": 12.0 * t} for t in range(1200)]
    await _post_upload(client, athlete_id, build_fit(now - timedelta(days=2), ride))

    curve = (await client.get(f"/athletes/{athlete_id}/pace-curve")).json()
    by_key = {p["distance_key"]: p for p in curve}
    assert by_key["5k"]["time_s"] == pytest.approx(5000 / 4.2, rel=1e-3)  # not the ride's 417 s
    assert "half" not in by_key

    profile = (await client.get(f"/athletes/{athlete_id}/running-profile")).json()
    assert profile["threshold_pace_current_s_per_km"] == 300
    suggestion = profile["threshold_pace_suggestion"]
    # A steady run fits CS = its speed (D′ ≈ 0): threshold a little slower.
    assert suggestion["basis"] == "critical_speed"
    assert profile["critical_speed"]["cs_mps"] == pytest.approx(4.2, rel=1e-3)
    assert suggestion["threshold_pace_s_per_km"] == pytest.approx(1000 / (4.2 * 0.95), rel=1e-3)
    predictions = {p["distance_key"]: p for p in profile["predictions"]}
    assert predictions["half"]["source_key"] == "10k"


async def test_a_coach_never_gets_strava_runs(client, db_session):
    athlete_id = await _rider(client)
    (result,) = await _post_upload(client, athlete_id, _run())
    async with db_session() as session:
        activity = await session.get(Activity, __import__("uuid").UUID(result["activity"]["id"]))
        activity.source = "strava"
        await session.commit()
    assert (await client.get(f"/athletes/{athlete_id}/pace-curve")).json()
    async with _coach_of(db_session, athlete_id) as coach:
        assert (await coach.get(f"/athletes/{athlete_id}/pace-curve")).json() == []
