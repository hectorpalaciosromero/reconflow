# ReconFlow Copilot

ReconFlow answers a reviewer's question about a purchase order, invoice and receiving log. The console can classify correspondence, identify missing records and prepare a message. The terminal agent can explore the same case with MCP. Neither the investigator nor the terminal agent sends messages or approves invoices. Warehouse postings and reviewer decisions are separate console actions.

## Run the demo in one minute

Use Node.js 22 with npm. From the repository root, run the following commands.

```sh
cd frontend
npm ci
npm run dev
```

Open [the guided investigation](http://localhost:3000/copilot). The home page also has a **Try Copilot** button. This route starts in the sandbox even if a backend is available. It uses three synthetic reports generated from the Python service. It requires no database, account or API key.

| Action | What the reviewer learns |
| --- | --- |
| Open **Initial match** and inspect **R** | 100 valves were billed at USD 45 each. Only 80 have a posted receipt. The unconfirmed amount is USD 900 before tax. The invoice total agrees with the order. |
| Select **Add supplier email** and inspect **M1** | The supplier reports a delivery. Twenty units remain unconfirmed. A draft asks the warehouse for a receipt number. |
| Select **Post simulated receipt** and inspect **P2** | All 100 units now have receipts. The total including tax is USD 5,310, above the USD 5,000 automatic limit. A finance manager still needs to review it. |

The last step only switches the displayed report. The original match and its approval state stay unchanged.

## Investigate a local case

For a database-backed walkthrough without Docker, use the [disposable local API](operations.md#try-the-full-review-without-external-accounts). It includes XML parsing, a warehouse posting and a second investigation.

For synthetic development data, start the local services from the repository root. Check the existing `.env` before running Compose. Keep real data and credentials out of the demo.

```sh
docker compose up -d --build postgres redis backend frontend
```

1. Open [the console](http://localhost:3000/) and choose **Live API**. Select **2. 3-Way Mismatch PDF**. The button creates a synthetic record in the local database and supplies structured fields directly. This action skips n8n and PDF model extraction.
2. Select the new invoice, then **Investigate with Copilot**. Expand **Review correspondence** and choose `SKU-VALVE-40`.
3. Enter “Entregamos las 20 válvulas restantes” for the supplier and “Solo llegaron 80” for the warehouse. Leave the Gemini checkbox off and select **Update findings**. Check the two message citations and the recommendation to compare both accounts.
4. Choose **Copy draft** to copy the proposed message. The investigator does not write the notes, draft or report to the invoice. Closing the dialog clears the form.

The server rereads posted quantities and approved allocations on each request. To enter a verified receipt, close the investigation and select **Record a warehouse receipt** in the invoice. Posting requires warehouse permission on authenticated deployments. A receipt added after matching triggers a warning. When billing and order currencies differ, Copilot asks the reviewer to verify them before comparing the threshold. It never applies a currency conversion. Resolve the underlying records separately before a decision.

### Read through FastAPI

Use a matched invoice UUID from `GET /api/v1/invoices`. The following PowerShell example selects a pending case from the sample order. Use port 8000 for FastAPI or the Next.js proxy under `/api/reconflow` on port 3000.

```powershell
$api = 'http://127.0.0.1:8000/api/v1'
$invoices = Invoke-RestMethod -Uri "$api/invoices"
$case = $invoices | Where-Object { $_.po_number -eq 'PO-2026-1002' -and $_.status -eq 'NEEDS_REVIEW' } | Select-Object -First 1
if (-not $case) { throw 'Run the live mismatch sample first.' }
$invoice = "$api/invoices/$($case.id)"
Invoke-RestMethod -Uri "$invoice/case"
$body = @{
    notes = @(@{
        author = 'supplier'
        order = 'PO-2026-1002'
        sku = 'SKU-VALVE-40'
        text = 'Entregamos las 20 unidades restantes.'
    })
    use_ai = $false
} | ConvertTo-Json -Depth 4
Invoke-RestMethod -Method Post -Uri "$invoice/investigate" -ContentType 'application/json' -Body $body
```

The case endpoint returns selected invoice and order fields, billed and posted quantities, flags, and event names with timestamps. It omits approval tokens, tax ID fields, document blobs, storage URIs and raw audit payloads. A missing invoice returns 404. An invoice without a usable match returns 409. The investigation accepts up to six notes of 1,200 characters each, oldest first. Valid authors are `supplier`, `warehouse` and `purchasing`. Notes for a different order or an item without a shortage are excluded.

## What runs where

- **Console** — FastAPI calculates quantities, amounts and review conditions with application code. A local BM25 index retrieves relevant passages from [five versioned example policies](../backend/app/copilot/knowledge.py) using English and Spanish search terms. Five short documents make retrieval easy to inspect and test. No embedding service is required.
- **Optional note classification** — Enable `COPILOT_GEMINI_ENABLED=true` and provide `GEMINI_API_KEY` to the backend, then recreate the backend service. A reviewer must also opt in for each request. For one eligible SKU the API sends the selected note texts, roles, local note IDs and retrieved policy excerpts to Gemini. Remove sensitive information from free text. This feature is separate from PDF extraction, which can send a full uploaded document when an API key is configured.
- **Output checks** — The response identifies `rules`, `gemini` or `fallback`. The API validates the structured classification and cited message IDs. Missing configuration, multiple eligible SKUs, transport errors or invalid responses trigger local rules with a notice. The application builds the next step and draft. A structurally valid citation can still misinterpret a message. Inspect the originals before acting.
- **Terminal** — A separate process runs the [MCP server](../backend/app/mcp_server.py) and an optional [Gemini client](../backend/app/mcp_agent.py). The console calls FastAPI directly. Both use the same case projection and policy index.

The default `GEMINI_MODEL` is `gemini-3.5-flash-lite`. An explicit environment value overrides it. See [Google's migration notes](https://aistudio.google.com/docs/whats-new-gemini-3.6#migrate-to-gemini-3-5-flash-lite). Model requests can incur charges. Never store API keys in the frontend, in checked-in client configuration or in a prompt.

## Connect an MCP client

Run these PowerShell commands from `backend/` with Python 3.12. The [Python MCP SDK](https://github.com/modelcontextprotocol/python-sdk) uses a separate environment to isolate its dependencies from the FastAPI pins. On Unix, replace `.venv-mcp\Scripts\python.exe` with `.venv-mcp/bin/python`.

```powershell
py -3.12 -m venv .venv-mcp
.\.venv-mcp\Scripts\python.exe -m pip install -r requirements-mcp.txt
.\.venv-mcp\Scripts\python.exe -m evals.check_mcp
.\.venv-mcp\Scripts\python.exe -m evals.check_agent
```

The first check starts a real stdio session, lists the allowed tools and calls each one. The second exercises the same server with simulated Gemini responses, including requests for invalid actions and unsupported citations. Both run without a provider key.

Configure your client to launch the server over stdio from the absolute `backend` directory. Adapt the paths and configuration wrapper to your client. The server reads protocol messages from stdin, so a direct launch waits for a client.

```json
{
  "mcpServers": {
    "reconflow": {
      "command": "C:/path/to/reconflow/backend/.venv-mcp/Scripts/python.exe",
      "cwd": "C:/path/to/reconflow/backend",
      "args": ["-m", "app.mcp_server"]
    }
  }
}
```

By default the tools read the initial synthetic case. To scope a session to one local case, append `--invoice-id` and the UUID to the argument list. The only supported API host is `127.0.0.1`. The default port is 8000. For the temporary demo add `--port 18762`. On an authenticated API, pass `RECONFLOW_REVIEWER_KEY` in the MCP process environment. The API checks that the account may read the selected order. An external MCP client can forward results to its own model provider. Use the synthetic case unless you are authorized to share the data.

| Tool | Returns |
| --- | --- |
| `get_invoice` | Invoice, status, threshold, flags and item quantities |
| `get_purchase_order` | Order number, currency, total and ordered quantities for matched lines |
| `get_goods_receipts` | Posted receipts and whether matched quantities changed |
| `get_audit_history` | Event names and available times |
| `search_documents` | Document references matching a number or SKU within the case |
| `search_policy` | Relevant versioned policy excerpts |

Search tools take a `query` string. All other tools take no arguments. The server has no general URL, file, mailbox or decision tool.

### Ask the optional agent

Provide `GEMINI_API_KEY` through the terminal process environment. The CLI does not load `.env`. This request sends the question and tool outputs for the synthetic case to Gemini.

```powershell
.\.venv-mcp\Scripts\python.exe -m app.mcp_agent "¿Qué falta por recibir y por qué hace falta una revisión?"
```

For a local invoice the CLI requires both `--invoice-id <UUID>` and `--allow-case-data`. This can send document identifiers, amounts, SKUs, timestamps and quantities outside the local environment. The agent starts with `get_invoice` and may choose further tools. The overall budget is four tool calls, at most one call per tool, 32,000 bytes of serialized evidence and 75 seconds. It rejects unknown actions and citations to tools it did not call. Its answer remains advisory.

## Reproduce the checks

From `backend/` in the **API** environment with `requirements.txt` installed, run the following commands.

```sh
python -m pytest -q
python -m evals.run
python -m evals.export_demo --check
```

The [synthetic fixtures](../backend/evals/) contain ten development and ten regression examples in Spanish. Both sets informed development. The evaluator checks the finding, next action, unconfirmed quantity, threshold flag, references and provider fallback. These are regression checks. Estimating model accuracy requires unseen cases and human review. For an explicit, potentially billed comparison, set both backend opt-in variables in the process environment and run `python -m evals.run --gemini`. Review the mode counts to see which cases used the model.

After changing the service or policies, regenerate the sandbox with `python -m evals.export_demo` and review the tracked JSON diff. From `frontend/` run `npm test`, `npm run lint` and `npm run build`. The CI workflow also checks migrations and the separate MCP environment.

## Deployment boundary

For a portfolio deployment, publish the sandbox frontend with `INTERNAL_API_URL` unset and link to `/copilot`. Keep the development API and proxy private. The [operations guide](operations.md) covers reviewer credentials, order scopes, n8n access and optional external services. The current API serves one organization. Before using real records, establish network controls, quotas, backups and a data-handling policy for each provider.
