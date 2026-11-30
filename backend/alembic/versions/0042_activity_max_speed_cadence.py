"""Activities: maximum speed and cadence

Shown under the average speed and cadence tiles, like the maximum heart rate.
Filled from the samples on import; existing rows get them from
`python -m app.activities.cli recompute-metrics`.

Revision ID: 0042
Revises: 0041
Create Date: 2026-11-30

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '0042'
down_revision: Union[str, None] = '0041'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column('activities', sa.Column('max_cadence', sa.Float(), nullable=True))
    op.add_column('activities', sa.Column('max_speed_mps', sa.Float(), nullable=True))


def downgrade() -> None:
    op.drop_column('activities', 'max_speed_mps')
    op.drop_column('activities', 'max_cadence')
