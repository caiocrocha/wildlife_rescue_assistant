# 🦊 Wildlife Rescue Center Assistant

Conversational AI agent that helps the staff of a **Wildlife Rescue Center** run daily operations:
care supplies, care log, animals in care, supplier orders (real email + Notion write-back),
restock alerts, finances.

**Stack:** LangGraph (ReAct) · Chainlit (UI) · OpenRouter (LLM) · Notion (DB) · Mailtrap (SMTP) · GoCardless (optional).

## Architecture

```
app.py                  Chainlit entry point (UI + HITL via Command/resume)
src/
├── config.py           Environment variables
├── notion_service.py   Centralized Notion API access (data_sources, retry)
├── agent/
│   ├── graph.py        StateGraph: scope router → ReAct agent, checkpointer
│   └── prompts.py      System prompt (role / style / tools / rules / output)
└── tools/
    ├── notion_reader.py   query_stock / query_products / query_sales
    ├── email_sender.py    send_supplier_order / send_general_email (interrupt HITL)
    ├── stock_alerts.py    check_stock_alerts
    └── bank_reader.py     GoCardless (donors, payments)
```

All Notion plumbing is isolated in `notion_service.py`; the tools carry only business logic.

## Tools

| Tool | Role |
|------|------|
| `query_stock` | Care supplies stock: medication, food, consumables (quantities, thresholds, suppliers) |
| `query_products` | Animals in care (species, status, current care) |
| `query_sales` | Care log by period (`last_week`, `7d`, `3 weeks`…) and/or by species (`product`) |
| `send_supplier_order` | Draft supplier order (sent after confirmation) |
| `send_general_email` | Draft free-form email |
| `check_stock_alerts` | Care items below threshold + suggested quantity to order |
| `list_gocardless_customers` / `list_gocardless_payments` | GoCardless finances — donors (if `GO_CARDLESS_ACCESS_TOKEN`) |

## How the agent decides

- **ReAct orchestration**: the LLM chooses and chains the tools (e.g. `check_stock_alerts` → `send_supplier_order`).
- **How much to order**: `check_stock_alerts` suggests an indicative quantity (top up to 2x the
  safety threshold); the agent refines it with recent usage (`query_sales`) and explains its calculation.
- **Deterministic first**: dates, amounts and email bodies are computed by the code; the LLM
  only steps in where there is uncertainty (language, tool choice).

## Guardrails

- **Graph-native HITL**: the email tools call `interrupt()`; the graph pauses.
  The actual send only happens after `Command(resume={"approved": True})` triggered by the ✅ button.
- **Structured order** (`OrderItem`): items and quantities always come from the code → no internal data (thresholds/stock) leaks; supplier email resolved from the database. The tone/context stays adjustable via a free-form `note` ("fast delivery"), without touching the order content.
- **Domain filter**: `scope_check` node in the graph (structured output, *fail-open*). Off-topic → `refuse` node, the agent is never called.
- Duplicate detection · SMTP rate limiting · Notion retry/backoff on 429/5xx (~3 req/s limit).

## Installation

```bash
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1        # Windows  (Linux/macOS: source .venv/bin/activate)
pip install -r requirements.txt
cp .env.example .env                # then fill in the keys
```

`.env` required: `OPENROUTER_API_KEY`, `NOTION_API_TOKEN`, the 4 `NOTION_DB_*_ID`, `MAILTRAP_USER`,
`MAILTRAP_PASS`. Optional: `OPENROUTER_MODEL`, `LANGSMITH_API_KEY`, `GO_CARDLESS_ACCESS_TOKEN`. See `.env.example`.

## Running

```bash
chainlit run app.py     # http://localhost:8000
```

## Tests & CI

```bash
pip install -r requirements-dev.txt
ruff check . && pytest -q          # Notion/SMTP mocked, no secret required
RUN_INTEGRATION=1 pytest -m integration -q   # real APIs (real .env), outside CI
```

GitHub Actions CI (`.github/workflows/ci.yml`): `ruff` + `pytest` on every push/PR.

## Context & multi-chat

- **`MemorySaver` checkpointer**: the graph state persists per `thread_id`; for production, replace with `PostgresSaver` or `SqliteSaver`.
- **Persistent multi-chat** (optional, if `DATABASE_URL`): official Chainlit data layer `SQLAlchemyDataLayer`
  on Neon/PostgreSQL — sidebar, thread resume. Setup: create a [Neon](https://neon.com) database, load
  `schema.sql`, set `DATABASE_URL`, `APP_USER`, `APP_PASSWORD`, `CHAINLIT_AUTH_SECRET` (`chainlit create-secret`).

## Limits (production)

Assumed MVP. To go to production: LangSmith evals on trajectories (beyond the deterministic
tests); more production observability (dashboards, alerting); security and secrets (OAuth/OIDC,
secret manager, OWASP LLM hardening); versioned DB migrations.

## Business directions — more banking actions

- Create a GoCardless payment / charge from the chat (with confirmation).
- Reconcile GoCardless collections with the Notion care log.
