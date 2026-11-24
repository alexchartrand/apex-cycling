"""Running dynamics channels on activity streams

Stride length, vertical oscillation, ground contact time and vertical ratio,
as recorded by running watches and footpods.

Revision ID: 0032
Revises: 0031
Create Date: 2026-11-24

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '0032'
down_revision: Union[str, None] = '0031'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_CHANNELS = ('stride_length_m', 'vertical_oscillation_mm', 'ground_contact_ms', 'vertical_ratio_pct')


def upgrade() -> None:
    for channel in _CHANNELS:
        op.add_column('activity_streams', sa.Column(channel, sa.LargeBinary(), nullable=True))


def downgrade() -> None:
    for channel in reversed(_CHANNELS):
        op.drop_column('activity_streams', channel)
