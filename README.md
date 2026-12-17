# Assistente Contas a Pagar

LangGraph agent for automated NF-e (Nota Fiscal Eletrônica) and boleto processing with human-in-the-loop approval.

## Overview

This project implements an AI-powered accounts payable assistant that:

1. **Parses emails** with NF-e XML and boleto PDF attachments
2. **Extracts structured data** from NF-e XML using lxml
3. **Validates NF-e** against NotaCerta service (Brazilian tax compliance)
4. **Matches with ERP orders** via Ponte sync service
5. **Parses boleto PDFs** for payment details
6. **Generates payment proposals** with cost tracking
7. **Requests human approval** via webhook callback
8. **Persists only after approval** - no auto-payment

## Architecture

```
┌─────────────┐     ┌─────────────┐     ┌─────────────┐
│   Email     │────▶│  LangGraph  │────▶│  MCP Tools  │
│   Input     │     │  Workflow   │     │  (NF-e,     │
└─────────────┘     └─────────────┘     │  ERP, Boleto)│
                    │                   └─────────────┘
                    ▼
            ┌─────────────┐     ┌─────────────┐
            │  Human      │────▶│  Database   │
            │  Approval   │     │  (Postgres) │
            └─────────────┘     └─────────────┘
                    │
                    ▼
            ┌─────────────┐
            │  Observability│
            │  (Langfuse)  │
            └─────────────┘
```

## Features

- **LangGraph Workflow**: State machine with conditional edges for validation, matching, approval
- **MCP Server**: 5 tools exposed via Model Context Protocol
- **FastAPI REST API**: Process, status, approval endpoints
- **Human-in-the-loop**: Approval gate with HMAC-signed webhooks
- **Cost Tracking**: Per-document cost limits with OpenAI token counting
- **Observability**: Langfuse integration for tracing, metrics, costs
- **Evaluation**: RAGAS-based quality metrics
- **Database**: PostgreSQL with SQLAlchemy 2.0 + Alembic migrations
- **Docker Compose**: Local development stack

## Quick Start

### Prerequisites

- Python 3.11+
- PostgreSQL 15+
- Docker & Docker Compose (optional)

### Installation

```bash
# Clone and enter directory
cd assistente-contas-pagar

# Create virtual environment
python -m venv .venv
source .venv/bin/activate  # Windows: .venv\Scripts\activate

# Install dependencies
pip install -e ".[dev]"

# Set environment variables
cp .env.example .env
# Edit .env with your settings

# Run database migrations
alembic upgrade head

# Start development server
python -m assistente.main
```

### Docker Compose (Recommended)

```bash
# Start all services
docker compose up -d

# View logs
docker compose logs -f

# Run migrations
docker compose exec api alembic upgrade head
```

## Configuration

Key environment variables (`.env`):

```env
# Application
APP_NAME=assistente-contas-pagar
DEBUG=true
HOST=0.0.0.0
PORT=8000

# Database
DATABASE_URL=postgresql+asyncpg://user:pass@localhost:5432/assistente

# External Services
NOTACERTA_URL=http://localhost:8001
PONTE_URL=http://localhost:8002

# MCP Server
MCP_HOST=0.0.0.0
MCP_PORT=3000

# Langfuse Observability
LANGFUSE_PUBLIC_KEY=your-public-key
LANGFUSE_SECRET_KEY=your-secret-key
LANGFUSE_HOST=http://localhost:3000

# Cost Control
COST_LIMIT_PER_DOC_USD=0.50
OPENAI_API_KEY=your-openai-key

# Security
WEBHOOK_SECRET=change-me-in-production
CSRF_SECRET=change-me-in-production
```

## API Endpoints

### Process Email
```bash
POST /api/v1/process
Content-Type: application/json

{
  "email_raw": "From: fornecedor@empresa.com\nSubject: NF-e 123456\n\nSegue NF-e em anexo.",
  "attachments": [
    {
      "filename": "nfe_123456.xml",
      "content": "base64_encoded_xml_content"
    },
    {
      "filename": "boleto_123456.pdf",
      "content": "base64_encoded_pdf_content"
    }
  ],
  "cost_limit_usd": 0.50
}
```

Response:
```json
{
  "run_id": "uuid",
  "status": "processing",
  "message": "Processing started"
}
```

