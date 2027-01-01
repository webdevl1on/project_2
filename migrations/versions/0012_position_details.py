"""Optional staffing details of a position; existing rows stay unchanged."""
from alembic import op
import sqlalchemy as sa
revision='0012_position_details'
down_revision='0011_security_operations_audit'
branch_labels=depends_on=None

def upgrade():
    op.add_column('positions',sa.Column('shpk',sa.String(100)))
    op.add_column('positions',sa.Column('vos',sa.String(30)))
    op.add_column('positions',sa.Column('tariff',sa.Integer()))
    op.create_check_constraint('org_position_tariff','positions','tariff IS NULL OR tariff BETWEEN 1 AND 99')

def downgrade():
    raise RuntimeError('Staffing details must be preserved; restore a verified copy in isolation.')
