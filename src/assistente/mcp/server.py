"""MCP Server for Assistente Contas a Pagar tools."""

from typing import Optional, List, Dict, Any
from datetime import datetime, timezone
from decimal import Decimal
from uuid import uuid4
from pydantic import BaseModel, Field
from mcp.server import Server
from mcp.types import TextContent, Tool, CallToolResult
import json

from assistente.config import get_settings
from assistente.graph.state import (
    NFEData, BoletoData, ERPOrderMatch, 
    NotaCertaValidation
)

settings = get_settings()


# Input/Output models for MCP tools

class ParseNFEInput(BaseModel):
    xml_content: str = Field(..., description="Raw NF-e XML content")


class ParseNFEOutput(BaseModel):
    nfe_data: dict
    success: bool
    error: Optional[str] = None


class ValidateNFEInput(BaseModel):
    nfe_data: dict
    rule_version: str = "1.60"


class ValidateNFEOutput(BaseModel):
    valid: bool
    findings: List[dict]
    summary_pt_br: str
    validated_at: str


class LookupERPInput(BaseModel):
    emitter_cnpj: str
    recipient_cnpj: Optional[str] = None
    total_value: Decimal
    issue_date: str
    tolerance_days: int = 2


class ERPOrderMatchOutput(BaseModel):
    order_id: str
    order_number: str
    customer_cnpj: str
    customer_name: str
    order_value: Decimal
    order_date: str
    match_score: float
    match_type: str


class LookupERPOutput(BaseModel):
    matches: List[ERPOrderMatchOutput]
    best_match: Optional[ERPOrderMatchOutput] = None
    total_found: int


class ParseBoletoInput(BaseModel):
    pdf_content: str = Field(..., description="Base64 encoded PDF content")
    filename: str = "boleto.pdf"


class ParseBoletoOutput(BaseModel):
    boleto_data: dict
    success: bool
    error: Optional[str] = None


class ApprovalInput(BaseModel):
    proposal_id: str
    proposal_summary: dict
    callback_url: str


class ApprovalOutput(BaseModel):
    approval_id: str
    status: str = "pending"
    approval_url: str


# Tool handler functions

async def _parse_nfe_impl(input_data: dict) -> dict:
    """Parse NF-e XML and extract structured data."""
    from lxml import etree
    import re
    from decimal import Decimal
    from typing import Optional, List
    
    try:
        xml_content = input_data.get("xml_content", "")
        root = etree.fromstring(xml_content.encode('utf-8'))
        
        ns = {'nfe': 'http://www.portalfiscal.inf.br/nfe'}
        
        def find_text(xpath: str) -> Optional[str]:
            elem = root.find(xpath, namespaces=ns)
            return elem.text if elem is not None else None
        
        def find_text_ns(xpath: str, ns_prefix: str = 'nfe') -> Optional[str]:
            elem = root.find(xpath, namespaces={ns_prefix: ns[ns_prefix]})
            return elem.text if elem is not None else None
        
        nfe_number = find_text_ns('.//nfe:nNF')
        series = find_text_ns('.//nfe:serie')
        issue_date_str = find_text_ns('.//nfe:dhEmi')
        
        emitter_cnpj = find_text_ns('.//nfe:emit/nfe:CNPJ')
        emitter_name = find_text_ns('.//nfe:emit/nfe:xNome')
        
        recipient_cnpj = find_text_ns('.//nfe:dest/nfe:CNPJ')
        if not recipient_cnpj:
            recipient_cnpj = find_text_ns('.//nfe:dest/nfe:CPF')
        recipient_name = find_text_ns('.//nfe:dest/nfe:xNome')
        
        total_value_str = find_text_ns('.//nfe:total/nfe:ICMSTot/nfe:vNF')
        total_value = Decimal(total_value_str) if total_value_str else Decimal('0')
        
        items = []
        for det in root.findall('.//nfe:det', namespaces=ns):
            item = {}
            prod = det.find('nfe:prod', namespaces=ns)
            if prod is not None:
                item['codigo'] = prod.findtext('nfe:cProd', namespaces=ns)
                item['descricao'] = prod.findtext('nfe:xProd', namespaces=ns)
                item['quantidade'] = prod.findtext('nfe:qCom', namespaces=ns)
                item['valor_unitario'] = prod.findtext('nfe:vUnCom', namespaces=ns)
                item['valor_total'] = prod.findtext('nfe:vProd', namespaces=ns)
            items.append(item)
        
        payment_method = None
        pag = root.find('.//nfe:pag/nfe:detPag/nfe:tPag', namespaces=ns)
        if pag is not None:
            payment_method = pag.text
        
        return {
            "nfe_data": {
                "nfe_number": nfe_number,
                "series": series,
                "issue_date": issue_date_str,
                "emitter_cnpj": emitter_cnpj,
                "emitter_name": emitter_name,
                "recipient_cnpj": recipient_cnpj,
                "recipient_name": recipient_name,
                "total_value": float(total_value),
                "items": items,
                "payment_method": payment_method,
                "raw_xml": input_data.get("xml_content") if isinstance(input_data, dict) else None,
            },
            "success": True,
            "error": None
        }
    except Exception as e:
        return {
            "nfe_data": {},
            "success": False,
            "error": str(e)
        }


