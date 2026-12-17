"""Tests for health check endpoints."""

import pytest
from fastapi.testclient import TestClient

from assistente.main import app

client = TestClient(app)


class TestHealth:
    """Test health check endpoints."""

    def test_health_check(self):
        """Test that /health returns 200."""
        response = client.get("/health")
        assert response.status_code == 200
        data = response.json()
        assert data["status"] == "healthy"
        assert data["service"] == "assistente-contas-pagar"

    def test_readiness_check(self):
        """Test that /ready returns 200."""
        response = client.get("/ready")
        assert response.status_code == 200
        data = response.json()
        assert data["status"] == "ready"
        assert data["graph_compiled"] is True
        assert data["mcp_running"] is True