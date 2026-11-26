"""Indoor FTP: a second dated FTP for rides on a trainer

`athlete_metrics.indoor_ftp_w` scores indoor rides (and sizes trainer
files); without one the regular FTP applies.

Revision ID: 0038
Revises: 0037
Create Date: 2026-11-26

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '0038'
down_revision: Union[str, None] = '0037'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column('athlete_metrics', sa.Column('indoor_ftp_w', sa.Integer(), nullable=True))


def downgrade() -> None:
    op.drop_column('athlete_metrics', 'indoor_ftp_w')
