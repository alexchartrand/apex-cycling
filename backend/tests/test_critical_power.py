from datetime import datetime, timedelta, timezone

import pytest

from app.analysis.critical_power import (
    estimate_ftp,
    fit_critical_power,
    ftp_from_test,
    predicted_power,
    worth_suggesting,
)
from app.core.config import get_settings
from tests.fit_builder import build_fit
from tests.test_account import _signup

DURATIONS = (180, 300, 480, 720, 1200)


def _curve(cp: float, w_prime: float, durations=DURATIONS):
    return [(t, cp + w_prime / t) for t in durations]


def test_fit_recovers_cp_and_w_prime_from_an_exact_curve():
    fit = fit_critical_power(_curve(300, 20_000))
    assert fit is not None
    assert fit.cp_w == pytest.approx(300)
    assert fit.w_prime_j == pytest.approx(20_000)
    assert fit.r_squared == pytest.approx(1)
    assert fit.points == 5
    assert predicted_power(fit, 600) == pytest.approx(300 + 20_000 / 600)


def test_fit_ignores_efforts_outside_the_band():
    # A 10 s sprint and a 3 h ride are not on the CP line; they must not bend it.
    curve = _curve(280, 18_000) + [(10, 1400.0), (10_800, 150.0)]
    fit = fit_critical_power(curve)
    assert fit is not None and fit.cp_w == pytest.approx(280) and fit.points == 5


def test_fit_needs_short_and_long_efforts_and_enough_points():
    assert fit_critical_power(_curve(300, 20_000, (180, 300, 480))) is None  # nothing long
    assert fit_critical_power(_curve(300, 20_000, (720, 900, 1200))) is None  # nothing short
    assert fit_critical_power(_curve(300, 20_000, (300, 1200))) is None  # two points
    assert fit_critical_power([]) is None


def test_fit_rejects_an_unphysical_line():
    # Power rising with duration gives a negative slope.
    assert fit_critical_power([(300, 200.0), (600, 250.0), (1200, 300.0)]) is None
    # Work that falls with time gives a negative intercept.
    assert fit_critical_power([(300, 100.0), (600, 300.0), (1200, 500.0)]) is None


def test_ftp_estimate_is_95_percent_of_the_best_20_minutes():
    estimate = estimate_ftp([(300, 350.0), (1200, 300.0), (3600, 270.0)])
    assert estimate is not None and estimate.basis == "best_20min"
    assert estimate.ftp_w == pytest.approx(285.0)
    assert (estimate.source_duration_s, estimate.source_power_w) == (1200, 300.0)
    # The 20-minute rule wins over CP whenever there is a 20-minute effort.
    assert estimate_ftp(_curve(300, 20_000)).basis == "best_20min"


def test_the_best_hour_is_the_ftp_when_it_beats_95_percent_of_20_minutes():
    estimate = estimate_ftp([(1200, 300.0), (3600, 292.0)])  # an even-paced hour
    assert estimate is not None and estimate.basis == "best_60min"
    assert estimate.ftp_w == pytest.approx(292.0)
    assert (estimate.source_duration_s, estimate.source_power_w) == (3600, 292.0)
    # An easier hour stays below the 20-minute rule.
    assert estimate_ftp([(1200, 300.0), (3600, 250.0)]).basis == "best_20min"


def test_without_20_minutes_the_ftp_estimate_is_96_percent_of_cp():
    estimate = estimate_ftp(_curve(300, 20_000, (180, 300, 480, 720, 900)))
    assert estimate is not None and estimate.basis == "critical_power"
    assert estimate.ftp_w == pytest.approx(288.0)
    assert estimate.fit is not None and estimate.fit.cp_w == pytest.approx(300)
    assert estimate.source_duration_s is None


def test_no_ftp_estimate_without_20_minutes_or_a_tight_cp_fit():
    assert estimate_ftp([(300, 350.0), (3600, 270.0)]) is None  # no fit: nothing between 6 and 20 min long
    assert estimate_ftp(_curve(300, 20_000, (180, 300, 480))) is None  # nothing 12 min or longer
    # A scattered curve still fits a physical line, but too loosely to trust.
    loose = [(180, 420.0), (300, 300.0), (480, 380.0), (720, 290.0), (900, 330.0)]
    fit = fit_critical_power(loose)
    assert fit is not None and fit.r_squared < 0.98
    assert estimate_ftp(loose) is None


def test_a_suggestion_close_to_the_current_ftp_is_not_worth_a_prompt():
    assert worth_suggesting(285, None)
    assert worth_suggesting(300, 280)
    assert worth_suggesting(260, 280)  # the data can also say FTP fell
    assert not worth_suggesting(282, 280)


