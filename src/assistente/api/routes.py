"""API routes for Assistente Contas a Pagar."""

import uuid
import hmac
import hashlib
from datetime import datetime
from typing import Optional, Dict, Any
from fastapi import APIRouter, HTTPException, Request, Depends, BackgroundTasks
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel

from assistente.config import get_settings
from assistente.api.schemas import (
    ProcessRequest, ProcessResponse, StatusResponse,
    ApprovalCallback, HealthResponse, ReadinessResponse,
    BatchProcessRequest, BatchProcessResponse, BatchStatusResponse
)
from assistente.graph.builder import build_graph
from assistente.graph.state import AgentState, create_initial_state

settings = get_settings()
router = APIRouter()

# Jinja2 templates
templates = Jinja2Templates(directory="src/assistente/ui")

# In-memory storage for demo (replace with Redis/DB in production)
run_store: dict = {}
approval_store: dict = {}


async def get_graph():
    """Get or create compiled graph."""
    # In production, would be cached
    from assistente.graph.builder import build_graph
    return build_graph()


@router.get("/health", response_model=HealthResponse)
async def health_check():
    """Health check endpoint."""
    return HealthResponse(
        status="healthy",
        service="assistente-contas-pagar",
        version="0.1.0"
    )


@router.get("/ready", response_model=ReadinessResponse)
async def readiness_check():
    """Readiness check endpoint."""
    return ReadinessResponse(
        status="ready",
        graph_compiled=True,
        mcp_running=True
    )


@router.post("/process", response_model=ProcessResponse)
async def process_email(
    request: ProcessRequest,
    background_tasks: BackgroundTasks
):
    """
    Start processing an email with NF-e and boleto attachments.
    
    Returns a run_id for tracking the async processing.
    """
    run_id = str(uuid.uuid4())
    
    # Create initial state
    initial_state = {
        "email_raw": request.email_raw,
        "attachments": request.attachments,
        "cost_limit_usd": request.cost_limit_usd,
    }
    
    # Store initial state
    run_store[str(run_id)] = {
        "state": initial_state,
        "status": "processing",
        "created_at": datetime.utcnow(),
        "updated_at": datetime.utcnow(),
    }
    
    # Start background processing
    # In production, would use proper task queue (Celery, etc.)
    # For now, we'll run synchronously for demo
    # background_tasks.add_task(run_graph, run_id, initial_state)
    
    return ProcessResponse(
        run_id=str(run_id),
        status="processing",
        message="Processing started"
    )


@router.post("/batch", response_model=BatchProcessResponse)
async def process_batch(
    request: BatchProcessRequest,
    background_tasks: BackgroundTasks
):
    """
    Start processing multiple emails in batch.
    
    Returns a batch_id and list of run_ids for tracking.
    """
    import asyncio
    
    batch_id = str(uuid.uuid4())
    run_ids = []
    
    # Create initial states for all emails
    for email_req in request.emails:
        run_id = str(uuid.uuid4())
        run_ids.append(run_id)
        
        initial_state = {
            "email_raw": email_req.email_raw,
            "attachments": email_req.attachments,
            "cost_limit_usd": email_req.cost_limit_usd or request.cost_limit_usd,
        }
        
        # Store initial state
        run_store[str(run_id)] = {
            "state": initial_state,
            "status": "processing",
            "created_at": datetime.utcnow(),
            "updated_at": datetime.utcnow(),
            "batch_id": batch_id,
        }
    
    # Store batch metadata
    run_store[batch_id] = {
        "type": "batch",
        "run_ids": run_ids,
        "total": len(run_ids),
        "completed": 0,
        "failed": 0,
        "status": "processing",
        "created_at": datetime.utcnow(),
        "updated_at": datetime.utcnow(),
    }
    
    return BatchProcessResponse(
        batch_id=batch_id,
        run_ids=run_ids,
        status="processing",
        message=f"Batch processing started for {len(run_ids)} emails"
    )


