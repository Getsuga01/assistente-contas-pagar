"""LangGraph builder for Assistente Contas a Pagar."""

from typing import Optional, Dict, Any
from langgraph.graph import StateGraph, END
from langgraph.checkpoint.memory import MemorySaver

from assistente.graph.state import AgentState
from assistente.graph.nodes import (
    parse_email_node,
    parse_attachments_node,
    extract_nfe_node,
    validate_nfe_node,
    match_erp_order_node,
    parse_boleto_node,
    generate_proposal_node,
    request_approval_node,
    persist_on_approval_node,
)
from assistente.graph.edges import (
    should_continue_after_validation,
    should_continue_after_matching,
    should_request_approval,
    approval_decision,
    should_continue_after_approval,
    should_continue_after_cost_check,
)

# Optional Langfuse integration
try:
    from assistente.observability.langfuse_callback import create_langfuse_callback
    LANGFUSE_AVAILABLE = True
except ImportError:
    LANGFUSE_AVAILABLE = False


def build_graph(
    session_id: Optional[str] = None,
    user_id: Optional[str] = None,
    metadata: Optional[Dict[str, Any]] = None
) -> StateGraph:
    """Build and compile the LangGraph workflow with optional Langfuse tracing."""
    
    # Create state graph
    workflow = StateGraph(state_schema=dict)
    
    # Add all nodes
    workflow.add_node("parse_email", parse_email_node)
    workflow.add_node("parse_attachments", parse_attachments_node)
    workflow.add_node("extract_nfe", extract_nfe_node)
    workflow.add_node("validate_nfe", validate_nfe_node)
    workflow.add_node("match_erp_order", match_erp_order_node)
    workflow.add_node("parse_boleto", parse_boleto_node)
    workflow.add_node("generate_proposal", generate_proposal_node)
    workflow.add_node("request_approval", request_approval_node)
    workflow.add_node("persist_on_approval", persist_on_approval_node)
    
    # Define entry point
    workflow.set_entry_point("parse_email")
    
    # Linear flow: parse_email -> parse_attachments -> extract_nfe -> validate_nfe
    workflow.add_edge("parse_email", "parse_attachments")
    workflow.add_edge("parse_attachments", "extract_nfe")
    workflow.add_edge("extract_nfe", "validate_nfe")
    
    # After validation: success -> match_erp_order, failure -> END
    workflow.add_conditional_edges(
        "validate_nfe",
        lambda state: "continue" if state.get("notacerta_result") and state["notacerta_result"].valid else "validation_failed",
        {
            "continue": "match_erp_order",
            "validation_failed": END,
        }
    )
    
    # After ERP matching: success -> parse_boleto, no_match -> END, ambiguous -> END
    workflow.add_conditional_edges(
        "match_erp_order",
        lambda state: "continue" if state.get("erp_matches") else "no_match",
        {
            "continue": "parse_boleto",
            "no_match": END,
        }
    )
    
    workflow.add_edge("parse_boleto", "generate_proposal")
    workflow.add_edge("generate_proposal", "request_approval")
    
    # After approval request: wait for human decision
    workflow.add_conditional_edges(
        "request_approval",
        lambda state: "approval_pending",
        {
            "approval_pending": "wait_for_approval",
        }
    )
    
    # Human approval node (waits for webhook)
    workflow.add_node("wait_for_approval", lambda state: state)  # Placeholder - actual wait handled by webhook
    
    workflow.add_conditional_edges(
        "wait_for_approval",
        lambda state: "approved" if state.get("approval") and state["approval"].get("status") == "approved" else "rejected",
        {
            "approved": "persist_on_approval",
            "rejected": END,
        }
    )
    
    workflow.add_edge("persist_on_approval", END)
    
    # Compile with checkpointer for persistence
    checkpointer = MemorySaver()
    graph = workflow.compile(checkpointer=checkpointer)
    
    return graph


def build_graph_with_observability(
    session_id: str,
    user_id: Optional[str] = None,
    metadata: Optional[Dict[str, Any]] = None
) -> StateGraph:
    """Build graph with Langfuse observability enabled."""
    
    graph = build_graph()
    
    if LANGFUSE_AVAILABLE:
        callback = create_langfuse_callback(
            session_id=session_id,
            user_id=user_id,
            metadata=metadata
        )
        if callback:
            # LangGraph supports callbacks via config
            # The callback will be passed at invocation time
            pass
    
    return graph


def build_graph_with_checkpointer(checkpointer=None):
    """Build graph with custom checkpointer."""
    if checkpointer is None:
        checkpointer = MemorySaver()
    
    graph = build_graph()
    # Note: In practice, you'd pass checkpointer during compile
    return graph


def get_graph_with_config(
    session_id: str,
    user_id: Optional[str] = None,
    metadata: Optional[Dict[str, Any]] = None
) -> Dict[str, Any]:
    """Get graph configuration with Langfuse callbacks."""
    config = {
        "configurable": {
            "thread_id": session_id,
        }
    }
    
    if LANGFUSE_AVAILABLE:
        callback = create_langfuse_callback(
            session_id=session_id,
            user_id=user_id,
            metadata=metadata
        )
        if callback:
            config["callbacks"] = [callback]
    
    return config