# --- endpoint ----------------------------------------------------------------------------

@pytest.fixture(autouse=True)
def uploads_dir(tmp_path, monkeypatch):
    monkeypatch.setattr(get_settings(), "uploads_dir", str(tmp_path))


async def test_power_profile_suggests_an_ftp_until_the_athlete_has_one(client):
    await _signup(client, "rider@example.com")
    athlete_id = (await client.get("/athletes/me")).json()["id"]
    start = datetime.now(timezone.utc) - timedelta(days=10)
    fit = build_fit(start, [{"t": t, "power": 300, "heart_rate": 140, "cadence": 90, "speed": 10.0, "distance": 10.0 * t} for t in range(1500)])
    uploaded = await client.post(
        f"/athletes/{athlete_id}/activities/upload", files=[("files", ("a.fit", fit, "application/octet-stream"))]
    )
    assert uploaded.json()[0]["status"] == "created"

    profile = (await client.get(f"/athletes/{athlete_id}/power-profile")).json()
    assert profile["ftp_current_w"] is None
    assert profile["ftp_suggestion"]["ftp_w"] == pytest.approx(285)
    assert profile["ftp_suggestion"]["basis"] == "best_20min"
    assert profile["ftp_suggestion"]["source_duration_s"] == 1200
    # Flat 300 W has no short-vs-long contrast beyond the line itself: CP is the 300 W, W' ~ 0.
    assert profile["critical_power"]["cp_w"] == pytest.approx(300, abs=1)

    await client.post(f"/athletes/{athlete_id}/metrics", json={"effective_date": "2026-01-01", "ftp_w": 284})
    profile = (await client.get(f"/athletes/{athlete_id}/power-profile")).json()
    assert profile["ftp_current_w"] == 284
    assert profile["ftp_suggestion"] is None

    # A window that predates the ride sees no power at all.
    assert (await client.get(f"/athletes/{athlete_id}/power-profile?days=14")).status_code == 200
    assert (await client.get(f"/athletes/{athlete_id}/power-profile?days=3")).status_code == 422


async def test_a_steady_hour_is_suggested_as_the_ftp(client):
    await _signup(client, "rider@example.com")
    athlete_id = (await client.get("/athletes/me")).json()["id"]
    start = datetime.now(timezone.utc) - timedelta(days=10)
    fit = build_fit(start, [{"t": t, "power": 280, "speed": 10.0, "distance": 10.0 * t} for t in range(3700)])
    uploaded = await client.post(
        f"/athletes/{athlete_id}/activities/upload", files=[("files", ("a.fit", fit, "application/octet-stream"))]
    )
    assert uploaded.json()[0]["status"] == "created"

    suggestion = (await client.get(f"/athletes/{athlete_id}/power-profile")).json()["ftp_suggestion"]
    assert suggestion["basis"] == "best_60min"
    assert suggestion["ftp_w"] == pytest.approx(280, abs=1)
    assert suggestion["source_duration_s"] == 3600


async def test_without_a_20_minute_effort_the_ftp_comes_from_cp(client):
    await _signup(client, "rider@example.com")
    athlete_id = (await client.get("/athletes/me")).json()["id"]
    start = datetime.now(timezone.utc) - timedelta(days=10)
    # 15 minutes at 300 W: efforts from 3 to 15 min, none of 20.
    fit = build_fit(start, [{"t": t, "power": 300, "speed": 10.0, "distance": 10.0 * t} for t in range(901)])
    uploaded = await client.post(
        f"/athletes/{athlete_id}/activities/upload", files=[("files", ("a.fit", fit, "application/octet-stream"))]
    )
    assert uploaded.json()[0]["status"] == "created"

    suggestion = (await client.get(f"/athletes/{athlete_id}/power-profile")).json()["ftp_suggestion"]
    assert suggestion["basis"] == "critical_power"
    assert suggestion["ftp_w"] == pytest.approx(288, abs=1)
    assert suggestion["cp_w"] == pytest.approx(300, abs=1)
    assert suggestion["cp_points"] >= 3 and suggestion["source_activity_id"] is None


