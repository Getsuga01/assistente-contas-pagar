"""LangGraph nodes for Assistente Contas a Pagar."""

import asyncio
import uuid
from datetime import datetime, timezone
from typing import Dict, Any, List, Optional
from decimal import Decimal

from langchain_core.runnables import RunnableConfig

from assistente.graph.state import AgentState, AgentState
from assistente.config import get_settings
from assistente.services.cost_tracker import CostTracker
from assistente.services.audit_logger import AuditLogger
from assistente.mcp.server import (
    parse_nfe, validate_nfe_notacerta, 
    lookup_order_erp, parse_boleto, request_approval
)


settings = get_settings()


async def parse_email_node(state: AgentState, config: RunnableConfig) -> Dict[str, Any]:
    """Parse raw email to extract metadata and attachments."""
    audit = AuditLogger(state)
    cost_tracker = CostTracker(state)
    
    start_time = datetime.now(timezone.utc)
    email_raw = state.get("email_raw", "")
    attachments = state.get("attachments", [])
    
    # Parse email metadata
    sender = None
    subject = None
    body = ""
    
    if email_raw:
        lines = email_raw.split('\n')
        for line in lines:
            if line.startswith("From:"):
                sender = line[5:].strip()
            elif line.startswith("Subject:"):
                subject = line[8:].strip()
            elif line.strip() == "":
                break
        body = email_raw
    
    cost = cost_tracker.add_cost("parse_email", tokens=100, cost_usd=0.001)
    duration_ms = int((datetime.now(timezone.utc) - start_time).total_seconds() * 1000)
    
    audit.log_step(
        step="parse_email",
        input_data={"email_length": len(email_raw), "attachment_count": len(attachments)},
        output_data={"sender": sender, "subject": subject, "attachment_count": len(attachments)},
        cost=cost,
        duration_ms=duration_ms
    )
    
    return {
        "email_sender": sender,
        "email_subject": subject,
        "email_body": body,
        "cost_spent_usd": state["cost_spent_usd"] + cost,
        "audit_log": state["audit_log"] + [audit.get_last_entry()],
        "current_step": "parse_email",
    }


async def parse_attachments_node(state: AgentState, config: RunnableConfig) -> Dict[str, Any]:
    """Parse attachments to identify NF-e XML and boleto PDF."""
    audit = AuditLogger(state)
    cost_tracker = CostTracker(state)
    
    start_time = datetime.now(timezone.utc)
    attachments = state.get("attachments", [])
    nfe_xml = None
    boleto_pdf = None
    
    for att in attachments:
        filename = att.get("filename", "").lower()
        content = att.get("content", "")
        
        if filename.endswith(".xml") and "nfe" in filename:
            nfe_xml = content
        elif filename.endswith(".pdf") and ("boleto" in filename or "cobranca" in filename):
            boleto_pdf = content
    
    cost = cost_tracker.add_cost("parse_attachments", tokens=50, cost_usd=0.0005)
    duration_ms = int((datetime.now(timezone.utc) - start_time).total_seconds() * 1000)
    
    audit.log_step(
        step="parse_attachments",
        input_data={"attachment_count": len(attachments)},
        output_data={"has_nfe": bool(nfe_xml), "has_boleto": bool(boleto_pdf)},
        cost=cost,
        duration_ms=duration_ms
    )
    
    return {
        "nfe_xml": nfe_xml,
        "boleto_pdf": boleto_pdf,
        "cost_spent_usd": state["cost_spent_usd"] + cost,
        "audit_log": state["audit_log"] + [audit.get_last_entry()],
        "current_step": "parse_attachments",
    }


async def extract_nfe_node(state: AgentState, config: RunnableConfig) -> Dict[str, Any]:
    """Extract structured data from NF-e XML using MCP tool."""
    audit = AuditLogger(state)
    cost_tracker = CostTracker(state)
    
    start_time = datetime.now(timezone.utc)
    nfe_xml = state.get("nfe_xml", "")
    
    if not nfe_xml:
        return {
            "error": "No NF-e XML found",
            "should_continue": False,
            "current_step": "extract_nfe",
        }
    
    result = await parse_nfe({"xml_content": state["nfe_xml"]})
    
    if not result.success:
        return {
            "error": f"NF-e parsing failed: {result.error}",
            "should_continue": False,
            "current_step": "extract_nfe",
        }
    
    from assistente.graph.state import NFEData
    nfe_data = NFEData(**result.nfe_data)
    
    cost = cost_tracker.add_cost("extract_nfe", tokens=200, cost_usd=0.002)
    duration_ms = int((datetime.now(timezone.utc) - start_time).total_seconds() * 1000)
    
    audit.log_step(
        step="extract_nfe",
        input_data={"xml_length": len(state["nfe_xml"])},
        output_data={"nfe_number": nfe_data.nfe_number, "total_value": float(nfe_data.total_value)},
        cost=cost,
        duration_ms=duration_ms
    )
    
    return {
        "nfe_data": nfe_data,
        "cost_spent_usd": state["cost_spent_usd"] + cost,
        "audit_log": state["audit_log"] + [audit.get_last_entry()],
        "current_step": "extract_nfe",
    }


