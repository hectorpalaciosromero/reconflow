#!/bin/sh
set -e

docker compose exec -T n8n-main n8n import:workflow --separate --input=/opt/reconflow/workflows
docker compose exec -T n8n-main n8n publish:workflow --id=04-dlq-error-handler
docker compose exec -T n8n-main n8n publish:workflow --id=02-three-way-match-notify
docker compose exec -T n8n-main n8n publish:workflow --id=03-hitl-decision-callback
docker compose exec -T n8n-main n8n publish:workflow --id=01-invoice-ingestion
db_user=$(docker compose exec -T postgres printenv POSTGRES_USER)
db_name=$(docker compose exec -T postgres printenv POSTGRES_DB)
query="SELECT count(DISTINCT \"webhookPath\") FROM n8n.webhook_entity WHERE \"webhookPath\" IN ('reconflow-ingest','reconflow-match','reconflow-hitl-callback')"
attempt=0
while [ "$attempt" -lt 30 ]; do
    if [ "$(docker compose exec -T postgres psql -U "$db_user" -d "$db_name" -Atc "$query")" = 3 ]; then
        echo "Four workflows activated. All three webhooks are registered."
        exit 0
    fi
    attempt=$((attempt + 1))
    sleep 2
done
echo "Timed out waiting for n8n webhooks. Check the n8n-main logs." >&2
exit 1
