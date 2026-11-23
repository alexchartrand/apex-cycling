"""Activities carry the gear they were ridden in

`activities.gear_setup_id`: the gear of a ride that isn't a linked sqorz
session (a track session recorded on a head unit only), for the cadence it
implies at the recorded speed.

Revision ID: 0031
Revises: 0030
Create Date: 2026-11-23

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '0031'
down_revision: Union[str, None] = '0030'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column('activities', sa.Column('gear_setup_id', sa.Uuid(), nullable=True))
    op.create_foreign_key('fk_activities_gear_setup_id', 'activities', 'gear_setups', ['gear_setup_id'], ['id'])


def downgrade() -> None:
    op.drop_constraint('fk_activities_gear_setup_id', 'activities', type_='foreignkey')
    op.drop_column('activities', 'gear_setup_id')
