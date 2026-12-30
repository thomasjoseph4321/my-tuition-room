"""Optional OpenAI connection for doubts the textbook cannot answer."""
from __future__ import annotations

import json
import logging
import os
import re
import threading
import time
from datetime import date
from typing import Any

import httpx

from . import db
from .config import DATA_DIR
from .prompts import load_prompt

log = logging.getLogger("tuition")

BASE_URL = os.environ.get("TUITION_OPENAI_BASE_URL", "https://api.openai.com/v1").rstrip("/")
KEY_FILE = DATA_DIR / "secrets" / "openai.key"
MODELS = {
    "gpt-6.2-sol": "GPT-6.2 Sol (recommended)",
    "gpt-6.1-terra": "GPT-6.1 Terra (half the cost)",
    "gpt-6-luna": "GPT-6 Luna (cheapest)",
    "gpt-6.3-astra": "GPT-6.3 Astra (strongest, about 4 times the cost)",
}
DEFAULT_MODEL = "gpt-6.2-sol"
DEFAULT_LIMIT = 30
_lock = threading.Lock()
_paused_until = 0.0


class CloudError(RuntimeError):
    """Message is safe to show to a parent."""


def _key() -> str:
    try:
        return KEY_FILE.read_text().strip()
    except OSError:
        return os.environ.get("OPENAI_API_KEY", "").strip()


def _settings() -> dict[str, Any]:
    try:
        s = json.loads(db.get_setting("cloud") or "{}")
    except ValueError:
        s = {}
    return {"enabled": bool(s.get("enabled", True)), "model": s.get("model") if s.get("model") in MODELS else DEFAULT_MODEL,
            "daily_limit": int(s.get("daily_limit", DEFAULT_LIMIT))}


def _usage() -> dict[str, Any]:
    try:
        u = json.loads(db.get_setting("cloud_usage") or "{}")
    except ValueError:
        u = {}
    today = date.today().isoformat()
    return {"day": today, "count": int(u.get("count", 0)) if u.get("day") == today else 0,
            "error": u.get("error", ""), "recent": u.get("recent", [])}


def _record(question: str = "", error: str = "", counted: bool = False) -> None:
    with _lock:
        u = _usage()
        u["count"] += int(counted)
        u["error"] = error
        if question:
            u["recent"] = [{"at": db.utcnow(), "question": question[:200]}, *u["recent"]][:15]
        db.set_setting("cloud_usage", json.dumps(u, ensure_ascii=False))


def status() -> dict[str, Any]:
    u = _usage()
    return {**_settings(), "connected": bool(_key()), "from_env": not KEY_FILE.exists() and bool(_key()),
            "used_today": u["count"], "last_error": u["error"], "recent": u["recent"],
            "models": [{"id": k, "label": v} for k, v in MODELS.items()]}


def available() -> bool:
    if not _key() or time.monotonic() < _paused_until:
        return False
    s = _settings()
    return s["enabled"] and _usage()["count"] < s["daily_limit"]


def _post(key: str, body: dict[str, Any], timeout: float = 45) -> dict[str, Any]:
    try:
        with httpx.Client(timeout=httpx.Timeout(timeout, connect=6)) as client:
            res = client.post(f"{BASE_URL}/responses", json=body, headers={"Authorization": f"Bearer {key}"})
    except httpx.TimeoutException:
        raise CloudError("OpenAI took too long to answer.") from None
    except httpx.HTTPError:
        raise CloudError("Could not reach OpenAI. Check the internet connection.") from None
    try:
        data = res.json()
    except ValueError:
        data = {}
    if res.status_code >= 400:
        err = data.get("error") if isinstance(data, dict) else None
        err = err if isinstance(err, dict) else {}
        code = str(err.get("code") or err.get("type") or "")
        # OpenAI's own 401 text quotes part of the key, so it is never passed on.
        if res.status_code == 401:
            raise CloudError("OpenAI did not accept this API key.")
        if "quota" in code or "billing" in code or "credit" in code or "spend" in code:
            raise CloudError("The OpenAI account has no credit left. Add credit in OpenAI billing.")
        if res.status_code == 429:
            raise CloudError("OpenAI is limiting requests right now. Try again shortly.")
        if res.status_code in (403, 404) or code == "model_not_found":
            raise CloudError("This API key cannot use the chosen model. Try another model.")
        log.warning("OpenAI error %s %s", res.status_code, code)
        raise CloudError(f"OpenAI returned an error ({res.status_code}).")
    return data if isinstance(data, dict) else {}