async def test_the_indoor_ftp_is_suggested_from_indoor_rides(client):
    await _signup(client, "rider@example.com")
    athlete_id = (await client.get("/athletes/me")).json()["id"]
    url = f"/athletes/{athlete_id}"

    def ride(days_ago: int, watts: int) -> bytes:
        start = datetime.now(timezone.utc) - timedelta(days=days_ago)
        return build_fit(start, [{"t": t, "power": watts, "speed": 10.0, "distance": 10.0 * t} for t in range(1500)])

    files = [("files", ("out.fit", ride(10, 300), "application/octet-stream")), ("files", ("in.fit", ride(5, 260), "application/octet-stream"))]  # fmt: skip
    created = (await client.post(f"{url}/activities/upload", files=files)).json()
    indoor_id = created[1]["activity"]["id"]
    await client.patch(f"{url}/activities/{indoor_id}", json={"activity_type": "indoor_cycling"})
    await client.post(f"{url}/metrics", json={"effective_date": "2026-01-01", "ftp_w": 285})

    profile = (await client.get(f"{url}/power-profile")).json()
    # The outdoor ride agrees with the FTP; the indoor one says 247 W on the trainer.
    assert profile["ftp_suggestion"] is None
    assert profile["indoor_ftp_current_w"] is None
    assert profile["indoor_ftp_suggestion"]["ftp_w"] == pytest.approx(247)
    assert profile["indoor_ftp_suggestion"]["source_activity_id"] == indoor_id

    await client.post(f"{url}/metrics", json={"effective_date": "2026-01-01", "indoor_ftp_w": 248})
    profile = (await client.get(f"{url}/power-profile")).json()
    assert profile["indoor_ftp_current_w"] == 248 and profile["indoor_ftp_suggestion"] is None


# --- planned FTP tests -------------------------------------------------------------------

EIGHT_MIN_TEST = [
    {"kind": "warmup", "duration_s": 600, "power": {"unit": "ftp_pct", "low": 55}},
    {
        "type": "repeat",
        "count": 2,
        "steps": [
            {"duration_s": 480, "rpe": 10, "test": "8min"},
            {"kind": "recovery", "duration_s": 600, "power": {"unit": "ftp_pct", "low": 50}},
        ],
    },
]


def _seconds(*pieces: tuple[int, int]) -> list[int]:
    return [watts for seconds, watts in pieces for _ in range(seconds)]


async def _upload_ride(client, athlete_id: str, days_ago: int, watts: list[int]) -> str:
    start = datetime.now(timezone.utc) - timedelta(days=days_ago)
    fit = build_fit(start, [{"t": t, "power": w, "speed": 10.0, "distance": 10.0 * t} for t, w in enumerate(watts)])
    created = await client.post(
        f"/athletes/{athlete_id}/activities/upload", files=[("files", ("ride.fit", fit, "application/octet-stream"))]
    )
    return created.json()[0]["activity"]["id"]


async def _done_test(client, athlete_id: str, days_ago: int, workout: list, ride_id: str) -> str:
    url = f"/athletes/{athlete_id}/planned-sessions"
    day = (datetime.now(timezone.utc) - timedelta(days=days_ago)).date().isoformat()
    plan = await client.post(url, json={"planned_date": day, "title": "FTP test", "targets": [], "workout": workout})
    assert plan.status_code == 201, plan.text
    linked = await client.put(f"{url}/{plan.json()['id']}/activity", json={"activity_id": ride_id})
    assert linked.status_code == 200, linked.text
    return plan.json()["id"]


def _test(protocol, curve):
    estimate = ftp_from_test(protocol, curve)
    return estimate.basis, estimate.ftp_w, estimate.source_duration_s


def test_a_test_ride_gives_the_ftp_of_its_protocol():
    curve = [(60, 400.0), (480, 320.0), (1200, 250.0)]
    assert _test("ramp", curve) == ("ramp_test", 300.0, 60)
    assert _test("8min", curve) == ("test_8min", pytest.approx(288.0), 480)
    assert _test("20min", curve) == ("test_20min", pytest.approx(237.5), 1200)
    assert ftp_from_test("ramp", [(480, 300.0)]) is None  # no best minute
    assert ftp_from_test("5min", curve) is None


async def test_a_done_planned_test_suggests_the_ftp_when_it_is_the_highest(client):
    await _signup(client, "rider@example.com")
    athlete_id = (await client.get("/athletes/me")).json()["id"]
    # Two 8-minute efforts at 320 W: its best 20 min is far lower, the test says 288 W.
    ride = await _upload_ride(client, athlete_id, 10, _seconds((600, 150), (480, 320), (600, 150), (480, 320)))
    url = f"/athletes/{athlete_id}/power-profile"
    curve_only = (await client.get(url)).json()["ftp_suggestion"]
    assert curve_only["basis"] == "best_20min" and curve_only["ftp_w"] < 250

    plan_id = await _done_test(client, athlete_id, 10, EIGHT_MIN_TEST, ride)
    suggestion = (await client.get(url)).json()["ftp_suggestion"]
    assert suggestion["basis"] == "test_8min"
    assert suggestion["ftp_w"] == pytest.approx(288, abs=1)
    assert suggestion["source_plan_id"] == plan_id and suggestion["source_activity_id"] == ride
    assert suggestion["source_duration_s"] == 480 and suggestion["source_power_w"] == pytest.approx(320, abs=1)

    # A later 20 minutes at 320 W (304 W) beats the test: the higher one wins.
    await _upload_ride(client, athlete_id, 2, _seconds((1260, 320)))
    assert (await client.get(url)).json()["ftp_suggestion"]["basis"] == "best_20min"


