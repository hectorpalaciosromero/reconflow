"""Run all four ReconFlow reconciliation scenarios against a running backend instance."""

from __future__ import annotations

import argparse
from pathlib import Path
import sys
import urllib.error
import urllib.request
import uuid

SAMPLES_DIR = Path(__file__).resolve().parents[1]


def _multipart_post(url: str, filename: str, content: bytes, content_type: str, corr_id: str) -> tuple[int, str]:
    boundary = f"----ReconFlowBoundary{uuid.uuid4().hex}"
    body = (
        f"--{boundary}\r\n"
        f'Content-Disposition: form-data; name="dispatch_workflow"\r\n\r\nfalse\r\n'
        f"--{boundary}\r\n"
        f'Content-Disposition: form-data; name="file"; filename="{filename}"\r\n'
        f"Content-Type: {content_type}\r\n\r\n"
    ).encode("utf-8") + content + f"\r\n--{boundary}--\r\n".encode("utf-8")

    req = urllib.request.Request(
        url,
        data=body,
        method="POST",
        headers={
            "Content-Type": f"multipart/form-data; boundary={boundary}",
            "X-Correlation-ID": corr_id,
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=15) as res:
            return res.status, res.read().decode("utf-8")
    except urllib.error.HTTPError as err:
        return err.code, err.read().decode("utf-8")


def _json_post(url: str, json_bytes: bytes | None, corr_id: str) -> tuple[int, str]:
    headers = {"X-Correlation-ID": corr_id}
    if json_bytes is not None:
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=json_bytes, method="POST", headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=15) as res:
            return res.status, res.read().decode("utf-8")
    except urllib.error.HTTPError as err:
        return err.code, err.read().decode("utf-8")


def main() -> int:
    import json

    parser = argparse.ArgumentParser(description="Execute ReconFlow sample invoice scenarios")
    parser.add_argument("--base-url", default="http://localhost:8000", help="FastAPI base URL")
    args = parser.parse_args()
    base = args.base_url.rstrip("/")

    xml_path = SAMPLES_DIR / "01_clean_invoice.xml"
    xml_bytes = xml_path.read_bytes()

    print("1) Clean UBL XML -> expect AUTO_APPROVED")
    status, body = _multipart_post(f"{base}/api/v1/ingest", xml_path.name, xml_bytes, "application/xml", "rf-sample-01")
    print(f"   Ingest [{status}]: {body}")
    if status == 201:
        inv_id = json.loads(body)["invoice_id"]
        r_status, r_body = _json_post(f"{base}/api/v1/reconcile/{inv_id}", None, "rf-sample-01")
        print(f"   Reconcile [{r_status}]: {r_body}")

    print("2) Duplicate SHA-256 resubmit -> expect 409 Conflict")
    d_status, d_body = _multipart_post(f"{base}/api/v1/ingest", "duplicate.xml", xml_bytes, "application/xml", "rf-sample-02")
    print(f"   Ingest [{d_status}]: {d_body}")

    pdf_path = SAMPLES_DIR / "02_qty_mismatch_invoice.pdf"
    if pdf_path.exists():
        print("3) 3-Way Quantity Mismatch PDF (100 billed vs 80 received) -> expect NEEDS_REVIEW")
        m_status, m_body = _multipart_post(f"{base}/api/v1/ingest", pdf_path.name, pdf_path.read_bytes(), "application/pdf", "rf-sample-03")
        print(f"   Ingest [{m_status}]: {m_body}")
        if m_status == 201:
            inv_id = json.loads(m_body)["invoice_id"]
            payload = (SAMPLES_DIR / "02_qty_mismatch_payload.json").read_bytes()
            r_status, r_body = _json_post(f"{base}/api/v1/reconcile/{inv_id}", payload, "rf-sample-03")
            print(f"   Reconcile [{r_status}]: {r_body}")

    print("4) Math Hallucination Payload -> expect 422 ProblemDetail")
    fake_pdf = f"%PDF-1.4\n%Sample hallucination {uuid.uuid4()}\n".encode("utf-8")
    h_status, h_body = _multipart_post(f"{base}/api/v1/ingest", "hallucination.pdf", fake_pdf, "application/pdf", "rf-sample-04")
    if h_status == 201:
        inv_id = json.loads(h_body)["invoice_id"]
        bad_payload = (SAMPLES_DIR / "03_math_hallucination_payload.json").read_bytes()
        r_status, r_body = _json_post(f"{base}/api/v1/reconcile/{inv_id}", bad_payload, "rf-sample-04")
        print(f"   Reconcile [{r_status}]: {r_body}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
