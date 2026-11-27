"""Refresh-token rotation with replay detection.

Every refresh token carries a `jti` naming a `RefreshToken` row. Exchanging
it at `/auth/refresh` marks the row used and issues the next token of the
same family. A used token presented again is a replay — someone else holds
a copy — so the whole family is revoked and both holders must sign in
again, except within `REUSE_GRACE` of its rotation: two tabs refreshing at
once share the cookie, and the slower one must not sign everybody out.
"""

import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from sqlalchemy import delete, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.models import RefreshToken
from app.core.security import TokenClaims, create_refresh_token, refresh_token_lifetime

REUSE_GRACE = timedelta(seconds=30)


def _aware(value: datetime) -> datetime:
    return value if value.tzinfo is not None else value.replace(tzinfo=timezone.utc)  # SQLite drops the offset


async def issue_refresh_token(
    db: AsyncSession, user_id: uuid.UUID, remember_me: bool, family_id: uuid.UUID | None = None
) -> str:
    """Stores the row (flushes, the caller commits) and returns the token.
    No `family_id` starts a new family: a fresh login."""
    now = datetime.now(timezone.utc)
    row = RefreshToken(
        id=uuid.uuid4(),
        user_id=user_id,
        family_id=family_id or uuid.uuid4(),
        expires_at=now + refresh_token_lifetime(remember_me),
    )
    db.add(row)
    await db.flush()
    return create_refresh_token(user_id, row.id, row.family_id, remember_me=remember_me)


@dataclass(frozen=True)
class Rotation:
    ok: bool
    replay: bool = False


async def consume(db: AsyncSession, claims: TokenClaims) -> Rotation:
    """Spends the presented token. `ok` means the caller may issue the next
    one in `claims.family_id`; on a replay the family is revoked here (the
    caller commits either way)."""
    if claims.token_id is None or claims.family_id is None:
        return Rotation(ok=False)  # minted before rotation existed
    row = await db.get(RefreshToken, claims.token_id)
    if row is None or row.user_id != claims.user_id or row.family_id != claims.family_id:
        return Rotation(ok=False)
    if row.revoked_at is not None:
        return Rotation(ok=False)

    now = datetime.now(timezone.utc)
    # Conditional update so two simultaneous refreshes can't both spend it
    # as "first use": the loser falls through to the grace check below.
    spent = await db.execute(
        update(RefreshToken)
        .where(RefreshToken.id == row.id, RefreshToken.used_at.is_(None))
        .values(used_at=now)
        .execution_options(synchronize_session=False)
    )
    if spent.rowcount == 1:
        return Rotation(ok=True)

    await db.refresh(row)
    if row.used_at is not None and now - _aware(row.used_at) <= REUSE_GRACE:
        return Rotation(ok=True)
    await revoke_family(db, row.family_id)
    return Rotation(ok=False, replay=True)


async def revoke_family(db: AsyncSession, family_id: uuid.UUID) -> None:
    await db.execute(
        update(RefreshToken)
        .where(RefreshToken.family_id == family_id, RefreshToken.revoked_at.is_(None))
        .values(revoked_at=datetime.now(timezone.utc))
        .execution_options(synchronize_session=False)
    )


async def revoke_all_for_user(db: AsyncSession, user_id: uuid.UUID) -> None:
    """Signs every device out (password change/reset). Tokens issued in the
    same request afterwards start a new family and stay valid."""
    await db.execute(
        update(RefreshToken)
        .where(RefreshToken.user_id == user_id, RefreshToken.revoked_at.is_(None))
        .values(revoked_at=datetime.now(timezone.utc))
        .execution_options(synchronize_session=False)
    )


async def purge_expired(db: AsyncSession) -> int:
    """Expired rows are useless (the JWT `exp` already refuses them); the
    worker drops them daily. Commits."""
    result = await db.execute(
        delete(RefreshToken).where(RefreshToken.expires_at < datetime.now(timezone.utc))
    )
    await db.commit()
    return result.rowcount or 0
