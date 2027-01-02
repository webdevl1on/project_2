"""Add an optional completion order to person events. Existing rows stay as they are."""

import sqlalchemy as sa
from alembic import op

revision = "0015_event_end_order"
down_revision = "0014_reports"
branch_labels = depends_on = None


def upgrade():
    op.add_column("person_events", sa.Column("end_order_date", sa.Date()))
    op.add_column("person_events", sa.Column("end_order_number", sa.String()))


def downgrade():
    raise RuntimeError("Preserve completion orders. Restore a verified backup in isolation.")
