$ErrorActionPreference = "Stop"

docker compose exec -T n8n-main n8n import:workflow --separate --input=/opt/reconflow/workflows
Write-Host "Imported 4 ReconFlow workflows into n8n-main. Activate them in http://localhost:5678 after completing owner setup."
