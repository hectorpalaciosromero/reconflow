"""Start a disposable, loopback-only API with the sample valve invoice. Run from backend/."""
import argparse
import os
from pathlib import Path
import secrets
from tempfile import TemporaryDirectory


def run(port: int) -> None:
    backend = Path(__file__).resolve().parents[1]
    previous = Path.cwd()
    with TemporaryDirectory(prefix="reconflow-demo-") as directory:
        os.chdir(directory)
        try:
            # Ignore any real service credentials and database URLs inherited by the process.
            os.environ.update(
                APP_ENV="development", DATABASE_URL="sqlite+pysqlite:///./demo.db",
                HMAC_SECRET=secrets.token_urlsafe(48), REDIS_URL="", STORAGE_BACKEND="local",
                LOCAL_STORAGE_PATH=str(Path(directory) / "storage"), REVIEWERS="{}",
                N8N_WEBHOOK_BASE_URL="", GEMINI_API_KEY="", COPILOT_GEMINI_ENABLED="false",
                TELEGRAM_WEBHOOK_SECRET="", TELEGRAM_CHAT_ID="", WORKFLOW_API_KEY="",
                AUTO_APPROVE_MAX_AMOUNT="5000", RECONCILIATION_TOLERANCE_PCT="1",
            )
            import uvicorn
            from fastapi.testclient import TestClient
            from app.database import SessionLocal, engine
            from app.main import app
            from app.models import Base
            from app.seed import seed_reference_data

            Base.metadata.create_all(engine)
            with SessionLocal() as db:
                seed_reference_data(db)
            with TestClient(app) as client:
                sample = backend.parent / "samples" / "05_receipt_review.xml"
                result = client.post("/api/v1/ingest", files={
                    "file": (sample.name, sample.read_bytes(), "application/xml")
                }, data={"dispatch_workflow": "false"})
                result.raise_for_status()
                uid = result.json()["invoice_id"]
                match = client.post("/api/v1/reconcile/" + uid)
                match.raise_for_status()
                if match.json()["status"] != "NEEDS_REVIEW":
                    raise RuntimeError("Unexpected demo fixture")
                print("Disposable invoice ID", uid, flush=True)
            try:
                uvicorn.run(app, host="127.0.0.1", port=port, log_level="warning")
            finally:
                engine.dispose()
        finally:
            os.chdir(previous)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=18762)
    run(parser.parse_args().port)
