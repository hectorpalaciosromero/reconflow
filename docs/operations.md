# Running ReconFlow

## Choose a mode

| Entry point | Data and effects |
| --- | --- |
| `/copilot` | Three precomputed synthetic reports. Changing steps does not post receipts. |
| `/` with the disposable API | Real XML parsing, matching, receipt posting, decisions and audit events in temporary SQLite. No model calls or notifications. |
| `/` with Compose | Persistent PostgreSQL and storage, Redis and n8n workers. Credentials determine who can review an order. Optional integrations can transmit information outside the stack. |

Keep the development stack on loopback. Use fictional documents in all demos. The local defaults allow unauthenticated actions and simulated roles.

## Try the full review without external accounts

On a fresh checkout, use Python 3.12 and Node.js 22. In PowerShell, start in the repository root. Create the environment and install the dependencies once.

```powershell
Set-Location backend
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m evals.local_demo
```

In a second terminal starting at the repository root, run the following commands. Skip `npm ci` if dependencies are already installed and unchanged.

```powershell
Set-Location frontend
npm ci
$env:INTERNAL_API_URL = 'http://127.0.0.1:18762'
npm run dev -- --hostname 127.0.0.1 --port 18763
```

1. Open [the connected console](http://127.0.0.1:18763/), choose **Live API** if needed and select `F002-000881`. The server imported [this UBL document](../samples/05_receipt_review.xml) at startup.
2. Choose **Investigate with Copilot**. Confirm that 100 valves were billed and only 80 received. A supplier message cannot increase the posted balance. Approval while the goods are missing should fail.
3. Return to the invoice. Open **Record a warehouse receipt**, enter a unique reference such as `GR-DEMO-002`, a warehouse, `SKU-VALVE-40` and quantity `20`. Choose **Post receipt**. Each posting covers one SKU.
4. Investigate again. The current shortage is zero. The original match remains available for audit. The USD 5,310 total still requires a finance manager because the automatic limit is USD 5,000. Use the simulated manager role only for this local exercise.
5. Stop the API with Ctrl+C and rerun `python -m evals.local_demo` in its virtual environment to start over. Restarting just the web page preserves the current API session.

## Run the queue and persistent store

Use the [Compose quickstart](../README.md#quickstart) on a dedicated development stack. Preserve existing `.env` files and volumes. Review any configured notification targets before uploading samples. Complete n8n owner setup, then run `.\workflows\scripts\import_workflows.ps1` on Windows or `make import-workflows` with a POSIX shell. The importer publishes four workflows and waits for the ingest, match and decision webhooks to register. Check `docker compose ps` and `docker compose logs --tail 80 n8n-main n8n-worker` if it times out. Avoid sharing raw logs.

Upload XML through the console to exercise the queue. The numbered simulation buttons supply structured test data in development. On fresh seeded orders, `01_clean_invoice.xml` should auto-approve and `05_receipt_review.xml` should require review. Reusing a file or changing only its formatting cannot create another payable invoice. Approved quantities already consume the order and receipt balance. Use a fresh test order for independent scenarios.

## Import a purchase order

Production startup skips sample orders. Existing rows are preserved. Start with a separate production database if the development one contains fictional records. An operator with administrative access can supply one authorized order and optional initial receipts through stdin. Use [the sample JSON](../samples/06_purchase_order.json) as a format reference. Keep real exports outside version control. Use UTF-8 and decimal strings. Each SKU must appear once in the order. Receipts may be partial. Omitting `auto_approve_limit` sets the order's automatic approval cap to zero.

In PowerShell 7, validate a fictional example against the running backend. The first command checks the data without writing. The second command is for a disposable environment and explicitly persists the sample.

```powershell
Get-Content -LiteralPath .\samples\06_purchase_order.json -Encoding utf8 -Raw | docker compose exec -T backend python -m app.import_order
Get-Content -LiteralPath .\samples\06_purchase_order.json -Encoding utf8 -Raw | docker compose exec -T backend python -m app.import_order --apply
```

The import validates line arithmetic, tax, totals and cumulative received quantities. Order and receipt numbers must be unused at insertion. Any conflict rolls back the whole import. The tool does not replace existing orders. Load the order before its invoices. During matching and approval both total and tax must fit the remaining order amounts, including earlier approved invoices. These controls compare the submitted figures with the order, without inferring a tax rate.

## Enable individual access

The API supports a single organization. Generate a separate high-entropy key per person in a private terminal. The first line is the credential and the second line is its SHA-256 digest.

```sh
python -c "import hashlib,secrets; key=secrets.token_urlsafe(32); print(key); print(hashlib.sha256(key.encode()).hexdigest())"
```

Give the credential only to that person. Replace the placeholder below with the 64-character lowercase digest. Keep the JSON on one line. Use a separate secret generator invocation for each service secret, for example `python -c "import secrets; print(secrets.token_urlsafe(48))"`.

```dotenv
APP_ENV=production
REVIEWERS='{"ana":{"key_sha256":"<digest>","role":"FINANCE_MANAGER","orders":["PO-2026-1002"],"can_receive":true}}'
```

- Set a random `HMAC_SECRET` of at least 32 characters. For n8n, provision a separate `WORKFLOW_API_KEY` of at least 32 characters to the backend, main and worker. Keep the service credential out of the browser. Production startup requires reviewers and a non-default signing secret.
- Choose `FINANCE_ANALYST`, `FINANCE_MANAGER` or `CFO` for each reviewer. The server derives the actor and role from the authenticated account. Use `orders` to restrict access. Only `["*"]` grants access across orders, uploads and incident management. Grant `can_receive` explicitly to people who post receipts. It defaults to false.
- In the connected console enter the original reviewer key for the current tab. API calls use `Authorization: Bearer <key>`. Check `GET /api/v1/me`, then request a single-use token through `POST /api/v1/invoices/{invoice_id}/review-token` for an open review. Role, amount, state and current balances are checked at decision time.
- For local MCP access set `RECONFLOW_REVIEWER_KEY` in the MCP process and pass `--invoice-id <UUID>`. Add `--port 18762` when using the disposable API. The [MCP guide](copilot.md) explains the separate environment and optional data sharing.
- Replace example database, n8n encryption and object-storage secrets before using a new persistent stack. Keep `DATABASE_URL` consistent with PostgreSQL. On existing volumes follow the service's credential rotation and backup procedure. Changing an environment variable alone cannot re-encrypt n8n data. Recreate affected services after changing configuration.

Keep database, Redis, n8n editor and internal webhooks private. Restrict n8n editor access to trusted administrators because workflows can read environment secrets. Before serving live records, configure HTTPS, network restrictions, rate limits, retention, backups and recovery tests. Use the public sandbox for the portfolio.

## Optional integrations

**Gemini.** XML and local correspondence rules work without a key. `GEMINI_API_KEY` enables model extraction for supported documents. Sending review notes also requires `COPILOT_GEMINI_ENABLED=true` and opting in during investigation. An actual model request can incur charges. Use a synthetic case first. Check the reported provider and fallback status before counting a result as a model response.

**Telegram.** Set `TELEGRAM_BOT_TOKEN` on n8n, the same numeric `TELEGRAM_CHAT_ID` on n8n and the backend, and `TELEGRAM_WEBHOOK_SECRET` on the backend. Generate a separate URL-safe secret of at least 32 characters. Add a unique numeric `telegram_id` to each participating reviewer in `REVIEWERS`. Configure a dedicated test bot's [webhook](https://core.telegram.org/bots/api#setwebhook) with that same `secret_token` and `callback_query` updates. Expose only the HTTPS route `/webhook/reconflow-hitl-callback` to the bot. Preserve the `X-Telegram-Bot-Api-Secret-Token` header. The workflow forwards the native update to `POST /api/v1/telegram/callback` and [answers the query through the webhook](https://core.telegram.org/bots/api#making-requests-when-getting-updates). Each signed button reference is 57 bytes, within the [64-byte Telegram limit](https://core.telegram.org/bots/api#inlinekeyboardbutton). The backend checks the chat, actor, order, signature, expiration, nonce and decision. Use a test chat with permission before enabling outgoing messages.

**Supplier notifications.** Leave `SUPPLIER_NOTIFY_WEBHOOK_URL` empty unless an authorized destination has been provisioned. Test the rejection workflow with a controlled recipient first. A Copilot draft is never a send action.

## Recover a failed invoice

Check the invoice, correlation ID, workflow execution and linked dead-letter event together. Repair transient provider or queue connectivity before requesting replay. Only an unresolved, retryable invoice event can be replayed. A two-minute lease guards concurrent requests. A successful dispatch alone does not resolve an incident. Check the persisted invoice status and the event's resolution timestamp. A second replay of a resolved event is rejected. Invalid totals and unlinked infrastructure incidents require investigation. Correct the source document or configuration instead of repeatedly dispatching it.

Run the [verification commands](../README.md#verification) after changes. For concurrent duplicate and allocation tests, use `python -m evals.check_concurrency` in `backend/` with `DATABASE_URL` pointing to a disposable PostgreSQL database where the test account can create schemas. The check creates and removes its own temporary schema. Never point tests at live accounting records.
