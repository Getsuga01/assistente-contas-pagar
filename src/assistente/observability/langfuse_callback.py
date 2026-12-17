"""Langfuse observability integration for Assistente Contas a Pagar."""

import os
from typing import Optional, Dict, Any
from datetime import datetime
from langfuse import Langfuse
from langfuse.callback import CallbackHandler
from langchain_core.callbacks import BaseCallbackHandler
from langchain_core.outputs import LLMResult


class AssistenteLangfuseCallback(BaseCallbackHandler):
    """Custom Langfuse callback for tracking graph execution."""
    
    def __init__(
        self,
        public_key: Optional[str] = None,
        secret_key: Optional[str] = None,
        host: Optional[str] = None,
        session_id: Optional[str] = None,
        user_id: Optional[str] = None,
        metadata: Optional[Dict[str, Any]] = None
    ):
        self.langfuse = None
        self.session_id = session_id
        self.user_id = user_id
        self.metadata = metadata or {}
        self.current_trace = None
        self.current_generation = None
        
        # Initialize Langfuse if credentials provided
        if public_key and secret_key:
            try:
                self.langfuse = Langfuse(
                    public_key=public_key,
                    secret_key=secret_key,
                    host=host or os.getenv("LANGFUSE_HOST", "http://localhost:3000")
                )
            except Exception:
                # Fail silently if Langfuse not available
                self.langfuse = None
    
    def on_chain_start(
        self,
        serialized: Dict[str, Any],
        inputs: Dict[str, Any],
        **kwargs
    ) -> None:
        """Track chain/graph start."""
        if self.langfuse and self.session_id:
            self.current_trace = self.langfuse.trace(
                name=serialized.get("name", "assistente_workflow"),
                session_id=self.session_id,
                user_id=self.user_id,
                input=inputs,
                metadata=self.metadata
            )
    
    def on_chain_end(
        self,
        outputs: Dict[str, Any],
        **kwargs
    ) -> None:
        """Track chain/graph end."""
        if self.current_trace:
            self.current_trace.update(
                output=outputs,
                metadata={
                    **self.metadata,
                    "completed_at": datetime.utcnow().isoformat()
                }
            )
    
    def on_chain_error(
        self,
        error: Exception,
        **kwargs
    ) -> None:
        """Track chain/graph error."""
        if self.current_trace:
            self.current_trace.update(
                metadata={
                    **self.metadata,
                    "error": str(error),
                    "error_type": type(error).__name__,
                    "failed_at": datetime.utcnow().isoformat()
                }
            )
    
    def on_llm_start(
        self,
        serialized: Dict[str, Any],
        prompts: list,
        **kwargs
    ) -> None:
        """Track LLM call start."""
        if self.langfuse and self.current_trace:
            self.current_generation = self.current_trace.generation(
                name=serialized.get("name", "llm_call"),
                model=serialized.get("kwargs", {}).get("model_name", "unknown"),
                input={"prompts": prompts},
                metadata=self.metadata
            )
    
    def on_llm_end(
        self,
        response: LLMResult,
        **kwargs
    ) -> None:
        """Track LLM call end with token usage."""
        if self.current_generation:
            # Extract token usage
            token_usage = {}
            if hasattr(response, "llm_output") and response.llm_output:
                token_usage = response.llm_output.get("token_usage", {})
            
            self.current_generation.end(
                output=response.generations,
                usage={
                    "prompt_tokens": token_usage.get("prompt_tokens", 0),
                    "completion_tokens": token_usage.get("completion_tokens", 0),
                    "total_tokens": token_usage.get("total_tokens", 0)
                },
                metadata={
                    **self.metadata,
                    "completed_at": datetime.utcnow().isoformat()
                }
            )
    
    def on_llm_error(
        self,
        error: Exception,
        **kwargs
    ) -> None:
        """Track LLM call error."""
        if self.current_generation:
            self.current_generation.end(
                metadata={
                    **self.metadata,
                    "error": str(error),
                    "error_type": type(error).__name__,
                    "failed_at": datetime.utcnow().isoformat()
                }
            )


def create_langfuse_callback(
    session_id: str,
    user_id: Optional[str] = None,
    metadata: Optional[Dict[str, Any]] = None
) -> Optional[AssistenteLangfuseCallback]:
    """Create Langfuse callback from environment variables."""
    from assistente.config import get_settings
    settings = get_settings()
    
    if settings.langfuse_public_key and settings.langfuse_secret_key:
        return AssistenteLangfuseCallback(
            public_key=settings.langfuse_public_key,
            secret_key=settings.langfuse_secret_key,
            host=settings.langfuse_host,
            session_id=session_id,
            user_id=user_id,
            metadata=metadata
        )
    return None


def get_langfuse_client() -> Optional[Langfuse]:
    """Get Langfuse client for manual tracing."""
    from assistente.config import get_settings
    settings = get_settings()
    
    if settings.langfuse_public_key and settings.langfuse_secret_key:
        return Langfuse(
            public_key=settings.langfuse_public_key,
            secret_key=settings.langfuse_secret_key,
            host=settings.langfuse_host
        )
    return None