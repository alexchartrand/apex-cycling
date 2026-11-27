"""Intervals.icu: rescan the history once, now that every activity type is kept

The sync used to keep only rides, runs and gym sessions, and connections have
synced past the rest. Forgetting `last_synced_at` makes the next poll list the
whole backfill window again; activities already imported are skipped by id.
Existing rows get the new activity types with `python -m app.activities.cli
reclassify`, and heart-rate load with `recompute-metrics`.

Revision ID: 0039
Revises: 0038
Create Date: 2026-11-27

"""
from typing import Sequence, Union

from alembic import op

# revision identifiers, used by Alembic.
revision: str = '0039'
down_revision: Union[str, None] = '0038'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # As text: on a fresh database the enum value was added earlier in this same
    # transaction, and Postgres refuses to use a new enum value before it commits.
    op.execute("UPDATE data_source_connections SET last_synced_at = NULL WHERE provider::text = 'intervals_icu'")


def downgrade() -> None:
    # Nothing to undo: the next sync just covers more days than it needed to.
    pass
