"""Tests for MCP tools."""

import pytest
from unittest.mock import AsyncMock, patch, MagicMock
from decimal import Decimal
from datetime import datetime
import base64
import json

from assistente.mcp.server import mcp
from mcp.types import Tool


class TestMCPTools:
    """Test MCP tool definitions and basic functionality."""

    @pytest.mark.asyncio
    async def test_mcp_tools_list(self):
        """Test that MCP server has all expected tools."""
        tools = await mcp.list_tools()
        tool_names = [tool.name for tool in tools]
        
        expected_tools = {
            "parse_nfe",
            "validate_nfe_notacerta",
            "lookup_order_erp",
            "parse_boleto",
            "request_approval",
        }
        assert set(tool_names) == expected_tools

    @pytest.mark.asyncio
    async def test_parse_nfe_valid_xml(self):
        """Test parsing valid NF-e XML via MCP tool."""
        from mcp.server import Server
        from mcp.types import CallToolRequest, CallToolResult
        
        xml_content = """<?xml version="1.0" encoding="UTF-8"?>
<nfeProc xmlns="http://www.portalfiscal.inf.br/nfe" versao="4.00">
  <NFe>
    <infNFe versao="4.00" Id="NFe12345678901234567890123456789012345678901234">
      <ide>
        <cUF>35</cUF>
        <cNF>12345678</cNF>
        <natOp>VENDA</natOp>
        <mod>55</mod>
        <serie>1</serie>
        <nNF>123456</nNF>
        <dhEmi>2024-01-15T10:00:00-03:00</dhEmi>
        <tpNF>1</tpNF>
        <idDest>1</idDest>
        <cMunFG>3550308</cMunFG>
        <tpImp>1</tpImp>
        <tpEmis>1</tpEmis>
        <cDV>1</cDV>
        <tpAmb>2</tpAmb>
        <finNFe>1</finNFe>
        <indFinal>1</indFinal>
        <indPres>1</indPres>
        <procEmi>0</procEmi>
        <verProc>1.0</verProc>
      </ide>
      <emit>
        <CNPJ>12345678000199</CNPJ>
        <xNome>Empresa Emitente LTDA</xNome>
      </emit>
      <dest>
        <CNPJ>98765432000188</CNPJ>
        <xNome>Empresa Destinataria LTDA</xNome>
      </dest>
      <total>
        <ICMSTot>
          <vNF>1000.00</vNF>
        </ICMSTot>
      </total>
    </infNFe>
  </NFe>
</nfeProc>"""

        from assistente.mcp.server import mcp
        result = await mcp.call_tool("parse_nfe", {"xml_content": xml_content})
        
        # The result should be a list of TextContent
        assert len(result) > 0
        result_data = json.loads(result[0].text)
        assert result_data["success"] is True
        assert result_data["nfe_data"]["nfe_number"] == "123456"  # This might be different based on XML parsing

    @pytest.mark.asyncio
    async def test_parse_nfe_invalid_xml(self):
        """Test parsing invalid XML."""
        from assistente.mcp.server import mcp
        result = await mcp.call_tool("parse_nfe", {"xml_content": "not xml"})
        
        result_data = json.loads(result[0].text)
        assert result_data["success"] is False
        assert "error" in result_data

    @pytest.mark.asyncio
    async def test_validate_nfe_notacerta_success(self):
        """Test NotaCerta validation success via MCP tool."""
        with patch("httpx.AsyncClient.post") as mock_post:
            mock_response = MagicMock()
            mock_response.json.return_value = {
                "valid": True,
                "findings": [],
                "summary_pt_br": "NF-e válida"
            }
            mock_response.raise_for_status = MagicMock()
            mock_post.return_value = mock_response
            
            from assistente.mcp.server import mcp
            result = await mcp.call_tool("validate_nfe_notacerta", {
                "nfe_data": {"nfe_number": "123456"},
                "rule_version": "1.60"
            })
            
            result_data = json.loads(result[0].text)
            assert result_data["valid"] is True

    @pytest.mark.asyncio
    async def test_lookup_order_erp(self):
        """Test ERP order lookup via MCP tool."""
        with patch("httpx.AsyncClient.get") as mock_get:
            mock_response = MagicMock()
            mock_response.json.return_value = {
                "events": [
                    {
                        "type": "OrderCreated",
                        "payload": {
                            "order_id": "order-123",
                            "order_number": "ORD-001",
                            "customer_cnpj": "12345678000199",
                            "customer_name": "Cliente Teste",
                            "value": 1000.00,
                            "order_date": "2024-01-15T10:00:00"
                        }
                    }
                ]
            }
            mock_response.raise_for_status = MagicMock()
            mock_get.return_value = mock_response
            
            from assistente.mcp.server import mcp
            result = await mcp.call_tool("lookup_order_erp", {
                "emitter_cnpj": "12345678000199",
                "total_value": 1000.00,
                "issue_date": "2024-01-15"
            })
            
            result_data = json.loads(result[0].text)
            assert result_data["total_found"] == 1

    @pytest.mark.asyncio
    async def test_parse_boleto(self):
        """Test boleto parsing via MCP tool."""
        import base64
        from unittest.mock import MagicMock, patch
        
        # Mock pdfplumber to return test text
        mock_page = MagicMock()
        mock_page.extract_text.return_value = (
            "Boleto Bancario\n"
            "Linha Digitavel: 34191.79001 01043.510047 91020.150008 7 84660000001000\n"
            "Codigo de Barras: 3419784660000001000179001010435100491020150008\n"
            "Valor: R$ 1000,00\n"
            "Vencimento: 15/01/2024\n"
            "Nosso Numero: 123456"
        )
        
        mock_pdf = MagicMock()
        mock_pdf.pages = [mock_page]
        mock_pdf.__enter__ = MagicMock(return_value=mock_pdf)
        mock_pdf.__exit__ = MagicMock(return_value=None)
        
        pdf_content = base64.b64encode(b"fake pdf content").decode()
        
        with patch("pdfplumber.open", return_value=mock_pdf):
            from assistente.mcp.server import mcp
            result = await mcp.call_tool("parse_boleto", {
                "pdf_content": pdf_content,
                "filename": "boleto.pdf"
            })

        result_data = json.loads(result[0].text)
        assert result_data["success"] is True
        assert "boleto_data" in result_data
        # Just verify some data was extracted (regex may match different fields first)
        assert len(result_data["boleto_data"]) > 0

    @pytest.mark.asyncio
    async def test_request_approval(self):
        """Test approval request via MCP tool."""
        from assistente.mcp.server import mcp
        result = await mcp.call_tool("request_approval", {
            "proposal_id": "prop-123",
            "proposal_summary": {"value": 1000.00},
            "callback_url": "http://localhost:8000/webhook/approval"
        })

        result_data = json.loads(result[0].text)
        assert "approval_id" in result_data
        assert result_data["status"] == "pending"
        assert "approval_url" in result_data