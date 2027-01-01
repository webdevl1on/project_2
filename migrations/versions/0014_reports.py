"""Add report layouts, external offices and acting appointments only."""

import sqlalchemy as sa
from alembic import op

revision = "0014_reports"
down_revision = "0013_position_tariff_text"
branch_labels = depends_on = None


def _tracking():
    return (
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.Column(
            "updated_by", sa.Integer(), sa.ForeignKey("users.id"), nullable=False
        ),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.Column("revision", sa.Integer(), nullable=False),
    )


def upgrade():
    op.create_table(
        "report_layouts",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("name", sa.String(160), nullable=False),
        sa.Column("normalized_name", sa.String(480), nullable=False),
        sa.Column("layout", sa.JSON(), nullable=False),
        *_tracking(),
        sa.UniqueConstraint("normalized_name", name="report_layout_name"),
        sa.CheckConstraint(
            "length(trim(name)) > 0 AND revision > 0", name="report_layout_valid"
        ),
    )
    op.create_table(
        "report_officials",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("name_nominative", sa.String(500), nullable=False),
        sa.Column("name_dative", sa.String(500), nullable=False),
        sa.Column("name_genitive", sa.String(500), nullable=False),
        sa.Column("rank_id", sa.Integer(), sa.ForeignKey("ranks.rank_id")),
        sa.Column("surname", sa.String(100)),
        sa.Column("name", sa.String(100)),
        sa.Column("patronymic", sa.String(100)),
        sa.Column("sex", sa.String(6)),
        sa.Column("manual_forms", sa.JSON(), nullable=False),
        sa.Column("holder_version", sa.Integer(), nullable=False),
        *_tracking(),
        sa.CheckConstraint(
            "(rank_id IS NULL AND surname IS NULL AND name IS NULL AND patronymic IS NULL AND sex IS NULL) OR "
            "(rank_id IS NOT NULL AND surname IS NOT NULL AND name IS NOT NULL AND sex IS NOT NULL AND sex IN ('male','female'))",
            name="report_official_holder",
        ),
    )
    op.create_table(
        "report_acting",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("position_id", sa.Integer(), sa.ForeignKey("positions.position_id")),
        sa.Column("office_id", sa.Integer(), sa.ForeignKey("report_officials.id")),
        sa.Column("person_id", sa.Integer(), sa.ForeignKey("persons.person_id")),
        sa.Column("official_id", sa.Integer(), sa.ForeignKey("report_officials.id")),
        sa.Column("holder_version", sa.Integer()),
        sa.Column("started_at", sa.DateTime(), nullable=False),
        sa.Column(
            "started_by", sa.Integer(), sa.ForeignKey("users.id"), nullable=False
        ),
        sa.Column("ended_at", sa.DateTime()),
        sa.Column("ended_by", sa.Integer(), sa.ForeignKey("users.id")),
        sa.CheckConstraint(
            "(position_id IS NULL) <> (office_id IS NULL)", name="report_acting_target"
        ),
        sa.CheckConstraint(
            "(person_id IS NULL) <> (official_id IS NULL) AND (official_id IS NULL) = (holder_version IS NULL)",
            name="report_acting_holder",
        ),
        sa.CheckConstraint("office_id <> official_id", name="report_acting_other"),
        sa.CheckConstraint(
            "(ended_at IS NULL) = (ended_by IS NULL)", name="report_acting_closed"
        ),
    )
    for source, column in (("staff", "position_id"), ("directory", "office_id")):
        op.create_index(
            "report_one_acting_" + source,
            "report_acting",
            [column],
            unique=True,
            postgresql_where=sa.text("ended_at IS NULL"),
        )


def downgrade():
    raise RuntimeError(
        "Preserve acting history. Restore a verified backup in isolation."
    )
