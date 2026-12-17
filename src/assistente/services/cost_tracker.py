"""Cost tracking service for Assistente Contas a Pagar."""

from typing import Dict, Any, Optional
from dataclasses import dataclass, field
from datetime import datetime
from threading import Lock


@dataclass
class CostRecord:
    operation: str
    tokens_used: int
    cost_usd: float
    timestamp: datetime = field(default_factory=lambda: datetime.utcnow())
    metadata: Dict[str, Any] = field(default_factory=dict)


class CostTracker:
    """Tracks costs and token usage across the agent execution."""
    
    # Cost estimates per operation (USD per operation)
    DEFAULT_COSTS = {
        "parse_email": 0.001,
        "parse_attachments": 0.0005,
        "extract_nfe": 0.002,
        "validate_nfe": 0.01,
        "match_erp_order": 0.005,
        "parse_boleto": 0.001,
        "validate_nfe": 0.01,
        "generate_proposal": 0.003,
        "request_approval": 0.001,
        "persist_on_approval": 0.0005,
    }
    
    # Token estimates per operation
    TOKEN_ESTIMATES = {
        "parse_email": 100,
        "parse_attachments": 50,
        "extract_nfe": 200,
        "validate_nfe": 500,
        "match_erp_order": 300,
        "parse_boleto": 150,
        "generate_proposal": 300,
        "request_approval": 100,
        "persist_on_approval": 50,
    }
    
    def __init__(self, state: dict = None):
        self._records = []
        self._total_cost = 0.0
        self._total_tokens = 0
        self._lock = Lock()
        
        if state:
            self._total_cost = state.get("cost_spent_usd", 0.0)
            self._total_tokens = state.get("total_tokens", 0)
    
    def add_cost(
        self, 
        operation: str, 
        tokens: Optional[int] = None, 
        cost_usd: Optional[float] = None,
        metadata: Dict[str, Any] = None
    ) -> float:
        """Add a cost record and return the cost added."""
        with self._lock:
            # Use defaults if not provided
            tokens = tokens or self.TOKEN_ESTIMATES.get(operation, 100)
            cost = cost_usd or self.DEFAULT_COSTS.get(operation, 0.001)
            
            record = CostRecord(
                operation=operation,
                tokens_used=tokens,
                cost_usd=cost,
                metadata=metadata or {}
            )
            
            self._records.append(record)
            self._total_cost += cost
            self._total_tokens += tokens
            
            return cost
    
    def get_total_cost(self) -> float:
        return self._total_cost
    
    def get_total_tokens(self) -> int:
        return self._total_tokens
    
    def get_records(self) -> list:
        return self._records.copy()
    
    def check_limit(self, limit: float) -> bool:
        """Check if cost limit has been exceeded."""
        return self._total_cost >= limit
    
    def get_remaining_budget(self, limit: float) -> float:
        return max(0, limit - self._total_cost)
    
    def get_summary(self) -> dict:
        return {
            "total_cost_usd": self._total_cost,
            "total_tokens": self._total_tokens,
            "operations_count": len(self._records),
            "by_operation": self._get_costs_by_operation()
        }
    
    def _get_costs_by_operation(self) -> dict:
        result = {}
        for record in self._records:
            if record.operation not in result:
                result[record.operation] = {"cost": 0.0, "tokens": 0, "count": 0}
            result[record.operation]["cost"] += record.cost_usd
            result[record.operation]["tokens"] += record.tokens_used
            result[record.operation]["count"] += 1
        return result
    
    def reset(self):
        """Reset tracker for new run."""
        with self._lock:
            self._records = []
            self._total_cost = 0.0
            self._total_tokens = 0