async def validate_nfe_node(state: AgentState, config: RunnableConfig) -> Dict[str, Any]:
    """Validate NF-e using NotaCerta service via MCP."""
    audit = AuditLogger(state)
    cost_tracker = CostTracker(state)
    
    start_time = datetime.now(timezone.utc)
    nfe_data = state.get("nfe_data")
    
    if not nfe_data:
        return {
            "error": "No NF-e data to validate",
            "should_continue": False,
            "current_step": "validate_nfe",
        }
    
    # Convert NFEData to dict for MCP
    nfe_dict = nfe_data.model_dump()
    result = await validate_nfe_notacerta({
        "nfe_data": nfe_dict,
        "rule_version": "1.60"
    })
    
    from assistente.graph.state import NotaCertaValidation
    validation = NotaCertaValidation(**result.model_dump())
    
    cost = cost_tracker.add_cost("validate_nfe", tokens=500, cost_usd=0.01)
    duration_ms = int((datetime.now(timezone.utc) - start_time).total_seconds() * 1000)
    
    audit.log_step(
        step="validate_nfe",
        input_data={"nfe_number": nfe_dict.get("nfe_number")},
        output_data={
            "valid": validation.valid,
            "findings_count": len(validation.findings),
            "summary": validation.summary_pt_br
        },
        cost=cost,
        duration_ms=duration_ms
    )
    
    should_continue = validation.valid
    if not should_continue:
        # Log validation failure
        audit.log_step(
            step="validation_failed",
            input_data={"findings": validation.findings},
            output_data={},
            cost=0,
            duration_ms=0
        )
    
    return {
        "notacerta_result": validation,
        "cost_spent_usd": state["cost_spent_usd"] + cost,
        "audit_log": state["audit_log"] + [audit.get_last_entry()],
        "should_continue": should_continue,
        "current_step": "validate_nfe",
    }


async def match_erp_order_node(state: AgentState, config: RunnableConfig) -> Dict[str, Any]:
    """Match NF-e data against ERP orders via Ponte service."""
    audit = AuditLogger(state)
    cost_tracker = CostTracker(state)
    
    start_time = datetime.now(timezone.utc)
    nfe_data = state.get("nfe_data")
    
    if not nfe_data:
        return {
            "error": "No NF-e data for matching",
            "should_continue": False,
            "current_step": "match_erp_order",
        }
    
    result = await lookup_order_erp({
        "emitter_cnpj": nfe_data.emitter_cnpj,
        "recipient_cnpj": nfe_data.recipient_cnpj,
        "total_value": Decimal(str(nfe_data.total_value)),
        "issue_date": nfe_data.issue_date,
        "tolerance_days": 2
    })
    
    from assistente.graph.state import ERPOrderMatch
    matches = [ERPOrderMatch(**m) for m in result.matches]
    best_match = ERPOrderMatch(**result.best_match) if result.best_match else None
    
    cost = cost_tracker.add_cost("match_erp_order", tokens=300, cost_usd=0.005)
    duration_ms = int((datetime.now(timezone.utc) - start_time).total_seconds() * 1000)
    
    audit.log_step(
        step="match_erp_order",
        input_data={
            "emitter_cnpj": nfe_data.emitter_cnpj,
            "total_value": float(nfe_data.total_value)
        },
        output_data={
            "matches_found": len(matches),
            "best_match_score": best_match.match_score if best_match else 0
        },
        cost=cost,
        duration_ms=duration_ms
    )
    
    # Determine if we should continue
    should_continue = len(matches) > 0
    
    return {
        "erp_matches": matches,
        "best_erp_match": best_match,
        "should_continue": should_continue,
        "cost_spent_usd": state["cost_spent_usd"] + cost,
        "audit_log": state["audit_log"] + [audit.get_last_entry()],
        "current_step": "match_erp_order",
    }


async def parse_boleto_node(state: AgentState, config: RunnableConfig) -> Dict[str, Any]:
    """Parse boleto PDF if available."""
    audit = AuditLogger(state)
    cost_tracker = CostTracker(state)
    
    start_time = datetime.now(timezone.utc)
    boleto_pdf = state.get("boleto_pdf")
    
    if not boleto_pdf:
        return {
            "boleto_data": None,
            "cost_spent_usd": state["cost_spent_usd"],
            "audit_log": state["audit_log"] + [audit.get_last_entry()],
            "current_step": "parse_boleto",
        }
    
    # In real implementation, would call MCP parse_boleto
    # For now, return mock data
    from assistente.graph.state import BoletoData
    boleto_data = BoletoData(
        value=Decimal("1000.00"),
        due_date=datetime.now(timezone.utc),
    )
    
    cost = cost_tracker.add_cost("parse_boleto", tokens=150, cost_usd=0.001)
    duration_ms = int((datetime.now(timezone.utc) - start_time).total_seconds() * 1000)
    
    audit.log_step(
        step="parse_boleto",
        input_data={"has_boleto": True},
        output_data={"value": 1000.00},
        cost=cost,
        duration_ms=duration_ms
    )
    
    return {
        "boleto_data": boleto_data,
        "cost_spent_usd": state["cost_spent_usd"] + cost,
        "audit_log": state["audit_log"] + [audit.get_last_entry()],
        "current_step": "parse_boleto",
    }


