from __future__ import annotations

import hashlib
import hmac
import os
import time
from datetime import datetime, timedelta, timezone

from fastapi import Header, HTTPException, Request

from . import db
from .config import INTERNAL_TOKEN

PBKDF_ROUNDS = 120_000


def hash_pin(pin: str, salt: bytes | None = None) -> str:
    salt = salt or os.urandom(16)
    digest = hashlib.pbkdf2_hmac("sha256", pin.encode("utf-8"), salt, PBKDF_ROUNDS)
    return f"{salt.hex()}:{digest.hex()}"


def verify_pin(pin: str, stored: str) -> bool:
    try:
        salt_hex, digest_hex = stored.split(":", 1)
    except ValueError:
        return False
    digest = hashlib.pbkdf2_hmac("sha256", pin.encode("utf-8"), bytes.fromhex(salt_hex), PBKDF_ROUNDS)
    return hmac.compare_digest(digest.hex(), digest_hex)


def _recent_failures() -> int:
    cutoff = (datetime.now(timezone.utc) - timedelta(minutes=10)).isoformat()
    with db.tx() as conn:
        row = conn.execute(
            "SELECT COUNT(*) AS n FROM pin_attempts WHERE success = 0 AND created_at >= ?",
            (cutoff,),
        ).fetchone()
        return int(row["n"])


def record_pin_attempt(success: bool) -> None:
    with db.tx() as conn:
        conn.execute(
            "INSERT INTO pin_attempts(created_at, success) VALUES (?, ?)",
            (db.utcnow(), 1 if success else 0),
        )


def require_parent(x_parent_pin: str | None = Header(default=None, alias="X-Parent-Pin")) -> None:
    stored = db.get_setting("parent_pin_hash")
    if not stored:
        raise HTTPException(403, "Parent PIN is not set")
    if _recent_failures() >= 8:
        raise HTTPException(429, "Too many PIN attempts. Wait a few minutes.")
    if not x_parent_pin or not verify_pin(x_parent_pin, stored):
        record_pin_attempt(False)
        time.sleep(0.2)
        raise HTTPException(401, "Invalid parent PIN")
    record_pin_attempt(True)


def require_internal(request: Request) -> None:
    token = request.headers.get("X-Internal-Token", "")
    if not hmac.compare_digest(token, INTERNAL_TOKEN):
        raise HTTPException(401, "Internal API token required")


def sanitize_text(value: str, limit: int = 8000) -> str:
    cleaned = value.replace("\x00", "")
    return cleaned[:limit]