async def _validate_nfe_notacerta_impl(input_data: dict) -> dict:
    """Validate NF-e using NotaCerta service."""
    import httpx
    
    try:
        settings = get_settings()
        async with httpx.AsyncClient(timeout=30.0) as client:
            response = await client.post(
                f"{settings.notacerta_url}/validate",
                json={
                    "nfe_data": input_data.get("nfe_data", {}),
                    "rule_version": input_data.get("rule_version", "1.60")
                }
            )
            response.raise_for_status()
            data = response.json()
            
            return {
                "valid": data.get("valid", False),
                "findings": data.get("findings", []),
                "summary_pt_br": data.get("summary_pt_br", ""),
                "validated_at": datetime.now(timezone.utc).isoformat()
            }
    except Exception as e:
        return {
            "valid": False,
            "findings": [{"error": f"Validation error: {str(e)}"}],
            "summary_pt_br": f"Erro na validação: {str(e)}",
            "validated_at": datetime.now(timezone.utc).isoformat()
        }


async def _lookup_order_erp_impl(input_data: dict) -> dict:
    """Look up matching orders in ERP (Ponte service)."""
    import httpx
    from decimal import Decimal
    
    try:
        settings = get_settings()
        async with httpx.AsyncClient(timeout=30.0) as client:
            response = await client.get(
                f"{settings.ponte_url}/api/sync-events",
                params={
                    "cnpj": input_data.get("emitter_cnpj"),
                    "value": str(input_data.get("total_value")),
                    "date": input_data.get("issue_date"),
                    "tolerance_days": input_data.get("tolerance_days", 2)
                }
            )
            response.raise_for_status()
            data = response.json()
            
            matches = []
            for event in data.get("events", []):
                if event.get("type") == "OrderCreated":
                    payload = event.get("payload", {})
                    match = {
                        "order_id": payload.get("order_id", ""),
                        "order_number": payload.get("order_number", ""),
                        "customer_cnpj": payload.get("customer_cnpj", ""),
                        "customer_name": payload.get("customer_name", ""),
                        "order_value": float(payload.get("value", 0)),
                        "order_date": payload.get("order_date", ""),
                        "match_score": 0.8,
                        "match_type": "fuzzy"
                    }
                    matches.append(match)
            
            matches.sort(key=lambda m: m["match_score"], reverse=True)
            
            return {
                "matches": matches,
                "best_match": matches[0] if matches else None,
                "total_found": len(matches)
            }
    except Exception as e:
        return {
            "matches": [],
            "best_match": None,
            "total_found": 0
        }