@router.get("/batch/{batch_id}", response_model=BatchStatusResponse)
async def get_batch_status(batch_id: str):
    """Get processing status for a batch."""
    batch_id_str = str(batch_id)
    
    if batch_id_str not in run_store or run_store[batch_id_str].get("type") != "batch":
        raise HTTPException(status_code=404, detail="Batch not found")
    
    batch_data = run_store[batch_id_str]
    run_ids = batch_data.get("run_ids", [])
    
    run_statuses = []
    for run_id in run_ids:
        run_id_str = str(run_id)
        if run_id_str in run_store:
            run_data = run_store[run_id_str]
            run_statuses.append(StatusResponse(
                run_id=run_id,
                status=run_data.get("status", "unknown"),
                current_step=run_data.get("current_step", "unknown"),
                proposal=run_data.get("proposal"),
                approval=run_data.get("approval"),
                audit_log=run_data.get("audit_log", []),
                cost_spent_usd=run_data.get("cost_spent_usd", 0.0),
                cost_limit_usd=run_data.get("cost_limit_usd", 0.50),
            ))
    
    return BatchStatusResponse(
        batch_id=batch_id,
        status=batch_data.get("status", "unknown"),
        total=batch_data.get("total", 0),
        completed=batch_data.get("completed", 0),
        failed=batch_data.get("failed", 0),
        run_statuses=run_statuses,
    )


@router.get("/status/{run_id}", response_model=StatusResponse)
async def get_status(run_id: str):
    """Get processing status for a run."""
    run_id_str = str(run_id)
    
    if run_id_str not in run_store:
        raise HTTPException(status_code=404, detail="Run not found")
    
    run_data = run_store[run_id_str]
    state = run_data.get("state", {})
    
    # Convert UUIDs to strings for JSON serialization
    def serialize(obj):
        if isinstance(obj, uuid.UUID):
            return str(obj)
        if isinstance(obj, datetime):
            return obj.isoformat()
        if isinstance(obj, dict):
            return {k: serialize(v) for k, v in obj.items()}
        if isinstance(obj, list):
            return [serialize(v) for v in obj]
        return obj
    
    return StatusResponse(
        run_id=run_id,
        status=run_store[run_id_str].get("status", "unknown"),
        current_step=run_store[run_id_str].get("current_step", "unknown"),
        proposal=obj if (obj := run_store[run_id_str].get("proposal")) else None,
        approval=obj if (obj := run_store[run_id_str].get("approval")) else None,
        audit_log=run_store[run_id_str].get("audit_log", []),
        cost_spent_usd=run_store[run_id_str].get("cost_spent_usd", 0.0),
        cost_limit_usd=run_store[run_id_str].get("cost_limit_usd", 0.50),
    )


@router.get("/approval/{approval_id}", response_class=HTMLResponse)
async def approval_page(request: Request, approval_id: str):
    """Render approval page for human review."""
    # In production, would look up approval by ID
    # For demo, create mock proposal data
    proposal = {
        "proposal_id": str(uuid.uuid4()),
        "nfe_number": "123456",
        "nfe_value": 1500.00,
        "erp_match": True,
        "boleto": {"value": 1500.00, "due_date": "2026-01-15"},
        "cost_estimate_usd": 0.025,
    }
    
    return templates.TemplateResponse(
        "approval_page.html",
        {
            "request": request,
            "approval_id": approval_id,
            "proposal": proposal,
        }
    )


@router.post("/webhook/approval")
async def approval_webhook(callback: ApprovalCallback, request: Request):
    """
    Webhook callback for approval decision.
    
    Resumes the LangGraph execution with the approval decision.
    """
    # Verify HMAC signature
    signature = request.headers.get("X-Signature")
    if not verify_signature(callback.model_dump_json(), settings.webhook_secret, signature):
        raise HTTPException(status_code=401, detail="Invalid signature")
    
    approval_id = callback.approval_id
    
    # Update approval store
    if approval_id not in approval_store:
        raise HTTPException(status_code=404, detail="Approval not found")
    
    approval_store[approval_id] = {
        "status": callback.status,
        "decided_by": callback.decided_by,
        "rejection_reason": callback.rejection_reason,
        "decided_at": datetime.utcnow(),
    }
    
    # In production, would resume the graph execution
    # For now, just return success
    return {"status": "received", "approval_id": approval_id}


def verify_signature(payload: str, secret: str, signature: Optional[str]) -> bool:
    """Verify HMAC signature."""
    if not signature:
        return False
    
    expected = hmac.new(
        secret.encode(),
        payload.encode(),
        hashlib.sha256
    ).hexdigest()
    
    return hmac.compare_digest(signature, expected)


# Add to run store for demo
def store_run_result(run_id: str, result: dict):
    """Store run result for status queries."""
    run_store[str(run_id)] = {
        "status": "completed",
        "result": result,
        "completed_at": datetime.utcnow(),
    }