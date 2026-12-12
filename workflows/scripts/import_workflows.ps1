$ErrorActionPreference = "Stop"

docker compose exec -T n8n-main n8n import:workflow --separate --input=/opt/reconflow/workflows
docker compose exec -T n8n-main n8n publish:workflow --id=01-invoice-ingestion
docker compose exec -T n8n-main n8n publish:workflow --id=02-three-way-match-notify
docker compose exec -T n8n-main n8n publish:workflow --id=03-hitl-decision-callback
Write-Host "Imported and published ReconFlow workflows in n8n-main (http://localhost:5678)."
