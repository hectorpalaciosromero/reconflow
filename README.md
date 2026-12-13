# ReconFlow · Invoice reconciliation and investigation with MCP

[![CI](https://github.com/hectorpalaciosromero/reconflow/actions/workflows/ci.yml/badge.svg)](https://github.com/hectorpalaciosromero/reconflow/actions/workflows/ci.yml)
[![Live Demo](https://img.shields.io/badge/Live_Demo-Vercel_Sandbox-000000?logo=vercel)](https://reconflow-flame.vercel.app)

> **Interactive Console (Sandbox Mode):** [https://reconflow-flame.vercel.app](https://reconflow-flame.vercel.app) — test all 4 reconciliation scenarios, signed HITL approvals, and DLQ replay directly in the browser without local setup.

ReconFlow automates B2B accounts-payable reconciliation (**Purchase Order vs. Goods Receipt vs. Invoice**) using **n8n in Queue Mode** for asynchronous orchestration and **FastAPI + PostgreSQL** as the deterministic accounting core, backed by a **Next.js 16** traceability console.

## Try ReconFlow Copilot

Open the [local walkthrough](http://localhost:3000/copilot) or select **Try Copilot** in the console to investigate a synthetic invoice. The supplier billed 100 valves and the receiving log shows 80. Add the supplier email, then a second receipt. Watch the 20-unit discrepancy clear while the USD 5,310 invoice still needs review against the USD 5,000 limit. Every finding links to its evidence.

Run `npm ci` and `npm run dev` from `frontend/` for the simulated demo. With the API connected, **Investigate with Copilot** loads a real case and lets the reviewer compare notes and copy an unsent draft. A separate Gemini client can choose among six read-only MCP tools over stdio. Both model integrations are optional.

[Setup, capabilities, privacy and evaluation guide](docs/copilot.md) · [MCP server](backend/app/mcp_server.py) · [Agent](backend/app/mcp_agent.py) · [Synthetic evaluation cases](backend/evals/)

---

## Architecture & Responsibility Boundaries

```text
[Email / Webhook / Next.js 16 BFF Console]
        │  binary + X-Correlation-ID
        ▼
[FastAPI Ingest Gateway] ──► StoragePort (Local dev | MinIO S3 prod)
        │  SHA-256 deduplication + Claim-Check URI
        ▼
[n8n Queue Mode: main + Redis + worker] ──(lightweight JSON metadata only)
   ├── 01-invoice-ingestion     ──► UBL XML deterministic parser ($0) | Gemini PDF fallback
   ├── 02-three-way-match       ──► FastAPI Decimal engine (PO vs Goods Receipt vs Invoice)
   │      ├── Exact / <= limit  ──► AUTO_APPROVED + audit log
   │      └── Mismatch / > max  ──► NEEDS_REVIEW + HMAC-SHA256 Telegram card
   ├── 03-hitl-decision         ──► Signed callback (HMAC + nonce + role limit) -> atomic UPDATE
   └── 04-dlq-error-handler     ──► Error Trigger -> dead_letter_events + replay endpoint
```

### Core Engineering Trade-offs

1. **No long-lived n8n `Wait` nodes**: Workflow runs are stateless and short-lived. Pending exceptions transition to `NEEDS_REVIEW` in PostgreSQL; human approvals trigger a separate signed callback (`UPDATE ... WHERE status = 'NEEDS_REVIEW'`), preventing zombie executions or duplicate approvals across container restarts.
2. **XML first.** Electronic UBL XML is parsed locally. Gemini can extract unstructured PDFs or images. FastAPI verifies the arithmetic with `Decimal` and groups split lines by SKU. The separate Copilot workflow can interpret correspondence on request. The reconciliation engine retains control of all amounts and status changes.
3. **HMAC-SHA256 + Single-Use Nonce + Role Ceilings**: Interactive approval buttons carry signed payloads with expiration, single-use database nonces, and approver amount ceilings.
4. **Claim-Check Storage (`StoragePort`)**: Raw files are persisted immediately to disk (`dev`) or MinIO S3 (`--profile prod`); only SHA-256 hashes and storage URIs travel across Redis queues.

---

## Stack

| Layer | Technology |
| :--- | :--- |
| **Orchestration** | n8n (`EXECUTIONS_MODE=queue`), Redis 7 |
| **Core Backend** | Python 3.12, FastAPI, Pydantic v2, SQLAlchemy 2.0, Alembic, `Decimal`, RFC 9457 (`ProblemDetail`) |
| **Database** | PostgreSQL 16 (shared instance, isolated `public` and `n8n` schemas) |
| **Object Storage** | `StoragePort` (`LocalStorageAdapter` default, `S3StorageAdapter` / MinIO under `--profile prod`) |
| **Traceability Console** | Next.js 16 (App Router, `standalone`), React 19, TypeScript 5, Tailwind CSS v4 |
| **CI/CD** | GitHub Actions (`pytest` + Postgres 16, workflow secret/structure validation, Next.js build) |

---

## Quickstart

### 1. Configure environment

```bash
cp .env.example .env
```

### 2. Start the stack (default local profile)

```bash
docker compose up -d --build
```

Services:
- Traceability Console: `http://localhost:3000`
- FastAPI OpenAPI Docs: `http://localhost:8000/docs`
- n8n Editor & Workflows: `http://localhost:5678`

To include MinIO S3 object storage (`--profile prod`):

```bash
STORAGE_BACKEND=s3 docker compose --profile prod up -d --build
```

### 3. Import workflows & test samples

Import the 4 sanitized workflows from `workflows/*.json` into `n8n-main` (after completing initial owner setup in `http://localhost:5678`):

```bash
make import-workflows
```

On Windows PowerShell without `make`:

```powershell
.\workflows\scripts\import_workflows.ps1
```

Telegram notifications (`TELEGRAM_BOT_TOKEN` + `TELEGRAM_CHAT_ID`) and supplier rejection callbacks (`SUPPLIER_NOTIFY_WEBHOOK_URL`) are guarded by environment checks in the workflows and skip cleanly when omitted locally.

Fire the sample scenarios in `samples/`:
1. `samples/01_clean_invoice.xml` — UBL XML matching `PO-2026-1001` & `GR-2026-1001` (`AUTO_APPROVED`, zero LLM tokens).
2. `samples/02_qty_mismatch_invoice.pdf` — Billed 100 units vs. 80 received on `GR-2026-1002` (`NEEDS_REVIEW` + signed HITL card).
3. Resubmit `01_clean_invoice.xml` — Blocked immediately (`409 Conflict`) via `SHA-256` idempotency.
4. `samples/03_math_hallucination_payload.json` — Line total mismatch rejected (`422 ProblemDetail`) and routed to DLQ if dispatched via async pipeline.

---

## API Endpoints

| Method | Path | Description |
| :--- | :--- | :--- |
| `GET` | `/api/v1/health` | Database connectivity and storage adapter status |
| `GET` | `/api/v1/purchase-orders` | Seeded Purchase Orders with aggregated Goods Receipt totals |
| `POST` | `/api/v1/ingest` | Multipart upload, `SHA-256` deduplication, `StoragePort` Claim-Check, n8n dispatch |
| `POST` | `/api/v1/reconcile/{invoice_id}` | UBL XML / Gemini extraction, `Decimal` math audit, 3-way match engine |
| `GET` | `/api/v1/invoices` | Filterable invoice ledger (`status`, `correlation_id`) |
| `GET` | `/api/v1/invoices/{invoice_id}` | Full 3-way line breakdown and immutable audit timeline |
| `GET` | `/api/v1/invoices/{invoice_id}/case` | Read-only case projection with current receipts and event names |
| `POST` | `/api/v1/invoices/{invoice_id}/investigate` | Evidence, next step and unsent draft for a matched invoice |
| `POST` | `/api/v1/invoices/{invoice_id}/decision` | Signed HITL transition (`HMAC-SHA256` + single-use nonce + role ceiling) |
| `GET` / `POST` | `/api/v1/dlq` | Inspect or persist failed n8n workflow payloads |
| `POST` | `/api/v1/dlq/{event_id}/replay` | Re-dispatch DLQ payload and increment replay counter |

---

## Repository Structure

```text
reconflow/
├── backend/       # FastAPI, SQLAlchemy 2.0, Alembic migrations, Decimal engine, pytest suite
├── frontend/      # Next.js 16 standalone Traceability Console, BFF proxy, Sandbox engine
├── workflows/     # 4 stateless n8n workflow JSONs, structural/secret validator, import scripts
├── samples/       # Real UBL XML, PDF mismatch invoice, JSON hallucination payload & runner
├── docker/        # PostgreSQL schema bootstrap (isolated public + n8n schemas)
├── compose.yml    # Postgres, Redis, Backend, n8n-main, n8n-worker, Frontend (+ prod MinIO)
└── .github/       # CI workflow (Postgres 16 migrations + pytest, workflow check, Next.js build)
```

---

## Verification

```bash
# Backend unit & API suite
cd backend && pytest -v

# n8n workflow integrity & secret scan
python workflows/scripts/validate_workflows.py

# Frontend tests, typecheck, lint & standalone build
cd frontend && npm test && npx tsc --noEmit && npm run lint && npm run build
```
