"""add the Correction Order document type and the condition links to it

correction_order_id: the order holding the condition. source_condition_id: the condition it corrects.

Revision ID: c4d8e2f6a1b3
Revises: b8d4f6a3c0e2
Create Date: 2026-12-23

"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = 'c4d8e2f6a1b3'
down_revision = 'b8d4f6a3c0e2'
branch_labels = None
depends_on = None

CORRECTION_ORDER_TYPE_ID = 5
OTHER_ORDERS_CATEGORY_ID = 3


def upgrade():
    # No ON CONFLICT: fail if id 5 is taken.
    op.execute(
        f"""
        INSERT INTO condition.document_types (id, document_type, created_date, updated_date)
        VALUES ({CORRECTION_ORDER_TYPE_ID}, 'Correction Order', NOW(), NOW())
        """
    )
    op.execute(
        """
        SELECT setval(
            pg_get_serial_sequence('condition.document_types', 'id'),
            (SELECT max(id) FROM condition.document_types)
        )
        """
    )
    op.execute(
        f"""
        INSERT INTO condition.document_type_categories
            (document_type_id, document_category_id, created_date, updated_date)
        VALUES ({CORRECTION_ORDER_TYPE_ID}, {OTHER_ORDERS_CATEGORY_ID}, NOW(), NOW())
        """
    )

    op.add_column(
        'conditions',
        sa.Column(
            'correction_order_id',
            sa.String(),
            sa.ForeignKey('condition.documents.document_id', ondelete='CASCADE'),
            nullable=True,
        ),
        schema='condition',
    )
    op.create_index(
        'ix_conditions_correction_order_id', 'conditions', ['correction_order_id'], schema='condition'
    )
    # No ondelete: RESTRICT would break project cascades.
    op.add_column(
        'conditions',
        sa.Column(
            'source_condition_id',
            sa.Integer(),
            sa.ForeignKey('condition.conditions.id'),
            nullable=True,
        ),
        schema='condition',
    )
    op.create_index(
        'ix_conditions_source_condition_id', 'conditions', ['source_condition_id'], schema='condition'
    )
    op.create_check_constraint(
        'ck_condition_single_holder',
        'conditions',
        'amended_document_id IS NULL OR correction_order_id IS NULL',
        schema='condition',
    )


def downgrade():
    conn = op.get_bind()
    orders = conn.execute(
        sa.text(
            "SELECT count(*) FROM condition.documents WHERE document_type_id = :type_id"
        ),
        {'type_id': CORRECTION_ORDER_TYPE_ID},
    ).scalar()
    if orders:
        raise RuntimeError(
            f"{orders} Correction Order document(s) exist. Downgrading would remove the type and the "
            "conditions linked to them; delete those documents first."
        )
    linked = conn.execute(
        sa.text("SELECT count(*) FROM condition.conditions WHERE correction_order_id IS NOT NULL")
    ).scalar()
    if linked:
        raise RuntimeError(
            f"{linked} condition(s) are linked to a Correction Order. Downgrading would remove the links; "
            "delete those conditions first."
        )
    op.drop_constraint('ck_condition_single_holder', 'conditions', schema='condition', type_='check')
    op.drop_index('ix_conditions_source_condition_id', table_name='conditions', schema='condition')
    op.drop_column('conditions', 'source_condition_id', schema='condition')
    op.drop_index('ix_conditions_correction_order_id', table_name='conditions', schema='condition')
    op.drop_column('conditions', 'correction_order_id', schema='condition')
    op.execute(
        f"DELETE FROM condition.document_type_categories WHERE document_type_id = {CORRECTION_ORDER_TYPE_ID}"
    )
    op.execute(f"DELETE FROM condition.document_types WHERE id = {CORRECTION_ORDER_TYPE_ID}")
