"""Refresh-token rotation, replay detection and revocation (`app/auth/sessions.py`)."""

from datetime import datetime, timedelta, timezone

import jwt
from sqlalchemy import func, select, update

import app.auth.sessions as sessions
from app.auth.models import RefreshToken
from app.core.config import get_settings
from app.core.security import REFRESH_COOKIE_NAME, TokenType

PASSWORD = "Correcthorse123!"


async def _signup(client, email="rotate@example.com") -> str:
    resp = await client.post("/auth/signup", json={"email": email, "password": PASSWORD, "display_name": "Rider"})
    assert resp.status_code == 201
    return resp.cookies[REFRESH_COOKIE_NAME]


async def _refresh_with(client, token: str):
    client.cookies.set(REFRESH_COOKIE_NAME, token, path="/api/auth")
    return await client.post("/auth/refresh")


async def _age_used_tokens(db_session, seconds: int) -> None:
    async with db_session() as session:
        await session.execute(
            update(RefreshToken)
            .where(RefreshToken.used_at.is_not(None))
            .values(used_at=datetime.now(timezone.utc) - timedelta(seconds=seconds))
        )
        await session.commit()


async def test_refresh_rotates_the_token(client, db_session):
    first = await _signup(client)
    resp = await _refresh_with(client, first)
    assert resp.status_code == 200
    second = resp.cookies[REFRESH_COOKIE_NAME]
    assert second != first

    first_claims = jwt.decode(first, options={"verify_signature": False})
    second_claims = jwt.decode(second, options={"verify_signature": False})
    assert second_claims["fam"] == first_claims["fam"]
    assert second_claims["jti"] != first_claims["jti"]

    assert (await _refresh_with(client, second)).status_code == 200


async def test_concurrent_reuse_within_grace_is_tolerated(client):
    first = await _signup(client)
    assert (await _refresh_with(client, first)).status_code == 200
    # A second tab sent the same cookie a moment later.
    assert (await _refresh_with(client, first)).status_code == 200


async def test_replay_after_grace_revokes_the_whole_family(client, db_session):
    stolen = await _signup(client)
    legit = (await _refresh_with(client, stolen)).cookies[REFRESH_COOKIE_NAME]
    await _age_used_tokens(db_session, int(sessions.REUSE_GRACE.total_seconds()) + 5)

    replay = await _refresh_with(client, stolen)
    assert replay.status_code == 401
    assert "reused" in replay.json()["detail"]
    # The legitimate holder's newer token is gone too.
    assert (await _refresh_with(client, legit)).status_code == 401


async def test_replay_leaves_other_logins_alone(client, db_session):
    device_a = await _signup(client)
    login = await client.post("/auth/login", json={"email": "rotate@example.com", "password": PASSWORD})
    device_b = login.cookies[REFRESH_COOKIE_NAME]

    assert (await _refresh_with(client, device_a)).status_code == 200
    await _age_used_tokens(db_session, 120)
    assert (await _refresh_with(client, device_a)).status_code == 401
    assert (await _refresh_with(client, device_b)).status_code == 200


async def test_logout_revokes_the_refresh_token(client):
    token = await _signup(client)
    client.cookies.set(REFRESH_COOKIE_NAME, token, path="/api/auth")
    assert (await client.post("/auth/logout")).status_code == 204
    # A copy of the cookie kept elsewhere no longer works.
    assert (await _refresh_with(client, token)).status_code == 401


async def test_password_change_revokes_other_devices_but_keeps_this_one(client):
    other_device = await _signup(client)
    login = await client.post("/auth/login", json={"email": "rotate@example.com", "password": PASSWORD})
    this_device = login.cookies[REFRESH_COOKIE_NAME]
    client.cookies.set(REFRESH_COOKIE_NAME, this_device, path="/api/auth")
    resp = await client.post(
        "/auth/change-password", json={"current_password": PASSWORD, "new_password": "Batterystaple456?"}
    )
    assert resp.status_code == 200
    fresh = resp.cookies[REFRESH_COOKIE_NAME]

    assert (await _refresh_with(client, other_device)).status_code == 401
    assert (await _refresh_with(client, fresh)).status_code == 200


async def test_token_without_jti_is_refused(client):
    await _signup(client)
    me = (await client.get("/auth/me")).json()
    settings = get_settings()
    now = datetime.now(timezone.utc)
    legacy = jwt.encode(
        {"sub": me["id"], "type": TokenType.REFRESH.value, "iat": now, "exp": now + timedelta(days=1)},
        settings.jwt_secret,
        algorithm=settings.jwt_algorithm,
    )
    assert (await _refresh_with(client, legacy)).status_code == 401


async def test_purge_drops_only_expired_rows(client, db_session):
    await _signup(client)
    await _signup(client, "second@example.com")
    async with db_session() as session:
        first = await session.scalar(select(RefreshToken).limit(1))
        first.expires_at = datetime.now(timezone.utc) - timedelta(minutes=1)
        await session.commit()
        assert await sessions.purge_expired(session) == 1
        assert await session.scalar(select(func.count()).select_from(RefreshToken)) == 1
