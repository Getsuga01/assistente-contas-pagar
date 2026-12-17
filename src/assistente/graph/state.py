"""LangGraph state definition for Assistente Contas a Pagar."""

from typing import TypedDict, List, Optional, Dict, Any, Literal
from datetime import datetime
from uuid import UUID, uuid4
from pydantic import BaseModel, Field
from decimal import Decimal


class NFEData(BaseModel):
    """Extracted NF-e data."""
    nfe_number: str
    series: str
    issue_date: datetime
    emitter_cnpj: str
    emitter_name: str
    recipient_cnpj: str
    recipient_name: str
    total_value: Decimal
    items: List[Dict[str, Any]] = Field(default_factory=list)
    payment_method: Optional[str] = None
    raw_xml: Optional[str] = None


class BoletoData(BaseModel):
    """Extracted boleto data."""
    digitable_line: Optional[str] = None
    barcode: Optional[str] = None
    value: Decimal
    due_date: datetime
    payer_name: Optional[str] = None
    payer_cnpj_cpf: Optional[str] = None
    payee_name: Optional[str] = None
    payee_cnpj_cpf: Optional[str] = None
    our_number: Optional[str] = None


class ERPOrderMatch(BaseModel):
    """ERP order match result."""
    order_id: str
    order_number: str
    customer_cnpj: str
    customer_name: str
    order_value: Decimal
    order_date: datetime
    match_score: float = Field(ge=0.0, le=1.0)
    match_type: Literal["exact", "fuzzy", "ambiguous"] = "fuzzy"


class NotaCertaValidation(BaseModel):
    """NotaCerta validation result."""
    valid: bool
    findings: List[Dict[str, Any]] = Field(default_factory=list)
    summary_pt_br: str = ""
    validated_at: datetime = Field(default_factory=datetime.utcnow)


class PaymentProposal(BaseModel):
    """Payment proposal for human approval."""
    proposal_id: UUID = Field(default_factory=uuid4)
    nfe_data: NFEData
    boleto_data: Optional[BoletoData] = None
    erp_match: Optional[ERPOrderMatch] = None
    suggested_account: Optional[str] = None
    cost_estimate_usd: float = 0.0
    created_at: datetime = Field(default_factory=datetime.utcnow)


class ApprovalStatus(BaseModel):
    """Human approval status."""
    approval_id: UUID
    status: Literal["pending", "approved", "rejected"] = "pending"
    decided_at: Optional[datetime] = None
    decided_by: Optional[str] = None
    rejection_reason: Optional[str] = None


class AuditLogEntry(BaseModel):
    """Audit log entry."""
    timestamp: datetime = Field(default_factory=datetime.utcnow)
    step: str
    input_data: Dict[str, Any] = Field(default_factory=dict)
    output_data: Dict[str, Any] = Field(default_factory=dict)
    cost_usd: float = 0.0
    duration_ms: int = 0
    metadata: Dict[str, Any] = Field(default_factory=dict)


class CostRecord(BaseModel):
    """Cost tracking record."""
    operation: str
    tokens_used: int = 0
    cost_usd: float = 0.0
    timestamp: datetime = Field(default_factory=datetime.utcnow)


class AgentState(TypedDict):
    """LangGraph agent state."""
    # Input
    email_raw: Optional[str]
    attachments: List[Dict[str, Any]]
    
    # Extracted data
    nfe_data: Optional[NFEData]
    boleto_data: Optional[BoletoData]
    
    # Validation
    notacerta_result: Optional[NotaCertaValidation]
    
    # ERP Matching
    erp_matches: List[ERPOrderMatch]
    
    # Proposal
    proposal: Optional[PaymentProposal]
    
    # Approval
    approval: Optional[ApprovalStatus]
    
    # Cost tracking
    cost_estimate_usd: float
    cost_spent_usd: float
    cost_limit_usd: float
    
    # Audit
    audit_log: List[AuditLogEntry]
    
    # Control flow
    current_step: str
    error: Optional[str]
    should_continue: bool
    
    # Metadata
    run_id: UUID
    created_at: datetime


# Default state factory
def create_initial_state(
    email_raw: Optional[str] = None,
    attachments: Optional[List[Dict[str, Any]]] = None,
    cost_limit_usd: float = 0.50
) -> AgentState:
    """Create initial agent state."""
    run_id = uuid4()
    return AgentState(
        email_raw=email_raw,
        attachments=attachments or [],
        nfe_data=None,
        boleto_data=None,
        notacerta_result=None,
        erp_matches=[],
        proposal=None,
        approval=None,
        cost_estimate_usd=0.0,
        cost_spent_usd=0.0,
        cost_limit_usd=cost_limit_usd,
        audit_log=[],
        current_step="initialized",
        error=None,
        should_continue=True,
        run_id=uuid4(),
        created_at=datetime.utcnow(),
    )