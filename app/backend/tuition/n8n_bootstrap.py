from __future__ import annotations

import json
import os
import time
import uuid
from pathlib import Path

import httpx

from .config import N8N_API, N8N_WEBHOOK_TOKEN

WORKFLOW_DIR = Path(os.environ.get("TUITION_N8N_WORKFLOWS", "/n8n-workflows"))


def wait_for_n8n(timeout: float = 90.0) -> bool:
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            with httpx.Client(timeout=3) as client:
                res = client.get(f"{N8N_API}/healthz")
                settings = client.get(f"{N8N_API}/rest/settings")
                if res.status_code == 200 and settings.status_code < 500:
                    return True
        except Exception:
            pass
        time.sleep(2)
    return False


def _owner() -> tuple[str, str]:
    email = os.environ.get("N8N_OWNER_EMAIL", "parent@localhost.local")
    password = os.environ.get("N8N_OWNER_PASSWORD", "change-me-n8n-owner-password")
    return email, password


def ensure_owner() -> None:
    email, password = _owner()
    with httpx.Client(timeout=10, follow_redirects=True) as client:
        try:
            settings = client.get(f"{N8N_API}/rest/settings")
            data = settings.json() if settings.status_code < 500 else {}
        except Exception:
            return
        user_mgmt = (data.get("data") or data).get("userManagement") or {}
        if user_mgmt.get("showSetupOnFirstLoad"):
            client.post(
                f"{N8N_API}/rest/owner/setup",
                json={
                    "email": email,
                    "firstName": "Parent",
                    "lastName": "Local",
                    "password": password,
                },
            )


def _login(client: httpx.Client) -> None:
    email, password = _owner()
    login = client.post(
        f"{N8N_API}/rest/login",
        json={"emailOrLdapLoginId": email, "password": password},
    )
    if login.status_code >= 400:
        raise RuntimeError(f"n8n login failed ({login.status_code})")
    return login


def import_workflows() -> dict:
    if not WORKFLOW_DIR.exists():
        return {"imported": 0, "reason": "workflow dir missing"}
    imported = 0
    errors = []
    browser_id = str(uuid.uuid4())
    with httpx.Client(timeout=20, follow_redirects=True, headers={"browser-id": browser_id}) as client:
        try:
            _login(client)
        except Exception as exc:
            return {"imported": 0, "errors": [str(exc)], "token_configured": bool(N8N_WEBHOOK_TOKEN)}
        existing = {}
        listed = client.get(f"{N8N_API}/rest/workflows")
        if listed.status_code < 400:
            payload = listed.json()
            items = payload.get("data") if isinstance(payload, dict) else payload
            if isinstance(items, list):
                existing = {item.get("name"): item for item in items if isinstance(item, dict)}
        for path in sorted(WORKFLOW_DIR.glob("*.json")):
            payload = json.loads(path.read_text(encoding="utf-8"))
            payload["active"] = True
            try:
                current = existing.get(payload.get("name"))
                if current and current.get("id"):
                    wf_id = current["id"]
                    res = client.patch(
                        f"{N8N_API}/rest/workflows/{wf_id}",
                        json=payload,
                    )
                else:
                    res = client.post(f"{N8N_API}/rest/workflows", json=payload)
                if res.status_code >= 400:
                    errors.append(f"{path.name}: {res.status_code} {res.text[:180]}")
                    continue
                wf = res.json().get("data") or res.json()
                wf_id = wf.get("id")
                version_id = wf.get("versionId")
                if wf_id and not version_id:
                    detail = client.get(f"{N8N_API}/rest/workflows/{wf_id}")
                    detail_wf = detail.json().get("data") or detail.json()
                    version_id = detail_wf.get("versionId") if isinstance(detail_wf, dict) else None
                if wf_id:
                    activated = client.post(
                        f"{N8N_API}/rest/workflows/{wf_id}/activate",
                        json={"versionId": version_id} if version_id else {},
                    )
                    if activated.status_code >= 400:
                        errors.append(
                            f"{path.name}: activate {activated.status_code} {activated.text[:180]}"
                        )
                        continue
                imported += 1
            except Exception as exc:
                errors.append(f"{path.name}: {exc}")
    return {"imported": imported, "errors": errors, "token_configured": bool(N8N_WEBHOOK_TOKEN)}


def bootstrap() -> dict:
    ok = wait_for_n8n()
    if not ok:
        return {"ok": False, "reason": "n8n not ready"}
    ensure_owner()
    result = import_workflows()
    result["ok"] = not result.get("errors")
    return result
