"""Main FastAPI application for Assistente Contas a Pagar."""

import asyncio
import uuid
from contextlib import asynccontextmanager
from typing import Optional

from fastapi import FastAPI, HTTPException, BackgroundTasks
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field
from uuid import UUID

from assistente.config import get_settings
from assistente.graph.builder import build_graph
from assistente.graph.state import AgentState, create_initial_state
from assistente.api.routes import router as api_router
from assistente.mcp.server import create_mcp_server


settings = get_settings()


class ProcessRequest(BaseModel):
    """Request to process an email with attachments."""
    email_raw: Optional[str] = None
    attachments: list[dict] = Field(default_factory=list)
    cost_limit_usd: float = 0.50


class ProcessResponse(BaseModel):
    """Response with run ID."""
    run_id: str
    status: str = "processing"
    message: str = "Processing started"


class StatusResponse(BaseModel):
    """Status of a processing run."""
    run_id: str
    status: str
    current_step: str
    proposal: Optional[dict] = None
    approval: Optional[dict] = None
    audit_log: list = []
    cost_spent_usd: float
    cost_limit_usd: float


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Application lifespan manager."""
    # Startup
    print(f"Starting {settings.app_name} on {settings.host}:{settings.port}")
    
    # Build LangGraph
    app.state.graph = build_graph()
    print("LangGraph compiled successfully")
    
    # Start MCP server
    mcp_server = create_mcp_server()
    app.state.mcp_server = mcp_server
    # Start MCP in background
    asyncio.create_task(mcp_server.run())
    print(f"MCP server started on port {settings.mcp_port}")
    
    yield
    
    # Shutdown
    print("Shutting down...")


app = FastAPI(
    title=settings.app_name,
    version="0.1.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Include API routes
app.include_router(api_router, prefix="/api/v1")


@app.get("/health")
async def health_check():
    """Health check endpoint."""
    return {
        "status": "healthy",
        "service": settings.app_name,
        "version": "0.1.0"
    }


@app.get("/ready")
async def readiness_check():
    """Readiness check endpoint."""
    return {
        "status": "ready",
        "graph_compiled": True,
        "mcp_running": True
    }


def main():
    """Entry point for console script."""
    import uvicorn
    uvicorn.run(
        "assistente.main:app",
        host=settings.host,
        port=settings.port,
        reload=settings.debug,
    )


if __name__ == "__main__":
    main()