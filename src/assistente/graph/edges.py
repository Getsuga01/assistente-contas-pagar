"""LangGraph conditional edges for Assistente Contas a Pagar."""

from typing import Literal
from assistente.graph.state import AgentState


def should_continue_after_validation(state: AgentState) -> Literal["continue", "validation_failed"]:
    """Route after NF-e validation."""
    notacerta_result = state.get("notacerta_result")
    if notacerta_result and notacerta_result.valid:
        return "continue"
    return "validation_failed"


def should_continue_after_matching(state: AgentState) -> Literal["continue", "no_match", "ambiguous"]:
    """Route after ERP order matching."""
    erp_matches = state.get("erp_matches", [])
    if not erp_matches:
        return "no_match"
    if len(state.get("erp_matches", [])) > 1:
        # Check if there's a clear best match
        matches = state.get("erp_matches", [])
        if len(matches) > 1:
            best = max(matches, key=lambda m: m.match_score)
            second_best = max([m for m in matches if m != best], key=lambda m: m.match_score, default=None)
            if second_best and best.match_score - second_best.match_score < 0.1:
                return "ambiguous"
    return "continue"


def should_request_approval(state: AgentState) -> Literal["request_approval", "cost_exceeded"]:
    """Check if we should request approval or cost limit exceeded."""
    cost_spent = state.get("cost_spent_usd", 0)
    cost_limit = state.get("cost_limit_usd", 0.50)
    
    if state.get("cost_spent_usd", 0) >= state.get("cost_limit_usd", 0.50):
        return "cost_exceeded"
    return "request_approval"


def approval_decision(state: AgentState) -> Literal["approved", "rejected"]:
    """Route based on human approval decision."""
    approval = state.get("approval")
    if not approval:
        return "rejected"
    
    status = approval.get("status") if isinstance(approval, dict) else getattr(approval, "status", "pending")
    if status == "approved":
        return "approved"
    return "rejected"


def should_continue_after_approval(state: AgentState) -> Literal["persist", "end"]:
    """Route after approval decision."""
    approval = state.get("approval")
    if not approval:
        return "end"
    
    status = approval.get("status") if isinstance(approval, dict) else getattr(approval, "status", "pending")
    if status == "approved":
        return "persist"
    return "end"


def should_continue_after_cost_check(state: AgentState) -> Literal["continue", "cost_exceeded"]:
    """Check if cost limit allows continuation."""
    cost_spent = state.get("cost_spent_usd", 0)
    cost_limit = state.get("cost_limit_usd", 0.50)
    
    if cost_spent >= cost_limit:
        return "cost_exceeded"
    return "continue"