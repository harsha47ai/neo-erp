"""One PostgreSQL schema per product, plus the platform outbox and numbering.

Creates the schemas platform, inventory, sales, procurement, finance, crm, hr
and manufacturing. Moves the audit log and approval queue into platform and
the procurement tables into procurement. Adds platform.outbox_event and
platform.document_sequence.

Revision ID: 0003
Revises: 0002
Create Date: 2026-12-03
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = '0003'
down_revision = '0002'
branch_labels = None
depends_on = None

SCHEMAS = ('platform', 'inventory', 'sales', 'procurement', 'finance', 'crm', 'hr', 'manufacturing')
PLATFORM_TABLES = ('audit_log', 'approval_request')
PROCUREMENT_TABLES = ('supplier', 'purchase_order', 'purchase_order_line')
# Index names include the schema once tables live in one (see NAMING_CONVENTION).
RENAMED_INDEXES = (
    ('platform', 'ix_audit_log_occurred_at', 'ix_platform_audit_log_occurred_at'),
    ('procurement', 'ix_purchase_order_status', 'ix_procurement_purchase_order_status'),
    ('procurement', 'ix_purchase_order_supplier_id', 'ix_procurement_purchase_order_supplier_id'),
    ('procurement', 'ix_purchase_order_line_purchase_order_id', 'ix_procurement_purchase_order_line_purchase_order_id'),
)


def upgrade() -> None:
    for schema in SCHEMAS:
        op.execute(f'CREATE SCHEMA IF NOT EXISTS {schema}')

    op.execute('ALTER FUNCTION public.audit_log_reject_change() SET SCHEMA platform')
    for table in PLATFORM_TABLES:
        op.execute(f'ALTER TABLE public.{table} SET SCHEMA platform')
    for table in PROCUREMENT_TABLES:
        op.execute(f'ALTER TABLE public.{table} SET SCHEMA procurement')
    op.execute('ALTER SEQUENCE public.purchase_order_number_seq SET SCHEMA procurement')
    for schema, old, new in RENAMED_INDEXES:
        op.execute(f'ALTER INDEX {schema}.{old} RENAME TO {new}')

    op.create_table('outbox_event',
    sa.Column('id', sa.BigInteger(), nullable=False),
    sa.Column('event_type', sa.String(length=100), nullable=False),
    sa.Column('source', sa.String(length=50), nullable=False),
    sa.Column('payload', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('occurred_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('processed_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('attempts', sa.Integer(), nullable=False, server_default='0'),
    sa.Column('last_error', sa.Text(), nullable=True),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_outbox_event')),
    schema='platform'
    )
    op.create_index(op.f('ix_platform_outbox_event_event_type'), 'outbox_event', ['event_type'], unique=False, schema='platform')
    op.create_index('ix_outbox_event_pending', 'outbox_event', ['id'], unique=False, schema='platform', postgresql_where=sa.text('processed_at IS NULL'))

    op.create_table('document_sequence',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('key', sa.String(length=50), nullable=False),
    sa.Column('year', sa.Integer(), nullable=False),
    sa.Column('last_value', sa.Integer(), nullable=False),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_document_sequence')),
    sa.UniqueConstraint('key', 'year', name='uq_document_sequence_key_year'),
    schema='platform'
    )


def downgrade() -> None:
    op.drop_table('document_sequence', schema='platform')
    op.drop_index('ix_outbox_event_pending', table_name='outbox_event', schema='platform')
    op.drop_index(op.f('ix_platform_outbox_event_event_type'), table_name='outbox_event', schema='platform')
    op.drop_table('outbox_event', schema='platform')

    for schema, old, new in RENAMED_INDEXES:
        op.execute(f'ALTER INDEX {schema}.{new} RENAME TO {old}')
    op.execute('ALTER SEQUENCE procurement.purchase_order_number_seq SET SCHEMA public')
    for table in PROCUREMENT_TABLES:
        op.execute(f'ALTER TABLE procurement.{table} SET SCHEMA public')
    for table in PLATFORM_TABLES:
        op.execute(f'ALTER TABLE platform.{table} SET SCHEMA public')
    op.execute('ALTER FUNCTION platform.audit_log_reject_change() SET SCHEMA public')

    for schema in reversed(SCHEMAS):
        op.execute(f'DROP SCHEMA IF EXISTS {schema}')
