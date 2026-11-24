"""Workouts and planned sessions have a sport

`workouts.sport` (cycling | running; every existing workout is a ride) and
`planned_sessions.sport` (the scheduled workout's sport, null for older
plans = cycling): they decide the targets, the estimates, the file formats
and the Intervals.icu event type.

Revision ID: 0034
Revises: 0033
Create Date: 2026-11-24

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '0034'
down_revision: Union[str, None] = '0033'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column('workouts', sa.Column('sport', sa.String(length=16), server_default=sa.text("'cycling'"), nullable=False))
    op.add_column('planned_sessions', sa.Column('sport', sa.String(length=16), nullable=True))


def downgrade() -> None:
    op.drop_column('planned_sessions', 'sport')
    op.drop_column('workouts', 'sport')
