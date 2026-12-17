"""Tests for LangGraph graph compilation and routing."""

import pytest
from assistente.graph.builder import build_graph
from assistente.graph.state import NotaCertaValidation


class TestGraph:
    """Test LangGraph compilation and routing."""
    
    def test_graph_compiles(self):
        """Test that graph compiles without errors."""
        graph = build_graph()
        assert graph is not None
    
    def test_graph_has_all_nodes(self):
        """Test that all expected nodes exist."""
        graph = build_graph()
        nodes = graph.nodes
        expected_nodes = {
            "parse_email", "parse_attachments", "extract_nfe",
            "validate_nfe", "match_erp_order", "parse_boleto",
            "generate_proposal", "request_approval", "persist_on_approval",
            "wait_for_approval", "__start__"
        }
        assert set(nodes.keys()) == expected_nodes


class TestEdges:
    """Test conditional edge functions."""
    
    def test_should_continue_after_validation(self):
        from assistente.graph.edges import should_continue_after_validation
        from assistente.graph.state import NotaCertaValidation
        
        # Valid case
        state = {"notacerta_result": NotaCertaValidation(valid=True, findings=[], summary_pt_br="OK")}
        assert should_continue_after_validation(state) == "continue"
        
        # Invalid case
        state = {"notacerta_result": NotaCertaValidation(valid=False, findings=[{"error": "Error"}], summary_pt_br="Invalid")}
        assert should_continue_after_validation(state) == "validation_failed"
        
        # None case
        state = {"notacerta_result": None}
        assert should_continue_after_validation(state) == "validation_failed"
    
    def test_should_continue_after_matching(self):
        from assistente.graph.edges import should_continue_after_matching
        from assistente.graph.state import ERPOrderMatch
        
        # No matches
        state = {"erp_matches": []}
        assert should_continue_after_matching(state) == "no_match"
        
        # Single match
        state = {"erp_matches": [ERPOrderMatch(order_id="1", order_number="123", customer_cnpj="123", customer_name="Test", order_value=100, order_date="2024-01-01", match_score=0.9, match_type="exact")]}
        assert should_continue_after_matching(state) == "continue"
        
        # Multiple matches - exact
        state = {"erp_matches": [
            ERPOrderMatch(order_id="1", order_number="1", customer_cnpj="1", customer_name="A", order_value=100, order_date="2024-01-01", match_score=0.9, match_type="exact"),
            ERPOrderMatch(order_id="2", order_number="2", customer_cnpj="1", customer_name="B", order_value=100, order_date="2024-01-01", match_score=0.5, match_type="fuzzy")
        ]}
        assert should_continue_after_matching(state) == "continue"
        
        # Ambiguous - two high-scoring matches
        state = {"erp_matches": [
            ERPOrderMatch(order_id="1", order_number="1", customer_cnpj="1", customer_name="A", order_value=100, order_date="2024-01-01", match_score=0.85, match_type="fuzzy"),
            ERPOrderMatch(order_id="2", order_number="2", customer_cnpj="1", customer_name="B", order_value=100, order_date="2024-01-01", match_score=0.82, match_type="fuzzy")
        ]}
        assert should_continue_after_matching(state) == "ambiguous"
    
    def test_should_request_approval(self):
        from assistente.graph.edges import should_request_approval
        
        # Under limit
        state = {"cost_spent_usd": 0.10, "cost_limit_usd": 0.50}
        assert should_request_approval(state) == "request_approval"
        
        # Over limit
        state = {"cost_spent_usd": 0.60, "cost_limit_usd": 0.50}
        assert should_request_approval(state) == "cost_exceeded"
    
    def test_approval_decision(self):
        from assistente.graph.edges import approval_decision
        
        # Approved
        state = {"approval": {"status": "approved"}}
        assert approval_decision(state) == "approved"
        
        # Rejected
        state = {"approval": {"status": "rejected"}}
        assert approval_decision(state) == "rejected"
        
        # Pending
        state = {"approval": {"status": "pending"}}
        assert approval_decision(state) == "rejected"
        
        # None
        state = {"approval": None}
        assert approval_decision(state) == "rejected"
    
    def test_should_continue_after_approval(self):
        from assistente.graph.edges import should_continue_after_approval
        
        # Approved
        state = {"approval": {"status": "approved"}}
        assert should_continue_after_approval(state) == "persist"
        
        # Rejected
        state = {"approval": {"status": "rejected"}}
        assert should_continue_after_approval(state) == "end"
        
        # Pending
        state = {"approval": {"status": "pending"}}
        assert should_continue_after_approval(state) == "end"
        
        # None
        state = {"approval": None}
        assert should_continue_after_approval(state) == "end"