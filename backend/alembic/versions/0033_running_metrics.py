"""Running metrics: threshold pace and LTHR, graded speed, best efforts

`athlete_metrics.threshold_pace_s_per_km` / `lthr` (the running thresholds
rTSS, pace zones and heart-rate zones are measured against),
`activities.ngp_mps` / `avg_gap_mps` (normalized and average grade-adjusted
speed, so rTSS is re-derived without decoding streams) and
`activity_best_efforts` (fastest time over each standard running distance).

Revision ID: 0033
Revises: 0032
Create Date: 2026-11-24

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '0033'
down_revision: Union[str, None] = '0032'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column('athlete_metrics', sa.Column('threshold_pace_s_per_km', sa.Integer(), nullable=True))
    op.add_column('athlete_metrics', sa.Column('lthr', sa.Integer(), nullable=True))
    op.add_column('activities', sa.Column('ngp_mps', sa.Float(), nullable=True))
    op.add_column('activities', sa.Column('avg_gap_mps', sa.Float(), nullable=True))
    op.create_table(
        'activity_best_efforts',
        sa.Column('activity_id', sa.Uuid(), nullable=False),
        sa.Column('distance_key', sa.String(length=16), nullable=False),
        sa.Column('time_s', sa.Float(), nullable=False),
        sa.ForeignKeyConstraint(['activity_id'], ['activities.id']),
        sa.PrimaryKeyConstraint('activity_id', 'distance_key'),
    )


def downgrade() -> None:
    op.drop_table('activity_best_efforts')
    op.drop_column('activities', 'avg_gap_mps')
    op.drop_column('activities', 'ngp_mps')
    op.drop_column('athlete_metrics', 'lthr')
    op.drop_column('athlete_metrics', 'threshold_pace_s_per_km')