async def _parse_boleto_impl(input_data: dict) -> dict:
    """Parse boleto PDF and extract data."""
    import base64
    import pdfplumber
    import io
    import re
    
    try:
        pdf_content = input_data.get("pdf_content", "")
        pdf_bytes = base64.b64decode(pdf_content)
        
        boleto_data = {}
        
        with pdfplumber.open(io.BytesIO(pdf_bytes)) as pdf:
            for page in pdf.pages:
                text = page.extract_text()
                if not text:
                    continue
                
                linha_digitavel_match = re.search(
                    r'(\d{5}\.\d{5}\s+\d{5}\.\d{6}\s+\d{5}\.\d{6}\s+\d\s+\d{14})',
                    text
                )
                if linha_digitavel_match:
                    boleto_data["linha_digitavel"] = linha_digitavel_match.group(1).replace(" ", "")
                
                codigo_barras_match = re.search(r'(\d{44})', text)
                if codigo_barras_match:
                    boleto_data["codigo_barras"] = codigo_barras_match.group(1)
                
                valor_match = re.search(r'(?:R\$\s*)?(\d{1,3}(?:\.\d{3})*(?:,\d{2})?)', text)
                if valor_match:
                    valor_str = valor_match.group(1).replace('.', '').replace(',', '.')
                    try:
                        boleto_data["valor"] = float(valor_str)
                    except:
                        pass
                
                vencimento_match = re.search(
                    r'(?:Vencimento|Venc\.)\s*:?\s*(\d{2}/\d{2}/\d{4})',
                    text,
                    re.IGNORECASE
                )
                if vencimento_match:
                    boleto_data["vencimento"] = vencimento_match.group(1)
                
                nosso_numero_match = re.search(
                    r'(?:Nosso\s*N[úu]mero|Nosso\s*Num)\.?\s*:?\s*(\d+)',
                    text,
                    re.IGNORECASE
                )
                if nosso_numero_match:
                    boleto_data["nosso_numero"] = nosso_numero_match.group(1)
        
        return {
            "boleto_data": boleto_data,
            "success": bool(boleto_data)
        }
    except Exception as e:
        return {
            "boleto_data": {},
            "success": False,
            "error": str(e)
        }


async def _request_approval_impl(input_data: dict) -> dict:
    """Request human approval for payment proposal."""
    import hmac
    import hashlib
    
    approval_id = str(uuid4())
    settings = get_settings()
    
    base_url = f"http://localhost:{settings.port}"
    approval_url = f"{base_url}/api/v1/approval/{approval_id}"
    
    return {
        "approval_id": str(uuid4()),
        "status": "pending",
        "approval_url": f"{base_url}/api/v1/approval/{approval_id}"
    }


# Tool schemas
TOOL_SCHEMAS = [
    Tool(
        name="parse_nfe",
        description="Parse NF-e XML and extract structured data",
        inputSchema={
            "type": "object",
            "properties": {
                "xml_content": {"type": "string", "description": "Raw NF-e XML content"}
            },
            "required": ["xml_content"]
        }
    ),
    Tool(
        name="validate_nfe_notacerta",
        description="Validate NF-e using NotaCerta service",
        inputSchema={
            "type": "object",
            "properties": {
                "nfe_data": {"type": "object", "description": "NF-e data to validate"},
                "rule_version": {"type": "string", "default": "1.60"}
            },
            "required": ["nfe_data"]
        }
    ),
    Tool(
        name="lookup_order_erp",
        description="Look up matching orders in ERP (Ponte service)",
        inputSchema={
            "type": "object",
            "properties": {
                "emitter_cnpj": {"type": "string"},
                "recipient_cnpj": {"type": "string"},
                "total_value": {"type": "number"},
                "issue_date": {"type": "string"},
                "tolerance_days": {"type": "integer", "default": 2}
            },
            "required": ["emitter_cnpj", "total_value", "issue_date"]
        }
    ),
    Tool(
        name="parse_boleto",
        description="Parse boleto PDF and extract data",
        inputSchema={
            "type": "object",
            "properties": {
                "pdf_content": {"type": "string", "description": "Base64 encoded PDF content"},
                "filename": {"type": "string", "default": "boleto.pdf"}
            },
            "required": ["pdf_content"]
        }
    ),
    Tool(
        name="request_approval",
        description="Request human approval for payment proposal",
        inputSchema={
            "type": "object",
            "properties": {
                "proposal_id": {"type": "string"},
                "proposal_summary": {"type": "object"},
                "callback_url": {"type": "string"}
            },
            "required": ["proposal_id", "proposal_summary", "callback_url"]
        }
    ),
]


