"""Gym loads: athletes' 1RMs and training plans' strength goals

`athlete_lifts` holds dated 1RMs per lift (tested, reported to the AI
coach, or estimated from a logged set), which a gym step's % 1RM load
resolves against. `training_plans.strength_goals` says what a plan's gym
work is for. Gym steps' sets/reps/load live in the workout JSON: no schema
change there.

Revision ID: 0037
Revises: 0036
Create Date: 2026-11-25

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '0037'
down_revision: Union[str, None] = '0036'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        'athlete_lifts',
        sa.Column('athlete_id', sa.Uuid(), nullable=False),
        sa.Column('lift_key', sa.String(length=40), nullable=False),
        sa.Column('effective_date', sa.Date(), nullable=False),
        sa.Column('one_rm_kg', sa.Float(), nullable=False),
        sa.Column('source', sa.String(length=20), nullable=False),
        sa.Column('set_kg', sa.Float(), nullable=True),
        sa.Column('set_reps', sa.Integer(), nullable=True),
        sa.Column('set_rir', sa.Integer(), nullable=True),
        sa.Column('id', sa.Uuid(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(['athlete_id'], ['athletes.id']),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('athlete_id', 'lift_key', 'effective_date', name='uq_athlete_lift_date'),
    )
    op.create_index(op.f('ix_athlete_lifts_athlete_id'), 'athlete_lifts', ['athlete_id'], unique=False)
    op.add_column(
        'training_plans',
        sa.Column('strength_goals', sa.JSON(), server_default=sa.text("'[]'"), nullable=False),
    )


def downgrade() -> None:
    op.drop_column('training_plans', 'strength_goals')
    op.drop_index(op.f('ix_athlete_lifts_athlete_id'), table_name='athlete_lifts')
    op.drop_table('athlete_lifts')
