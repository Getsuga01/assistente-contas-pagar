"""Configuration settings for Assistente Contas a Pagar."""

from pydantic_settings import BaseSettings
from pydantic import Field
from typing import Optional
from functools import lru_cache


class Settings(BaseSettings):
    """Application settings loaded from environment variables."""

    # Application
    app_name: str = "assistente-contas-pagar"
    debug: bool = False
    host: str = "0.0.0.0"
    port: int = 8000

    # Database
    database_url: str = Field(
        default="postgresql+asyncpg://user:pass@localhost:5432/assistente",
        description="PostgreSQL connection URL"
    )

    # External Services
    notacerta_url: str = Field(
        default="http://localhost:8001",
        description="NotaCerta service URL"
    )
    ponte_url: str = Field(
        default="http://localhost:8002",
        description="Ponte ERP/CRM sync service URL"
    )

    # MCP Server
    mcp_host: str = "0.0.0.0"
    mcp_port: int = 3000

    # Langfuse Observability
    langfuse_public_key: Optional[str] = None
    langfuse_secret_key: Optional[str] = None
    langfuse_host: str = "http://localhost:3000"

    # Cost Control
    cost_limit_per_doc_usd: float = 0.50
    openai_api_key: Optional[str] = None

    # Security
    webhook_secret: str = Field(
        default="change-me-in-production",
        description="HMAC secret for webhook validation"
    )
    csrf_secret: str = Field(
        default="change-me-in-production",
        description="CSRF secret for approval forms"
    )

    # MCP Server
    mcp_transport: str = "stdio"

    class Config:
        env_file = ".env"
        env_file_encoding = "utf-8"
        case_sensitive = False


@lru_cache
def get_settings() -> Settings:
    """Get cached settings instance."""
    return Settings()