class AssistenteMCPServer(Server):
    """MCP Server for Assistente Contas a Pagar tools."""
    
    def __init__(self):
        super().__init__("assistente-contas-pagar")
    
    async def list_tools(self) -> List[Tool]:
        """List available MCP tools."""
        return TOOL_SCHEMAS
    
    async def call_tool(self, name: str, arguments: dict) -> List[TextContent]:
        """Handle tool calls."""
        
        if name == "parse_nfe":
            result = await _parse_nfe_impl({"xml_content": arguments.get("xml_content", "")})
            return [TextContent(type="text", text=json.dumps(result))]
        
        elif name == "validate_nfe_notacerta":
            result = await _validate_nfe_notacerta_impl(arguments)
            return [TextContent(type="text", text=json.dumps(result))]
        
        elif name == "lookup_order_erp":
            result = await _lookup_order_erp_impl(arguments)
            return [TextContent(type="text", text=json.dumps(result))]
        
        elif name == "parse_boleto":
            result = await _parse_boleto_impl(arguments)
            return [TextContent(type="text", text=json.dumps(result))]
        
        elif name == "request_approval":
            result = await _request_approval_impl(arguments)
            return [TextContent(type="text", text=json.dumps(result))]
        
        else:
            raise ValueError(f"Unknown tool: {name}")


# Public wrapper functions for direct use by graph nodes
async def parse_nfe(xml_content: str) -> dict:
    """Parse NF-e XML and extract structured data (public API)."""
    return await _parse_nfe_impl({"xml_content": xml_content})


async def validate_nfe_notacerta(nfe_data: dict, rule_version: str = "1.60") -> dict:
    """Validate NF-e using NotaCerta service (public API)."""
    return await _validate_nfe_notacerta_impl({"nfe_data": nfe_data, "rule_version": rule_version})


async def lookup_order_erp(emitter_cnpj: str, total_value: Decimal, issue_date: str, 
                           recipient_cnpj: Optional[str] = None, tolerance_days: int = 2) -> dict:
    """Look up matching orders in ERP (public API)."""
    return await _lookup_order_erp_impl({
        "emitter_cnpj": emitter_cnpj,
        "recipient_cnpj": recipient_cnpj,
        "total_value": total_value,
        "issue_date": issue_date,
        "tolerance_days": tolerance_days
    })


async def parse_boleto(pdf_content: str, filename: str = "boleto.pdf") -> dict:
    """Parse boleto PDF and extract data (public API)."""
    return await _parse_boleto_impl({"pdf_content": pdf_content, "filename": filename})


async def request_approval(proposal_id: str, proposal_summary: dict, callback_url: str) -> dict:
    """Request human approval for payment proposal (public API)."""
    return await _request_approval_impl({
        "proposal_id": proposal_id,
        "proposal_summary": proposal_summary,
        "callback_url": callback_url
    })


# Create the server instance
mcp = AssistenteMCPServer()


def create_mcp_server():
    """Create and configure MCP server."""
    return mcp


async def run_mcp_server():
    """Run the MCP server."""
    from mcp.server.stdio import stdio_server
    
    async with stdio_server() as (read_stream, write_stream):
        await mcp.run(
            read_stream,
            write_stream,
            mcp.create_initialization_options()
        )