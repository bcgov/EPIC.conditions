"""store condition numbers as text so identifiers like A7 can be kept (CR-235)

Existing whole numbers are converted to their text form unchanged (7 -> '7').
Condition names are not touched.

Revision ID: a7c3e5f2b9d1
Revises: e8f9a0b1c2d3
Create Date: 2026-12-16

"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = 'a7c3e5f2b9d1'
down_revision = 'e8f9a0b1c2d3'
branch_labels = None
depends_on = None


def upgrade():
    op.alter_column(
        'conditions',
        'condition_number',
        existing_type=sa.Integer(),
        type_=sa.String(length=50),
        existing_nullable=True,
        postgresql_using='condition_number::text',
        schema='condition',
    )


def downgrade():
    conn = op.get_bind()
    non_numeric = conn.execute(
        sa.text(
            "SELECT count(*) FROM condition.conditions "
            "WHERE condition_number IS NOT NULL AND condition_number !~ '^[0-9]+$'"
        )
    ).scalar()
    if non_numeric:
        raise RuntimeError(
            f"{non_numeric} condition(s) have a condition number that is not a whole number "
            "(for example 'A7'). Move those identifiers back into the condition name before "
            "downgrading, or they would be lost."
        )
    op.alter_column(
        'conditions',
        'condition_number',
        existing_type=sa.String(length=50),
        type_=sa.Integer(),
        existing_nullable=True,
        postgresql_using='condition_number::integer',
        schema='condition',
    )