async def test_a_ramp_test_on_a_trainer_suggests_the_indoor_ftp(client):
    await _signup(client, "rider@example.com")
    athlete_id = (await client.get("/athletes/me")).json()["id"]
    ramp = _seconds((300, 100), *((60, 150 + 20 * step) for step in range(13)))  # last minute 390 W
    ride = await _upload_ride(client, athlete_id, 5, ramp)
    await client.patch(f"/athletes/{athlete_id}/activities/{ride}", json={"activity_type": "indoor_cycling"})
    steps = [{"duration_s": 60, "power": {"unit": "watts", "low": 150 + 20 * step}, "test": "ramp"} for step in range(13)]
    await _done_test(client, athlete_id, 5, steps, ride)

    profile = (await client.get(f"/athletes/{athlete_id}/power-profile")).json()
    assert profile["ftp_suggestion"] is None  # no outdoor rides
    assert profile["indoor_ftp_suggestion"]["basis"] == "ramp_test"
    assert profile["indoor_ftp_suggestion"]["ftp_w"] == pytest.approx(292.5, abs=1)


async def test_an_ftp_test_is_for_a_ride(client):
    await _signup(client, "rider@example.com")
    athlete_id = (await client.get("/athletes/me")).json()["id"]
    run = {"planned_date": "2026-12-01", "title": "Run", "targets": [], "sport": "running",
           "workout": [{"duration_s": 1200, "rpe": 9, "test": "20min"}]}  # fmt: skip
    assert (await client.post(f"/athletes/{athlete_id}/planned-sessions", json=run)).status_code == 422


async def test_a_20_minute_test_suggests_an_lthr_from_its_heart_rate(client):
    await _signup(client, "rider@example.com")
    athlete_id = (await client.get("/athletes/me")).json()["id"]
    # 10 min easy at 120 bpm, then the 20 minutes at 300 W and 180 bpm.
    records = [
        {"t": t, "power": 150 if t < 600 else 300, "heart_rate": 120 if t < 600 else 180, "speed": 10.0, "distance": 10.0 * t}
        for t in range(1800)
    ]
    start = datetime.now(timezone.utc) - timedelta(days=5)
    created = await client.post(
        f"/athletes/{athlete_id}/activities/upload",
        files=[("files", ("ride.fit", build_fit(start, records), "application/octet-stream"))],
    )
    ride = created.json()[0]["activity"]["id"]
    url = f"/athletes/{athlete_id}/power-profile"
    assert (await client.get(url)).json()["lthr_suggestion"] is None  # only a test says what the LTHR is

    plan_id = await _done_test(client, athlete_id, 5, [{"duration_s": 1200, "rpe": 9, "test": "20min"}], ride)
    profile = (await client.get(url)).json()
    assert profile["lthr_current"] is None
    assert profile["lthr_suggestion"] == {
        "lthr": 171,  # 95 % of 180
        "source_plan_id": plan_id,
        "source_activity_id": ride,
        "source_date": start.date().isoformat(),
    }

    await client.post(f"/athletes/{athlete_id}/metrics", json={"effective_date": "2026-01-01", "lthr": 170})
    profile = (await client.get(url)).json()
    assert profile["lthr_current"] == 170 and profile["lthr_suggestion"] is None  # within 2 %


async def test_a_ramp_test_says_nothing_of_the_lthr(client):
    await _signup(client, "rider@example.com")
    athlete_id = (await client.get("/athletes/me")).json()["id"]
    start = datetime.now(timezone.utc) - timedelta(days=5)
    records = [{"t": t, "power": 150 + t // 60 * 20, "heart_rate": 120 + t // 60 * 4, "speed": 10.0} for t in range(1500)]
    created = await client.post(
        f"/athletes/{athlete_id}/activities/upload",
        files=[("files", ("ride.fit", build_fit(start, records), "application/octet-stream"))],
    )
    ride = created.json()[0]["activity"]["id"]
    await _done_test(client, athlete_id, 5, [{"duration_s": 60, "power": {"unit": "watts", "low": 150}, "test": "ramp"}], ride)
    assert (await client.get(f"/athletes/{athlete_id}/power-profile")).json()["lthr_suggestion"] is None
