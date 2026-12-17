"""SQLAlchemy models for Assistente Contas a Pagar."""

from datetime import datetime
from uuid import uuid4
from decimal import Decimal
from typing import Optional, List, Dict, Any
from enum import Enum as PyEnum

from sqlalchemy import (
    Column, String, DateTime, Text, ForeignKey, Index, Enum, Numeric, Boolean, Integer
)
from sqlalchemy.dialects.postgresql import UUID, JSONB, INET
from sqlalchemy.orm import relationship, declarative_base
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.mutable import MutableDict

Base = declarative_base()


class JSONBType(JSONB):
    """JSONB type that works with both PostgreSQL and SQLite."""
    pass


class EmailProcessingStatus(PyEnum):
    RECEIVED = "received"
    PROCESSING = "processing"
    VALIDATION_FAILED = "validation_failed"
    NO_ERP_MATCH = "no_erp_match"
    AMBIGUOUS_MATCH = "ambiguous_match"
    AWAITING_APPROVAL = "awaiting_approval"
    APPROVED = "approved"
    REJECTED = "rejected"
    COMPLETED = "completed"
    COST_EXCEEDED = "cost_exceeded"
    ERROR = "error"


class ApprovalStatus(PyEnum):
    PENDING = "pending"
    APPROVED = "approved"
    REJECTED = "rejected"


class SyncDirection(PyEnum):
    ERP_TO_CRM = "erp_to_crm"
    CRM_TO_ERP = "crm_to_erp"


class Email(Base):
    """Email processing record."""
    __tablename__ = "emails"
    
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid4)
    run_id = Column(UUID(as_uuid=True), unique=True, nullable=False, index=True, default=uuid4)
    sender = Column(String(255))
    subject = Column(String(500))
    body = Column(Text)
    received_at = Column(DateTime, default=datetime.utcnow, index=True)
    status = Column(Enum(EmailProcessingStatus), default=EmailProcessingStatus.RECEIVED, index=True)
    error_message = Column(Text, nullable=True)
    cost_limit_usd = Column(Numeric(10, 4), default=0.50)
    cost_spent_usd = Column(Numeric(10, 6), default=0.0)
    completed_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    
    # Relationships
    nfe_documents = relationship("NFEDocument", back_populates="email", cascade="all, delete-orphan")
    boleto_documents = relationship("BoletoDocument", back_populates="email", cascade="all, delete-orphan")
    audit_logs = relationship("AuditLog", back_populates="email", cascade="all, delete-orphan")
    
    __table_args__ = (
        Index('ix_emails_status_created', 'status', 'created_at'),
        Index('ix_emails_sender', 'sender'),
    )


class NFEDocument(Base):
    """NF-e document extracted from email attachment."""
    __tablename__ = "nfe_documents"
    
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid4)
    email_id = Column(UUID(as_uuid=True), ForeignKey("emails.id"), nullable=False, index=True)
    nfe_number = Column(String(50), index=True)
    series = Column(String(10))
    issue_date = Column(DateTime)
    emitter_cnpj = Column(String(18), index=True)
    emitter_name = Column(String(255))
    recipient_cnpj = Column(String(18), index=True)
    recipient_name = Column(String(255))
    total_value = Column(Numeric(15, 2))
    payment_method = Column(String(50))
    raw_xml = Column(Text)
    nfe_metadata = Column(JSONBType, default={})
    notacerta_validated = Column(Boolean, default=False)
    notacerta_result = Column(JSONBType, nullable=True)
    validated_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)
    
    # Relationships
    email = relationship("Email", back_populates="nfe_documents")
    erp_matches = relationship("ERPOrderMatch", back_populates="nfe_document", cascade="all, delete-orphan")
    boleto_documents = relationship("BoletoDocument", back_populates="nfe_document", cascade="all, delete-orphan")
    
    __table_args__ = (
        Index('ix_nfe_emitter_cnpj_date', 'emitter_cnpj', 'issue_date'),
        Index('ix_nfe_recipient_cnpj', 'recipient_cnpj'),
    )


class BoletoDocument(Base):
    """Boleto document extracted from email attachment."""
    __tablename__ = "boleto_documents"
    
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid4)
    nfe_document_id = Column(UUID(as_uuid=True), ForeignKey("nfe_documents.id"), nullable=True, index=True)
    email_id = Column(UUID(as_uuid=True), ForeignKey("emails.id"), nullable=False, index=True)
    digitable_line = Column(String(60))
    barcode = Column(String(50))
    value = Column(Numeric(15, 2))
    due_date = Column(DateTime)
    payer_name = Column(String(255))
    payer_cnpj_cpf = Column(String(18))
    payee_name = Column(String(255))
    payee_cnpj_cpf = Column(String(18))
    our_number = Column(String(30))
    raw_data = Column(JSONBType, default={})
    created_at = Column(DateTime, default=datetime.utcnow)
    
    # Relationships
    nfe_document = relationship("NFEDocument", back_populates="boleto_documents")
    email = relationship("Email", back_populates="boleto_documents")


class ERPOrder(Base):
    """ERP Order reference (from Ponte sync)."""
    __tablename__ = "erp_orders"
    
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid4)
    external_id = Column(String(100), unique=True, index=True)
    order_number = Column(String(50), index=True)
    customer_cnpj = Column(String(18), index=True)
    customer_name = Column(String(255))
    order_value = Column(Numeric(15, 2))
    order_date = Column(DateTime, index=True)
    status = Column(String(50))
    items = Column(JSONBType, default=[])
    synced_at = Column(DateTime, default=datetime.utcnow)
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)