def _output(data: dict[str, Any]) -> str:
    parts = [c.get("text", "") for item in data.get("output") or [] if item.get("type") == "message"
             for c in item.get("content") or [] if c.get("type") == "output_text"]
    return "".join(parts).strip()


def configure(api_key: str = "", enabled: bool = True, model: str = DEFAULT_MODEL, daily_limit: int = DEFAULT_LIMIT) -> dict[str, Any]:
    global _paused_until
    if model not in MODELS:
        raise CloudError("Choose one of the listed models.")
    if not 1 <= daily_limit <= 500:
        raise CloudError("The daily limit must be between 1 and 500.")
    api_key = api_key.strip()
    if api_key and not re.fullmatch(r"[A-Za-z0-9_\-.]{20,400}", api_key):
        raise CloudError("That does not look like an OpenAI API key. Copy the whole key and try again.")
    key = api_key or _key()
    if not key:
        raise CloudError("Paste your OpenAI API key first.")
    if api_key or (enabled and (model != _settings()["model"] or _usage()["error"])):
        # A tiny real request proves the key, the credit and access to the model.
        _post(key, {"model": model, "input": "Reply with OK.", "reasoning": {"effort": "low"}, "max_output_tokens": 64, "store": False}, 30)
        _record()
    if api_key:
        KEY_FILE.parent.mkdir(parents=True, exist_ok=True)
        os.chmod(KEY_FILE.parent, 0o700)
        fd = os.open(KEY_FILE, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w") as f:
            f.write(api_key)
    db.set_setting("cloud", json.dumps({"enabled": enabled, "model": model, "daily_limit": daily_limit}))
    _paused_until = 0.0
    return status()


def disconnect() -> dict[str, Any]:
    KEY_FILE.unlink(missing_ok=True)
    db.set_setting("cloud", json.dumps({**_settings(), "enabled": False}))
    _record()
    return status()


def scrub(text: str, name: str = "") -> str:
    """Keep obvious personal details on this computer."""
    text = re.sub(r"[\w.+-]+@[\w-]+\.[\w.]+", "[email]", text)
    text = re.sub(r"(?<![\d.])(?:\+?91[\s-]?)?[6-9]\d{4}[\s-]?\d{5}(?!\.?\d)", "[phone]", text)
    name = name.strip()
    if len(name) >= 3 and name.lower() != "student":
        text = re.sub(rf"\b{re.escape(name)}\b", "the student", text, flags=re.I)
    return text


def _plain(text: str) -> str:
    text = re.sub(r"(?<=[\d)])\s*\*\s*(?=[\d(])", " × ", text)
    text = re.sub(r"[*#`]+", "", text)
    text = re.sub(r"^\s*[-•]\s+", "", text, flags=re.M)
    return re.sub(r"\s+", " ", text).strip()


_MIXED = ("\nAlso give mixed: the same answer retold the way Kerala teachers speak to CBSE students, in simple everyday spoken Malayalam "
          "written in Malayalam script (never in English letters), with every subject term kept in English letters. "
          "Example of the style: രണ്ട് sides-ഉം equal ആയ ഒരു statement ആണ് equation. Example ആയി, 2x = 10 ആണെങ്കിൽ x = 5 ആണ്. Attach Malayalam endings with a hyphen, as in equation-ന്റെ. "
          "Copy every number and formula unchanged. Write answer in English.")


def ask(context: str, question: str, mixed: bool = False) -> dict[str, str] | None:
    """Answer one doubt, or return None so the local teacher carries on."""
    global _paused_until
    if not available():
        return None
    fields = ["answer", "mixed"] if mixed else ["answer"]
    body = {
        "model": _settings()["model"],
        "instructions": load_prompt("cloud_doubt") + (_MIXED if mixed else ""),
        "input": f"{context}\n\nThe child asks: {question[:1000]}",
        "reasoning": {"effort": "low"},
        "max_output_tokens": 4000,
        "store": False,
        "text": {"format": {"type": "json_schema", "name": "doubt_answer", "strict": True, "schema": {
            "type": "object", "properties": {f: {"type": "string"} for f in fields}, "required": fields, "additionalProperties": False}}},
    }
    try:
        data = _post(_key(), body)
        try:
            out = json.loads(_output(data))
            out = {f: _plain(str(out.get(f) or "")) for f in fields}
        except (ValueError, AttributeError):
            out = {}
        if not out.get("answer"):
            _record(error="OpenAI gave no usable answer to the last question.", counted=True)
            return None
    except CloudError as exc:
        log.warning("Cloud answer failed: %s", exc)
        _record(error=str(exc))
        _paused_until = time.monotonic() + 60  # Do not make the child wait on every question.
        return None
    _record(question, counted=True)
    return out
