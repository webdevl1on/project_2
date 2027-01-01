"""Tariff is a label such as 5/2; existing whole numbers keep their digits."""
from alembic import op
import sqlalchemy as sa
revision='0013_position_tariff_text'
down_revision='0012_position_details'
branch_labels=depends_on=None

def upgrade():
    op.drop_constraint('org_position_tariff','positions',type_='check')
    op.alter_column('positions','tariff',existing_type=sa.Integer(),type_=sa.String(20),postgresql_using='tariff::varchar(20)')

def downgrade():
    raise RuntimeError('Tariff text must be preserved; restore a verified copy in isolation.')
