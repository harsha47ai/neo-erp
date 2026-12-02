"""Approval queue for items that need a person's decision.

Adds approval_request, with at most one pending request per item, and opens
a request for every purchase order already waiting for approval.

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-01
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = '0002'
down_revision = '0001'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table('approval_request',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('entity_type', sa.String(length=100), nullable=False),
    sa.Column('entity_id', sa.String(length=100), nullable=False),
    sa.Column('status', sa.String(length=20), nullable=False),
    sa.Column('summary', sa.Text(), nullable=False),
    sa.Column('requested_by_id', sa.String(length=200), nullable=False),
    sa.Column('requested_by_type', sa.String(length=20), nullable=False),
    sa.Column('requested_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('decided_by_id', sa.String(length=200), nullable=True),
    sa.Column('decided_by_type', sa.String(length=20), nullable=True),
    sa.Column('decided_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('decision_reason', sa.Text(), nullable=True),
    sa.Column('edits', postgresql.JSONB(astext_type=sa.Text()), nullable=True),
    sa.CheckConstraint("status IN ('pending', 'approved', 'rejected', 'withdrawn')", name=op.f('ck_approval_request_status_valid')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_approval_request'))
    )
    op.create_index('ix_approval_request_requested_by_id', 'approval_request', ['requested_by_id'], unique=False)
    op.create_index('ix_approval_request_status', 'approval_request', ['status'], unique=False)
    op.create_index('uq_approval_request_one_pending', 'approval_request', ['entity_type', 'entity_id'], unique=True, postgresql_where=sa.text("status = 'pending'"))
    # Backfill: orders already waiting for approval join the queue.
    op.execute("""
        INSERT INTO approval_request
            (entity_type, entity_id, status, summary, requested_by_id, requested_by_type, requested_at)
        SELECT 'purchase_order', po.id::text, 'pending',
               po.number || ' to ' || s.name || ' (' || s.code || '), ' || po.currency || ' ' || po.total_amount,
               po.created_by_id, po.created_by_type, po.updated_at
        FROM purchase_order po JOIN supplier s ON s.id = po.supplier_id
        WHERE po.status = 'pending_approval'
    """)


def downgrade() -> None:
    op.drop_index('uq_approval_request_one_pending', table_name='approval_request', postgresql_where=sa.text("status = 'pending'"))
    op.drop_index('ix_approval_request_status', table_name='approval_request')
    op.drop_index('ix_approval_request_requested_by_id', table_name='approval_request')
    op.drop_table('approval_request')
