"""Approval webhook handler for Assistente Contas a Pagar."""

import hmac
import hashlib
import json
from typing import Optional
from datetime import datetime
from uuid import UUID
from fastapi import APIRouter, Request, HTTPException, Header
from pydantic import BaseModel, Field

from assistente.config import get_settings

settings = get_settings()
router = APIRouter(prefix="/webhook", tags=["webhooks"])


class ApprovalCallback(BaseModel):
    """Approval webhook callback payload."""
    approval_id: str
    status: str  # "approved" or "rejected"
    decided_by: Optional[str] = None
    rejection_reason: Optional[str] = None


# In-memory storage for demo (replace with Redis/DB in production)
approval_store: dict = {}


def verify_signature(payload: str, secret: str, signature: str) -> bool:
    """Verify HMAC-SHA256 signature."""
    if not signature:
        return False
    
    expected = hmac.new(
        secret.encode('utf-8'),
        payload.encode('utf-8'),
        hashlib.sha256
    ).hexdigest()
    
    return hmac.compare_digest(signature, expected)


@router.post("/approval")
async def approval_webhook(
    callback: Request,
    x_signature: Optional[str] = Header(None)
):
    """
    Webhook callback for approval decisions.
    
    Validates HMAC signature and updates approval status.
    """
    # Read raw body for signature verification
    body = await request.body()
    payload = body.decode('utf-8')
    
    # Verify signature
    if not verify_signature(payload, settings.webhook_secret, x_signature or ""):
        raise HTTPException(status_code=401, detail="Invalid signature")
    
    # Parse callback
    try:
        callback_data = json.loads(payload)
        callback_obj = ApprovalCallback(**callback_data)
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"Invalid payload: {str(e)}")
    
    approval_id = callback_obj.approval_id
    
    # Update approval store
    if approval_id not in approval_store:
        raise HTTPException(status_code=404, detail="Approval not found")
    
    approval_store[approval_id] = {
        "status": callback_obj.status,
        "decided_by": callback_obj.decided_by,
        "rejection_reason": callback_obj.rejection_reason,
        "decided_at": datetime.utcnow().isoformat(),
    }
    
    # In production, would resume the LangGraph execution here
    # using the checkpointer's resume capability
    
    return {
        "status": "received",
        "approval_id": approval_id,
        "processed_at": datetime.utcnow().isoformat()
    }


@router.get("/approval/{approval_id}")
async def get_approval_status(approval_id: str):
    """Get approval status."""
    if approval_id not in approval_store:
        raise HTTPException(status_code=404, detail="Approval not found")
    
    return approval_store[approval_id]


# In-memory storage for demo (replace with Redis/DB in production)
approval_store: dict = {}