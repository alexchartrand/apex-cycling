"""An athlete's 1RMs: recording one (tested, reported, or estimated from a
set) and the latest per lift on a day."""

import uuid
from datetime import date
from typing import Literal

from pydantic import BaseModel, Field, field_validator, model_validator
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.athletes.models import AthleteLift
from app.workouts.lifts import LIFTS, MAX_ESTIMATE_REPS, estimated_one_rm

LiftSource = Literal["tested", "reported", "estimated"]


class LiftWrite(BaseModel):
    """Either a 1RM (`one_rm_kg`, tested or reported) or a set the athlete
    lifted (`set_kg` × `set_reps`, `set_rir` reps left), from which the 1RM
    is estimated."""

    lift_key: str
    effective_date: date
    one_rm_kg: float | None = Field(default=None, ge=1, le=500)
    source: Literal["tested", "reported"] | None = None
    set_kg: float | None = Field(default=None, ge=0.5, le=500)
    set_reps: int | None = Field(default=None, ge=1, le=MAX_ESTIMATE_REPS)
    set_rir: int | None = Field(default=None, ge=0, le=5)

    @field_validator("lift_key")
    @classmethod
    def _known(cls, key: str) -> str:
        if key not in LIFTS:
            raise ValueError(f"Unknown lift {key!r}")
        return key

    @model_validator(mode="after")
    def _one_or_set(self) -> "LiftWrite":
        has_set = self.set_kg is not None or self.set_reps is not None
        if self.one_rm_kg is not None and has_set:
            raise ValueError("Send a 1RM or a set, not both")
        if self.one_rm_kg is None:
            if self.set_kg is None or self.set_reps is None:
                raise ValueError("A set needs its weight and its reps")
            estimated_one_rm(self.set_kg, self.set_reps, self.set_rir or 0)  # raises when out of range
        return self

    def resolved(self) -> tuple[float, LiftSource]:
        if self.one_rm_kg is not None:
            return self.one_rm_kg, self.source or "tested"
        return round(estimated_one_rm(self.set_kg, self.set_reps, self.set_rir or 0), 1), "estimated"


class LiftRead(BaseModel):
    id: uuid.UUID
    lift_key: str
    effective_date: date
    one_rm_kg: float
    source: str
    set_kg: float | None = None
    set_reps: int | None = None
    set_rir: int | None = None

    model_config = {"from_attributes": True}


async def record_lift(db: AsyncSession, athlete_id: uuid.UUID, payload: LiftWrite) -> AthleteLift:
    """Adds the 1RM, or replaces that lift's entry of the same day. Flushes."""
    one_rm, source = payload.resolved()
    row = await db.scalar(
        select(AthleteLift).where(
            AthleteLift.athlete_id == athlete_id,
            AthleteLift.lift_key == payload.lift_key,
            AthleteLift.effective_date == payload.effective_date,
        )
    )
    if row is None:
        row = AthleteLift(athlete_id=athlete_id, lift_key=payload.lift_key, effective_date=payload.effective_date)
        db.add(row)
    row.one_rm_kg = one_rm
    row.source = source
    row.set_kg, row.set_reps, row.set_rir = payload.set_kg, payload.set_reps, payload.set_rir
    await db.flush()
    return row


async def lift_history(db: AsyncSession, athlete_id: uuid.UUID) -> list[AthleteLift]:
    rows = await db.scalars(
        select(AthleteLift)
        .where(AthleteLift.athlete_id == athlete_id)
        .order_by(AthleteLift.effective_date.desc(), AthleteLift.lift_key)
    )
    return list(rows)


def latest_by_lift(rows: list[AthleteLift], on: date | None = None) -> dict[str, AthleteLift]:
    """The newest entry per lift on or before `on` (all when None)."""
    out: dict[str, AthleteLift] = {}
    for row in sorted(rows, key=lambda r: r.effective_date):
        if on is None or row.effective_date <= on:
            out[row.lift_key] = row
    return out


async def one_rms_on(db: AsyncSession, athlete_id: uuid.UUID, on: date | None = None) -> dict[str, float]:
    """kg per lift key, as of `on`."""
    return {key: row.one_rm_kg for key, row in latest_by_lift(await lift_history(db, athlete_id), on).items()}
