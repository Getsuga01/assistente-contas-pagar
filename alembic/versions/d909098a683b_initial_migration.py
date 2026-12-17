"""initial migration

Revision ID: d909098a683b
Revises: 
Create Date: 2026-12-17 00:00:00.000000

"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision = 'd909098a683b'
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Create enum types
    email_processing_status = postgresql.ENUM(
        'received', 'processing', 'validation_failed', 'no_erp_match',
        'ambiguous_match', 'awaiting_approval', 'approved', 'rejected',
        'completed', 'cost_exceeded', 'error',
        name='email_processing_status', create_type=True
    )
    approval_status = postgresql.ENUM(
        'pending', 'approved', 'rejected',
        name='approval_status', create_type=True
    )
    sync_direction = postgresql.ENUM(
        'erp_to_crm', 'crm_to_erp',
        name='sync_direction', create_type=True
    )
    
    email_processing_status.create(op.get_bind(), checkfirst=True)
    approval_status.create(op.get_bind(), checkfirst=True)
    sync_direction.create(op.get_bind(), checkfirst=True)

    # emails table
    op.create_table(
        'emails',
        sa.Column('id', postgresql.UUID(as_uuid=True), primary_key=True, default=sa.text('gen_random_uuid()')),
        sa.Column('run_id', postgresql.UUID(as_uuid=True), unique=True, nullable=False, index=True),
        sa.Column('sender', sa.String(255)),
        sa.Column('subject', sa.String(500)),
        sa.Column('body', sa.Text()),
        sa.Column('received_at', sa.DateTime(), default=sa.text('now()'), index=True),
        sa.Column('status', sa.Enum('received', 'processing', 'validation_failed', 'no_erp_match', 'ambiguous_match', 'awaiting_approval', 'approved', 'rejected', 'completed', 'cost_exceeded', 'error', name='email_processing_status'), default='received', index=True),
        sa.Column('error_message', sa.Text()),
        sa.Column('cost_limit_usd', sa.Numeric(10, 4), default=0.50),
        sa.Column('cost_spent_usd', sa.Numeric(10, 6), default=0.0),
        sa.Column('completed_at', sa.DateTime()),
        sa.Column('created_at', sa.DateTime(), default=sa.text('now()')),
        sa.Column('updated_at', sa.DateTime(), default=sa.text('now()'), onupdate=sa.text('now()')),
    )
    op.create_index('ix_emails_status_created', 'emails', ['status', 'created_at'])
    op.create_index('ix_emails_sender', 'emails', ['sender'])

    # nfe_documents table
    op.create_table(
        'nfe_documents',
        sa.Column('id', sa.UUID(as_uuid=True), primary_key=True),
        sa.Column('email_id', postgresql.UUID(as_uuid=True), sa.ForeignKey('emails.id', ondelete='CASCADE'), nullable=False, index=True),
        sa.Column('nfe_number', sa.String(50), index=True),
        sa.Column('series', sa.String(10)),
        sa.Column('issue_date', sa.DateTime()),
        sa.Column('emitter_cnpj', sa.String(18), index=True),
        sa.Column('emitter_name', sa.String(255)),
        sa.Column('recipient_cnpj', sa.String(18), index=True),
        sa.Column('recipient_name', sa.String(255)),
        sa.Column('total_value', sa.Numeric(15, 2)),
        sa.Column('payment_method', sa.String(50)),
        sa.Column('raw_xml', sa.Text()),
        sa.Column('nfe_metadata', postgresql.JSONB, default={}),
        sa.Column('notacerta_validated', sa.Boolean, default=False),
        sa.Column('notacerta_result', postgresql.JSONB),
        sa.Column('validated_at', sa.DateTime()),
        sa.Column('created_at', sa.DateTime(), default=sa.text('now()')),
    )
    op.create_index('ix_nfe_emitter_cnpj_date', 'nfe_documents', ['emitter_cnpj', 'issue_date'])
    op.create_index('ix_nfe_recipient_cnpj', 'nfe_documents', ['recipient_cnpj'])

    # boleto_documents table
    op.create_table(
        'boleto_documents',
        sa.Column('id', sa.UUID(), primary_key=True),
        sa.Column('nfe_document_id', postgresql.UUID(as_uuid=True), sa.ForeignKey('nfe_documents.id', ondelete='SET NULL'), nullable=True, index=True),
        sa.Column('email_id', postgresql.UUID(as_uuid=True), sa.ForeignKey('emails.id', ondelete='CASCADE'), nullable=False, index=True),
        sa.Column('digitable_line', sa.String(60)),
        sa.Column('barcode', sa.String(50)),
        sa.Column('value', sa.Numeric(15, 2)),
        sa.Column('due_date', sa.DateTime()),
        sa.Column('payer_name', sa.String(255)),
        sa.Column('payer_cnpj_cpf', sa.String(18)),
        sa.Column('payee_name', sa.String(255)),
        sa.Column('payee_cnpj_cpf', sa.String(18)),
        sa.Column('our_number', sa.String(30)),
        sa.Column('raw_data', postgresql.JSONB, default={}),
        sa.Column('created_at', sa.DateTime(), default=sa.text('now()')),
    )
    op.create_index('ix_boleto_email_id', 'boleto_documents', ['email_id'])

    # erp_orders table
    op.create_table(
        'erp_orders',
        sa.Column('id', sa.UUID(), primary_key=True),
        sa.Column('external_id', sa.String(100), unique=True, index=True),
        sa.Column('order_number', sa.String(50), index=True),
        sa.Column('customer_cnpj', sa.String(18), index=True),
        sa.Column('customer_name', sa.String(255)),
        sa.Column('order_value', sa.Numeric(15, 2)),
        sa.Column('order_date', sa.DateTime(), index=True),
        sa.Column('status', sa.String(50)),
        sa.Column('items', postgresql.JSONB, default=[]),
        sa.Column('synced_at', sa.DateTime(), default=sa.text('now()')),
        sa.Column('created_at', sa.DateTime(), default=sa.text('now()')),
        sa.Column('updated_at', sa.DateTime(), default=sa.text('now()'), onupdate=sa.text('now()')),
    )
    op.create_index('ix_erp_orders_customer_cnpj', 'erp_orders', ['customer_cnpj'])

    # erp_order_matches table
    op.create_table(
        'erp_order_matches',
        sa.Column('id', sa.UUID(), primary_key=True),
        sa.Column('nfe_document_id', postgresql.UUID(as_uuid=True), sa.ForeignKey('nfe_documents.id', ondelete='CASCADE'), nullable=False, index=True),
        sa.Column('erp_order_id', postgresql.UUID(as_uuid=True), sa.ForeignKey('erp_orders.id', ondelete='CASCADE'), nullable=False, index=True),
        sa.Column('match_score', sa.Numeric(5, 4)),
        sa.Column('match_type', sa.String(20)),
        sa.Column('matched_fields', postgresql.JSONB, default=[]),
        sa.Column('created_at', sa.DateTime(), default=sa.text('now()')),
    )

    # payment_proposals table
    op.create_table(
        'payment_proposals',
        sa.Column('id', sa.UUID(), primary_key=True),
        sa.Column('email_id', postgresql.UUID(as_uuid=True), sa.ForeignKey('emails.id', ondelete='CASCADE'), nullable=False, index=True),
        sa.Column('nfe_document_id', postgresql.UUID(as_uuid=True), sa.ForeignKey('nfe_documents.id', ondelete='SET NULL'), nullable=True, index=True),
        sa.Column('erp_order_match_id', postgresql.UUID(as_uuid=True), sa.ForeignKey('erp_order_matches.id', ondelete='SET NULL'), nullable=True, index=True),
        sa.Column('boleto_document_id', postgresql.UUID(as_uuid=True), sa.ForeignKey('boleto_documents.id', ondelete='SET NULL'), nullable=True, index=True),
        sa.Column('suggested_account', sa.String(100)),
        sa.Column('cost_estimate_usd', sa.Numeric(10, 6), default=0.0),
        sa.Column('proposal_data', postgresql.JSONB, default={}),
        sa.Column('status', sa.String(20), default='draft'),
        sa.Column('created_at', sa.DateTime(), default=sa.text('now()')),
        sa.Column('updated_at', sa.DateTime(), default=sa.text('now()'), onupdate=sa.text('now()')),
        sa.Column('completed_at', sa.DateTime()),
    )

    # approvals table
    approval_status = postgresql.ENUM('pending', 'approved', 'rejected', name='approval_status', create_type=True)
    approval_status.create(op.get_bind(), checkfirst=True)
    
    op.create_table(
        'approvals',
        sa.Column('id', sa.UUID(), primary_key=True),
        sa.Column('proposal_id', postgresql.UUID(as_uuid=True), sa.ForeignKey('payment_proposals.id', ondelete='CASCADE'), nullable=False, unique=True, index=True),
        sa.Column('status', sa.Enum('pending', 'approved', 'rejected', name='approval_status'), default='pending', index=True),
        sa.Column('decided_by', sa.String(100)),
        sa.Column('rejection_reason', sa.Text()),
        sa.Column('decided_at', sa.DateTime()),
        sa.Column('approval_token', sa.String(64), unique=True, index=True),
        sa.Column('callback_url', sa.String(500)),
        sa.Column('hmac_signature', sa.String(64)),
        sa.Column('created_at', sa.DateTime(), default=sa.text('now()')),
        sa.Column('updated_at', sa.DateTime(), default=sa.text('now()'), onupdate=sa.text('now()')),
    )

    # audit_logs table
    op.create_table(
        'audit_logs',
        sa.Column('id', sa.UUID(), primary_key=True),
        sa.Column('email_id', postgresql.UUID(as_uuid=True), sa.ForeignKey('emails.id', ondelete='CASCADE'), nullable=False, index=True),
        sa.Column('run_id', postgresql.UUID(), index=True),
        sa.Column('step', sa.String(50), index=True),
        sa.Column('input_data', postgresql.JSONB),
        sa.Column('output_data', postgresql.JSONB),
        sa.Column('cost_usd', sa.Numeric(10, 6), default=0.0),
        sa.Column('duration_ms', sa.Integer(), default=0),
        sa.Column('metadata', postgresql.JSONB, default={}),
        sa.Column('created_at', sa.DateTime(), default=sa.text('now()'), index=True),
    )
    op.create_index('ix_audit_logs_email_step', 'audit_logs', ['email_id', 'step'])
    op.create_index('ix_audit_logs_run_created', 'audit_logs', ['run_id', 'created_at'])

    # cost_records table
    op.create_table(
        'cost_records',
        sa.Column('id', sa.UUID(), primary_key=True),
        sa.Column('email_id', postgresql.UUID(as_uuid=True), sa.ForeignKey('emails.id', ondelete='CASCADE'), nullable=False, index=True),
        sa.Column('run_id', postgresql.UUID(), index=True),
        sa.Column('operation', sa.String(50), index=True),
        sa.Column('tokens_used', sa.Integer(), default=0),
        sa.Column('cost_usd', sa.Numeric(10, 6), default=0.0),
        sa.Column('metadata', postgresql.JSONB, default={}),
        sa.Column('created_at', sa.DateTime(), default=sa.text('now()'), index=True),
    )
    op.create_index('ix_cost_records_email_op', 'cost_records', ['email_id', 'operation'])

    # sync_events table
    sync_direction = postgresql.ENUM('erp_to_crm', 'crm_to_erp', name='sync_direction', create_type=True)
    sync_direction.create(op.get_bind(), checkfirst=True)
    
    op.create_table(
        'sync_events',
        sa.Column('id', sa.UUID(), primary_key=True),
        sa.Column('event_id', sa.UUID(), unique=True, index=True),
        sa.Column('event_type', sa.String(50)),
        sa.Column('direction', sa.Enum('erp_to_crm', 'crm_to_erp', name='sync_direction')),
        sa.Column('payload', postgresql.JSONB),
        sa.Column('status', sa.String(20), default='pending'),
        sa.Column('retries', sa.Integer(), default=0),
        sa.Column('last_error', sa.Text()),
        sa.Column('processed_at', sa.DateTime()),
        sa.Column('created_at', sa.DateTime(), default=sa.text('now()'), index=True),
        sa.Column('updated_at', sa.DateTime(), default=sa.text('now()'), onupdate=sa.text('now()')),
    )
    op.create_index('ix_sync_events_status_created', 'sync_events', ['status', 'created_at'])
    op.create_index('ix_sync_events_direction', 'sync_events', ['direction'])


def downgrade() -> None:
    # Drop tables in reverse order
    op.drop_table('sync_events')
    op.drop_table('cost_records')
    op.drop_table('audit_logs')
    op.drop_table('approvals')
    op.create_table('approvals')
    op.drop_table('payment_proposals')
    op.drop_table('erp_order_matches')
    op.drop_table('erp_orders')
    op.drop_table('boleto_documents')
    op.drop_table('nfe_documents')
    op.drop_table('emails')
    
    # Drop enum types
    op.execute('DROP TYPE IF EXISTS sync_direction')
    op.execute('DROP TYPE IF EXISTS approval_status')
    op.execute('DROP TYPE IF EXISTS email_processing_status')