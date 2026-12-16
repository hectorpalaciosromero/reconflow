$ErrorActionPreference = "Stop"

docker compose exec -T n8n-main n8n import:workflow --separate --input=/opt/reconflow/workflows
if ($LASTEXITCODE -ne 0) { throw "Unable to import workflows" }
foreach ($workflow in @("04-dlq-error-handler", "02-three-way-match-notify", "03-hitl-decision-callback", "01-invoice-ingestion")) {
    docker compose exec -T n8n-main n8n publish:workflow --id=$workflow
    if ($LASTEXITCODE -ne 0) { throw "Unable to activate $workflow" }
}
$dbUser = (docker compose exec -T postgres printenv POSTGRES_USER).Trim()
$dbName = (docker compose exec -T postgres printenv POSTGRES_DB).Trim()
$query = 'SELECT count(DISTINCT "webhookPath") FROM n8n.webhook_entity WHERE "webhookPath" IN (''reconflow-ingest'',''reconflow-match'',''reconflow-hitl-callback'');'
for ($attempt = 0; $attempt -lt 30; $attempt++) {
    $registered = ($query | docker compose exec -T postgres psql -U $dbUser -d $dbName -At)
    if ($LASTEXITCODE -eq 0 -and "$registered".Trim() -eq '3') {
        Write-Host "Four workflows activated. All three webhooks are registered."
        return
    }
    Start-Sleep -Seconds 2
}
throw "Timed out waiting for n8n webhooks. Check the n8n-main logs."