### Batch Process
```bash
POST /api/v1/batch
Content-Type: application/json

{
  "emails": [
    {"email_raw": "...", "attachments": [...], "cost_limit_usd": 0.50},
    {"email_raw": "...", "attachments": [...], "cost_limit_usd": 0.50}
  ],
  "cost_limit_usd": 0.50,
  "parallel": true,
  "max_concurrent": 5
}
```

### Check Status
```bash
GET /api/v1/status/{run_id}
```

### Batch Status
```bash
GET /api/v1/batch/{batch_id}
```

### Approval Page (Human)
```bash
GET /api/v1/approval/{approval_id}
# Returns HTML page for human review
```

### Approval Webhook
```bash
POST /api/v1/webhook/approval
X-Signature: hmac_sha256_signature
Content-Type: application/json

{
  "approval_id": "uuid",
  "status": "approved",  // or "rejected"
  "decided_by": "user@example.com",
  "rejection_reason": "optional reason if rejected"
}
```

## MCP Tools

The MCP server exposes 5 tools:

| Tool | Description | Input |
|------|-------------|-------|
| `parse_nfe` | Parse NF-e XML | `xml_content: string` |
| `validate_nfe_notacerta` | Validate via NotaCerta | `nfe_data: object, rule_version: string` |
| `lookup_order_erp` | Match ERP orders | `emitter_cnpj, total_value, issue_date, tolerance_days` |
| `parse_boleto` | Parse boleto PDF | `pdf_content: base64, filename: string` |
| `request_approval` | Request human approval | `proposal_id, proposal_summary, callback_url` |

## LangGraph Workflow

```mermaid
graph TD
    A[parse_email] --> B[parse_attachments]
    B --> C[extract_nfe]
    C --> D[validate_nfe]
    D -->|valid| E[match_erp_order]
    D -->|invalid| END
    E -->|match| F[parse_boleto]
    E -->|no match| END
    F --> G[generate_proposal]
    G --> H[request_approval]
    H --> I[wait_for_approval]
    I -->|approved| J[persist_on_approval]
    I -->|rejected| END
    J --> END
```

## Evaluation

### Generate Synthetic Test Cases
```bash
python scripts/generate_synthetic.py -o tests/synthetic/test_cases.jsonl -n 100
```

### Run Evaluation Suite
```bash
python scripts/run_evaluation.py -t tests/synthetic/test_cases.jsonl -c 5 -o results.json
```

### Run RAGAS Evaluation
```bash
python -m assistente.evaluation.ragas_eval -t tests/synthetic/test_cases.jsonl -o ragas_results.json
```

## Development

### Run Tests
```bash
pytest tests/ -v
```

### Type Checking
```bash
mypy src/
```

### Linting
```bash
ruff check src/
```

### Database Migrations
```bash
# Create new migration
alembic revision --autogenerate -m "description"

# Apply migrations
alembic upgrade head

# Rollback
alembic downgrade -1
```

## Project Structure

```
assistente-contas-pagar/
├── src/assistente/
│   ├── __init__.py
│   ├── main.py              # FastAPI app entry point
│   ├── config.py            # Pydantic settings
│   ├── api/
│   │   ├── routes.py        # API endpoints
│   │   └── schemas.py       # Pydantic models
│   ├── graph/
│   │   ├── state.py         # LangGraph state definitions
│   │   ├── nodes.py         # Workflow nodes
│   │   ├── edges.py         # Conditional edges
│   │   └── builder.py       # Graph compilation
│   ├── mcp/
│   │   └── server.py        # MCP server with 5 tools
│   ├── db/
│   │   └── models.py        # SQLAlchemy models
│   ├── services/
│   │   ├── cost_tracker.py  # Token/cost tracking
│   │   └── audit_logger.py  # Audit trail
│   ├── observability/
│   │   └── langfuse_callback.py  # Langfuse integration
│   ├── evaluation/
│   │   └── ragas_eval.py    # RAGAS quality evaluation
│   └── webhooks/
│       └── approval_webhook.py   # Approval callback handler
├── tests/
│   ├── test_health.py
│   ├── test_graph.py
│   └── test_mcp_tools.py
├── scripts/
│   ├── generate_synthetic.py
│   └── run_evaluation.py
├── alembic/
│   ├── env.py
│   └── versions/
├── docker-compose.yml
├── pyproject.toml
└── README.md
```

## License

MIT License - see LICENSE file for details.