async def generate_proposal_node(state: AgentState, config: RunnableConfig) -> Dict[str, Any]:
    """Generate payment proposal for human approval."""
    audit = AuditLogger(state)
    cost_tracker = CostTracker(state)
    
    start_time = datetime.now(timezone.utc)
    nfe_data = state.get("nfe_data")
    best_match = state.get("best_erp_match")
    boleto_data = state.get("boleto_data")
    
    if not nfe_data:
        return {"error": "No NF-e data for proposal"}
    
    from assistente.graph.state import PaymentProposal, ERPOrderMatch, BoletoData
    
    erp_match = state.get("best_erp_match")
    if isinstance(erp_match, dict):
        erp_match = ERPOrderMatch(**erp_match)
    
    boleto = state.get("boleto_data")
    if isinstance(boleto, dict):
        boleto = BoletoData(**boleto)
    
    proposal = PaymentProposal(
        nfe_data=nfe_data,
        boleto_data=boleto,
        erp_match=erp_match,
        suggested_account="Conta Corrente - Pagamentos",
        cost_estimate_usd=0.025,
    )
    
    cost = cost_tracker.add_cost("generate_proposal", tokens=300, cost_usd=0.003)
    duration_ms = int((datetime.now(timezone.utc) - start_time).total_seconds() * 1000)
    
    audit.log_step(
        step="generate_proposal",
        input_data={
            "nfe_number": nfe_data.nfe_number if nfe_data else None,
            "has_erp_match": bool(erp_match),
            "has_boleto": bool(boleto)
        },
        output_data={"proposal_id": str(proposal.proposal_id)},
        cost=cost,
        duration_ms=duration_ms
    )
    
    return {
        "proposal": proposal,
        "cost_spent_usd": state["cost_spent_usd"] + cost,
        "audit_log": state["audit_log"] + [audit.get_last_entry()],
        "current_step": "generate_proposal",
    }


async def request_approval_node(state: AgentState, config: RunnableConfig) -> Dict[str, Any]:
    """Request human approval for the payment proposal."""
    audit = AuditLogger(state)
    cost_tracker = CostTracker(state)
    
    start_time = datetime.now(timezone.utc)
    proposal = state.get("proposal")
    
    if not proposal:
        return {"error": "No proposal to approve"}
    
    proposal_dict = proposal.model_dump() if hasattr(proposal, 'model_dump') else proposal
    
    # Request approval via MCP
    result = await request_approval({
        "proposal_id": str(proposal.get("proposal_id") if isinstance(proposal, dict) else proposal.proposal_id),
        "proposal_summary": {
            "nfe_number": state["nfe_data"].nfe_number if state.get("nfe_data") else None,
            "value": float(state["nfe_data"].total_value) if state.get("nfe_data") else 0,
            "erp_match": bool(state.get("best_erp_match")),
        },
        "callback_url": f"http://localhost:8000/api/v1/webhook/approval"
    })
    
    from assistente.graph.state import ApprovalStatus
    approval = ApprovalStatus(
        approval_id=uuid4(),
        status="pending",
    )
    
    cost = cost_tracker.add_cost("request_approval", tokens=100, cost_usd=0.001)
    duration_ms = int((datetime.now(timezone.utc) - start_time).total_seconds() * 1000)
    
    audit.log_step(
        step="request_approval",
        input_data={"proposal_id": str(proposal.proposal_id)},
        output_data={"approval_id": str(approval.approval_id), "approval_url": result.approval_url},
        cost=cost,
        duration_ms=duration_ms
    )
    
    return {
        "approval": approval,
        "cost_spent_usd": state["cost_spent_usd"] + cost,
        "audit_log": state["audit_log"] + [audit.get_last_entry()],
        "current_step": "request_approval",
    }


async def persist_on_approval_node(state: AgentState, config: RunnableConfig) -> Dict[str, Any]:
    """Persist payment proposal after human approval."""
    audit = AuditLogger(state)
    cost_tracker = CostTracker(state)
    
    start_time = datetime.now(timezone.utc)
    approval = state.get("approval")
    proposal = state.get("proposal")
    
    if not approval or approval.get("status") != "approved":
        return {
            "error": "Proposal not approved",
            "should_continue": False,
        }
    
    # In real implementation, would persist to database
    # For now, just log the persistence
    audit.log_step(
        step="persist_payment",
        input_data={"approval_id": str(state.get("approval", {}).get("approval_id"))},
        output_data={"status": "persisted", "message": "Payment proposal persisted successfully"},
        cost=0,
        duration_ms=0
    )
    
    return {
        "persisted": True,
        "should_continue": True,
        "current_step": "persist_on_approval",
    }