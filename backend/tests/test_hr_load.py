"""Training stress from heart rate for activities without power (and not
runs, which have their own rule): powerless rides, swims, hikes… A gym session
the athlete rated keeps its RPE."""

import pytest

from tests.fit_builder import build_fit
from tests.test_activity_metrics import START, _post_upload, _rider, uploads_dir  # noqa: F401
from tests.test_running_metrics import _metrics

# One hour at LTHR (170, resting 50) is 100 hrTSS.
HOUR_AT_LTHR = [{"t": t, "heart_rate": 170, "speed": 1.0, "distance": 1.0 * t} for t in range(3601)]


async def test_a_ride_without_power_is_scored_by_heart_rate(client):
    athlete_id = await _rider(client)
    await _metrics(client, athlete_id, lthr=170, resting_hr=50, ftp_w=250)
    (result,) = await _post_upload(client, athlete_id, build_fit(START, HOUR_AT_LTHR))
    assert result["activity"]["activity_type"] == "cycling"
    assert result["activity"]["tss"] == pytest.approx(100, rel=1e-2)


async def test_a_ride_with_power_keeps_its_power_score(client):
    athlete_id = await _rider(client)
    await _metrics(client, athlete_id, lthr=170, resting_hr=50, ftp_w=200)
    records = [{"t": t, "heart_rate": 110, "power": 200} for t in range(3601)]
    (result,) = await _post_upload(client, athlete_id, build_fit(START, records))
    assert result["activity"]["tss"] == pytest.approx(100, rel=1e-2)  # IF 1, not the low heart rate


async def test_a_swim_is_typed_and_scored_by_heart_rate(client):
    athlete_id = await _rider(client)
    await _metrics(client, athlete_id, lthr=170, resting_hr=50)
    (result,) = await _post_upload(client, athlete_id, build_fit(START, HOUR_AT_LTHR, sport=5))  # swimming
    assert result["activity"]["activity_type"] == "swimming"
    assert result["activity"]["tss"] == pytest.approx(100, rel=1e-2)


async def test_a_rated_gym_session_is_left_to_its_rpe(client):
    athlete_id = await _rider(client)
    await _metrics(client, athlete_id, lthr=170, resting_hr=50)
    # training / strength_training
    (result,) = await _post_upload(client, athlete_id, build_fit(START, HOUR_AT_LTHR, sport=10, sub_sport=20))
    url = f"/athletes/{athlete_id}/activities/{result['activity']['id']}"
    assert result["activity"]["activity_type"] == "strength"
    assert result["activity"]["tss"] == pytest.approx(100, rel=1e-2)  # no RPE yet: heart rate

    assert (await client.patch(url, json={"rpe": 6})).json()["tss"] is None  # sRPE counts it
    assert (await client.patch(url, json={"rpe": None})).json()["tss"] == pytest.approx(100, rel=1e-2)


async def test_an_lthr_entered_later_scores_earlier_activities(client):
    athlete_id = await _rider(client)
    (result,) = await _post_upload(client, athlete_id, build_fit(START, HOUR_AT_LTHR, sport=5))
    assert result["activity"]["tss"] is None

    await _metrics(client, athlete_id, lthr=170, resting_hr=50)
    (activity,) = (await client.get(f"/athletes/{athlete_id}/activities")).json()
    assert activity["tss"] == pytest.approx(100, rel=1e-2)
