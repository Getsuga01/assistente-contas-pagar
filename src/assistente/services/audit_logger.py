"""Audit logging service for Assistente Contas a Pagar."""

from typing import Dict, Any, List, Optional
from dataclasses import dataclass, field
from datetime import datetime
from uuid import uuid4
from threading import Lock


@dataclass
class AuditLogEntry:
    """Single audit log entry."""
    entry_id: str = field(default_factory=lambda: str(uuid4()))
    timestamp: datetime = field(default_factory=lambda: datetime.utcnow())
    step: str = ""
    input_data: Dict[str, Any] = field(default_factory=dict)
    output_data: Dict[str, Any] = field(default_factory=dict)
    cost_usd: float = 0.0
    duration_ms: int = 0
    metadata: Dict[str, Any] = field(default_factory=dict)
    run_id: str = ""


class AuditLogger:
    """Thread-safe audit logger for tracking agent execution steps."""
    
    def __init__(self, state: dict = None):
        self._entries: List[Dict[str, Any]] = []
        self._last_entry: Optional[Dict[str, Any]] = None
        self._lock = Lock()
        self._run_id = ""
        
        if state:
            # Restore existing audit log
            self._entries = state.get("audit_log", [])
            self._run_id = state.get("run_id", "")
    
    def set_run_id(self, run_id: str):
        self._run_id = str(run_id)
    
    def log_step(
        self,
        step: str,
        input_data: Dict[str, Any],
        output_data: Dict[str, Any],
        cost_usd: float,
        duration_ms: int,
        metadata: Dict[str, Any] = None
    ) -> Dict[str, Any]:
        """Log a step execution."""
        with self._lock:
            entry = {
                "entry_id": str(uuid4()),
                "timestamp": datetime.utcnow().isoformat(),
                "step": step,
                "input_data": input_data,
                "output_data": output_data,
                "cost_usd": cost_usd,
                "duration_ms": int(duration_ms),
                "metadata": metadata or {},
                "run_id": self._run_id,
            }
            
            self._entries.append(entry)
            self._last_entry = entry
            return entry
    
    def get_last_entry(self) -> Optional[Dict[str, Any]]:
        return self._last_entry
    
    def get_entries(self) -> List[Dict[str, Any]]:
        with self._lock:
            return self._entries.copy()
    
    def get_entries_for_step(self, step: str) -> List[Dict[str, Any]]:
        with self._lock:
            return [e for e in self._entries if e["step"] == step]
    
    def get_total_cost(self) -> float:
        return sum(e.get("cost_usd", 0) for e in self._entries)
    
    def get_total_duration_ms(self) -> int:
        return sum(e.get("duration_ms", 0) for e in self._entries)
    
    def get_summary(self) -> Dict[str, Any]:
        with self._lock:
            return {
                "total_entries": len(self._entries),
                "total_cost_usd": self.get_total_cost(),
                "total_duration_ms": self.get_total_duration_ms(),
                "steps": list(set(e["step"] for e in self._entries)),
                "run_id": self._run_id,
            }
    
    def get_entries_as_dict(self) -> List[Dict[str, Any]]:
        """Return entries in serializable format."""
        with self._lock:
            return self._entries.copy()
    
    def clear(self):
        """Clear all entries (for new run)."""
        with self._lock:
            self._entries = []
            self._last_entry = None
    
    def export_json(self) -> str:
        """Export audit log as JSON string."""
        import json
        with self._lock:
            return json.dumps(self._entries, indent=2, default=str)
    
    def to_state_format(self) -> List[Dict[str, Any]]:
        """Convert to format suitable for state storage."""
        with self._lock:
            return self._entries.copy()