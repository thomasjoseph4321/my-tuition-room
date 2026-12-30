from __future__ import annotations

import uuid
from typing import Any

import httpx

from .config import N8N_WEBHOOK_BASE, N8N_WEBHOOK_TOKEN


class N8nError(RuntimeError):
    pass


def invoke(workflow: str, payload: dict[str, Any], timeout: float = 180.0) -> dict[str, Any]:
    body = dict(payload)
    body.setdefault("correlationId", str(uuid.uuid4()))
    body.setdefault("idempotencyKey", body["correlationId"])
    url = f"{N8N_WEBHOOK_BASE.rstrip('/')}/{workflow}"
    headers = {"X-Tuition-Token": N8N_WEBHOOK_TOKEN, "Content-Type": "application/json"}
    try:
        with httpx.Client(timeout=timeout) as client:
            res = client.post(url, json=body, headers=headers)
    except Exception as exc:
        raise N8nError(f"n8n unreachable for {workflow}: {exc}") from exc
    if res.status_code >= 400:
        raise N8nError(f"n8n {workflow} failed ({res.status_code}): {res.text[:400]}")
    try:
        data = res.json()
    except Exception as exc:
        raise N8nError(f"n8n {workflow} returned non-JSON") from exc
    if isinstance(data, list) and data:
        data = data[0]
    if not isinstance(data, dict):
        raise N8nError(f"n8n {workflow} returned unexpected payload")
    return data
