import logging
from typing import Any

import httpx

from app.config import Settings

logger = logging.getLogger(__name__)


async def dispatch_to_n8n(
    *,
    settings: Settings,
    payload: dict[str, Any],
    correlation_id: str,
) -> bool:
    base = settings.n8n_webhook_base_url.strip().rstrip("/")
    if not base:
        return False

    path = settings.n8n_ingest_webhook_path.strip().lstrip("/")
    url = f"{base}/{path}"
    try:
        headers = {"X-Correlation-ID": correlation_id}
        if settings.workflow_api_key:
            headers["Authorization"] = "Bearer " + settings.workflow_api_key
        async with httpx.AsyncClient(timeout=80.0, trust_env=False) as client:
            response = await client.post(
                url,
                json=payload,
                headers=headers,
            )
            return 200 <= response.status_code < 300
    except httpx.HTTPError as exc:
        logger.warning("Failed dispatching Claim-Check payload to n8n (%s): %s", url, exc)
        return False