class ERPOrderMatch(Base):
    """Match between NF-e and ERP order."""
    __tablename__ = "erp_order_matches"
    
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid4)
    nfe_document_id = Column(UUID(as_uuid=True), ForeignKey("nfe_documents.id"), nullable=False, index=True)
    erp_order_id = Column(UUID(as_uuid=True), ForeignKey("erp_orders.id"), nullable=False, index=True)
    match_score = Column(Numeric(5, 4))  # 0.0000 to 1.0000
    match_type = Column(String(20))  # exact, fuzzy, ambiguous
    matched_fields = Column(JSONBType, default=[])
    created_at = Column(DateTime, default=datetime.utcnow)
    
    # Relationships
    nfe_document = relationship("NFEDocument", back_populates="erp_matches")
    erp_order = relationship("ERPOrder")


class PaymentProposal(Base):
    """Payment proposal awaiting human approval."""
    __tablename__ = "payment_proposals"
    
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid4)
    email_id = Column(UUID(as_uuid=True), ForeignKey("emails.id"), nullable=False, index=True)
    nfe_document_id = Column(UUID(as_uuid=True), ForeignKey("nfe_documents.id"), nullable=True, index=True)
    erp_order_match_id = Column(UUID(as_uuid=True), ForeignKey("erp_order_matches.id"), nullable=True, index=True)
    boleto_document_id = Column(UUID(as_uuid=True), ForeignKey("boleto_documents.id"), nullable=True, index=True)
    
    suggested_account = Column(String(100))
    cost_estimate_usd = Column(Numeric(10, 6), default=0.0)
    proposal_data = Column(JSONBType, default={})  # Full proposal snapshot
    status = Column(String(20), default="draft")  # draft, pending_approval, approved, rejected, completed
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    completed_at = Column(DateTime, nullable=True)
    
    # Relationships
    email = relationship("Email")
    nfe_document = relationship("NFEDocument")
    erp_order_match = relationship("ERPOrderMatch")
    boleto_document = relationship("BoletoDocument")
    approval = relationship("Approval", back_populates="proposal", uselist=False)


class Approval(Base):
    """Human approval record."""
    __tablename__ = "approvals"
    
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid4)
    proposal_id = Column(UUID(as_uuid=True), ForeignKey("payment_proposals.id"), nullable=False, unique=True, index=True)
    status = Column(Enum(ApprovalStatus), default=ApprovalStatus.PENDING, index=True)
    decided_by = Column(String(100), nullable=True)
    rejection_reason = Column(Text, nullable=True)
    decided_at = Column(DateTime, nullable=True)
    approval_token = Column(String(64), unique=True, index=True)
    callback_url = Column(String(500))
    hmac_signature = Column(String(64))
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    
    # Relationships
    proposal = relationship("PaymentProposal", back_populates="approval")


class AuditLog(Base):
    """Audit log for all agent actions."""
    __tablename__ = "audit_logs"
    
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid4)
    email_id = Column(UUID(as_uuid=True), ForeignKey("emails.id"), nullable=False, index=True)
    run_id = Column(UUID(as_uuid=True), index=True)
    step = Column(String(50), index=True)
    input_data = Column(JSONBType)
    output_data = Column(JSONBType)
    cost_usd = Column(Numeric(10, 6), default=0.0)
    duration_ms = Column(Integer, default=0)
    extra_data = Column(JSONBType, default={})
    created_at = Column(DateTime, default=datetime.utcnow, index=True)
    
    # Relationships
    email = relationship("Email", back_populates="audit_logs")
    
    __table_args__ = (
        Index('ix_audit_logs_email_step', 'email_id', 'step'),
        Index('ix_audit_logs_run_created', 'run_id', 'created_at'),
    )


class CostRecord(Base):
    """Cost tracking record."""
    __tablename__ = "cost_records"
    
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid4)
    email_id = Column(UUID(as_uuid=True), ForeignKey("emails.id"), nullable=False, index=True)
    run_id = Column(UUID(as_uuid=True), index=True)
    operation = Column(String(50), index=True)
    tokens_used = Column(Integer, default=0)
    cost_usd = Column(Numeric(10, 6), default=0.0)
    extra_data = Column(JSONBType, default={})
    created_at = Column(DateTime, default=datetime.utcnow, index=True)
    
    # Relationships
    email = relationship("Email")
    
    __table_args__ = (
        Index('ix_cost_records_email_op', 'email_id', 'operation'),
    )


class SyncEvent(Base):
    """Sync event between ERP and CRM."""
    __tablename__ = "sync_events"
    
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid4)
    event_id = Column(UUID(as_uuid=True), unique=True, index=True)
    event_type = Column(String(50))
    direction = Column(Enum(SyncDirection))
    payload = Column(JSONBType)
    status = Column(String(20), default="pending")
    retries = Column(Integer, default=0)
    last_error = Column(Text, nullable=True)
    processed_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow, index=True)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    
    __table_args__ = (
        Index('ix_sync_events_status_created', 'status', 'created_at'),
        Index('ix_sync_events_direction', 'direction'),
    )