.PHONY: up up-prod down logs import-workflows test lint validate-workflows clean

up:
	docker compose up -d --build

up-prod:
	STORAGE_BACKEND=s3 docker compose --profile prod up -d --build

down:
	docker compose --profile prod down

logs:
	docker compose logs -f --tail=100

import-workflows:
	sh workflows/scripts/import_workflows.sh

test:
	cd backend && pytest -v
	cd frontend && npm test

validate-workflows:
	python workflows/scripts/validate_workflows.py

lint:
	cd frontend && npm run lint && npx tsc --noEmit

clean:
	docker compose --profile prod down -v
