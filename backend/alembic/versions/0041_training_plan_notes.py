"""Training plans: standing notes

`training_plans.notes` holds what the athlete asked for one plan ("no runs on
Mondays", "no box jumps"), written on the plan form or by the AI coach. Their
lasting preferences across plans live in the AI coach profile's JSON
(`preferences`), which needs no column.

Revision ID: 0041
Revises: 0040
Create Date: 2026-11-30

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '0041'
down_revision: Union[str, None] = '0040'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column('training_plans', sa.Column('notes', sa.Text(), nullable=True))


def downgrade() -> None:
    op.drop_column('training_plans', 'notes')
