"""API schemas for Assistente Contas a Pagar."""

from pydantic import BaseModel, Field
from typing import Optional, List, Dict, Any
from datetime import datetime
from uuid import UUID


class ProcessRequest(BaseModel):
    """Request to process an email with attachments."""
    email_raw: Optional[str] = None
    attachments: List[Dict[str, Any]] = Field(default_factory=list)
    cost_limit_usd: float = 0.50


class ProcessResponse(BaseModel):
    """Response with run ID."""
    run_id: str
    status: str = "processing"
    message: str = "Processing started"


class BatchProcessRequest(BaseModel):
    """Request to process multiple emails in batch."""
    emails: List[ProcessRequest] = Field(..., min_length=1, max_length=100)
    cost_limit_usd: float = 0.50
    parallel: bool = True
    max_concurrent: int = 5


class BatchProcessResponse(BaseModel):
    """Response with batch run IDs."""
    batch_id: str
    run_ids: List[str]
    status: str = "processing"
    message: str = "Batch processing started"


class StatusResponse(BaseModel):
    """Status of a processing run."""
    run_id: str
    status: str
    current_step: str
    proposal: Optional[Dict[str, Any]] = None
    approval: Optional[Dict[str, Any]] = None
    audit_log: List[Dict[str, Any]] = Field(default_factory=list)
    cost_spent_usd: float
    cost_limit_usd: float


class BatchStatusResponse(BaseModel):
    """Status of a batch processing run."""
    batch_id: str
    status: str
    total: int
    completed: int
    failed: int
    run_statuses: List[StatusResponse]


class ApprovalCallback(BaseModel):
    """Callback payload for approval decision."""
    approval_id: str
    status: str  # approved, rejected
    decided_by: Optional[str] = None
    rejection_reason: Optional[str] = None
    decided_at: Optional[datetime] = None


class HealthResponse(BaseModel):
    """Health check response."""
    status: str
    service: str
    version: str


class ReadinessResponse(BaseModel):
    """Readiness check response."""
    status: str
    graph_compiled: bool
    mcp_running: bool


class ErrorResponse(BaseModel):
    """Error response."""
    detail: str
    code: Optional[str] = None
    run_id: Optional[str] = None