"""Gym workouts get a sport of their own

`strength` joins cycling and running as a workout sport (a plain string,
no schema change). Until now a gym session was a "cycling" workout whose
steps carry only RPE or heart-rate targets; the ones that say so in a tag
or their name (gym, strength, musculation…) become `strength`, and so do
the planned sessions scheduled from them or that say so in their title.
An RPE-only workout that doesn't say it is a gym session stays a ride.

Revision ID: 0036
Revises: 0035
Create Date: 2026-11-24

"""
import re
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '0036'
down_revision: Union[str, None] = '0035'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_GYM_WORDS = re.compile(r"\b(gym|strength|musculation|muscu|weights?|lifting|force)\b", re.IGNORECASE)
_RIDE_ONLY = ("power", "pace", "cadence", "distance_m", "laps", "event_key", "gear")

workouts = sa.table(
    'workouts',
    sa.column('id', sa.Uuid),
    sa.column('name', sa.String),
    sa.column('tags', sa.JSON),
    sa.column('sport', sa.String),
    sa.column('steps', sa.JSON),
)
plans = sa.table(
    'planned_sessions',
    sa.column('id', sa.Uuid),
    sa.column('title', sa.String),
    sa.column('sport', sa.String),
    sa.column('workout', sa.JSON),
    sa.column('source_workout_id', sa.Uuid),
)


def _steps(items):
    for item in items or []:
        if item.get('type') == 'repeat':
            yield from _steps(item.get('steps'))
        else:
            yield item


def _gym_steps(items) -> bool:
    steps = list(_steps(items))
    return bool(steps) and not any(step.get(key) is not None for step in steps for key in _RIDE_ONLY)


def _says_gym(*texts) -> bool:
    return any(text and _GYM_WORDS.search(text) for text in texts)


def upgrade() -> None:
    bind = op.get_bind()
    converted = set()
    for row in bind.execute(sa.select(workouts).where(workouts.c.sport == 'cycling')):
        if _gym_steps(row.steps) and _says_gym(row.name, *(row.tags or [])):
            converted.add(row.id)
    for workout_id in converted:
        bind.execute(workouts.update().where(workouts.c.id == workout_id).values(sport='strength'))
    query = sa.select(plans).where(plans.c.workout.is_not(None), sa.or_(plans.c.sport.is_(None), plans.c.sport == 'cycling'))
    for row in bind.execute(query):
        if _gym_steps(row.workout) and (row.source_workout_id in converted or _says_gym(row.title)):
            bind.execute(plans.update().where(plans.c.id == row.id).values(sport='strength'))


def downgrade() -> None:
    op.execute(workouts.update().where(workouts.c.sport == 'strength').values(sport='cycling'))
    op.execute(plans.update().where(plans.c.sport == 'strength').values(sport='cycling'))
