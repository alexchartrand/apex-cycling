"""Goals may be running distances, which have no start type

`goals.start_type` becomes nullable: a running goal (`run_5k`…,
`goals/events.py`) has none.

Revision ID: 0035
Revises: 0034
Create Date: 2026-11-24

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '0035'
down_revision: Union[str, None] = '0034'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.alter_column('goals', 'start_type', existing_type=sa.String(length=16), nullable=True)


def downgrade() -> None:
    # Running goals have no track start: they can't survive the old schema.
    for table in ('competitions', 'training_plans'):
        op.execute(f"UPDATE {table} SET goal_id = NULL WHERE goal_id IN (SELECT id FROM goals WHERE start_type IS NULL)")
    op.execute("DELETE FROM goals WHERE start_type IS NULL")
    op.alter_column('goals', 'start_type', existing_type=sa.String(length=16), nullable=False)
