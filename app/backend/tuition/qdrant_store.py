from __future__ import annotations

import uuid
from typing import Any

import httpx

from .config import COLLECTION, QDRANT_URL


def _client() -> httpx.Client:
    return httpx.Client(base_url=QDRANT_URL, timeout=30.0)


def healthy() -> bool:
    try:
        with _client() as client:
            res = client.get("/readyz")
            return res.status_code < 500
    except Exception:
        return False


def ensure_collection(dim: int, name: str = COLLECTION) -> None:
    with _client() as client:
        existing = client.get(f"/collections/{name}")
        if existing.status_code == 200:
            return
        body = {
            "vectors": {"size": dim, "distance": "Cosine", "memory": "cold"},
            "hnsw_config": {"m": 16, "ef_construct": 64, "on_disk": True},
            "payload": {"memory": "cold"},
            "optimizers_config": {"indexing_threshold": 200, "default_segment_number": 1},
        }
        res = client.put(f"/collections/{name}", json=body)
        res.raise_for_status()
        for field, schema in {
            "chapter_id": "keyword",
            "book_id": "keyword",
            "subject": "keyword",
            "grade": "keyword",
            "language": "keyword",
            "book_version": "keyword",
            "access_scope": "keyword",
        }.items():
            client.put(
                f"/collections/{name}/index",
                json={"field_name": field, "field_schema": schema},
            )


def _point_id(value: Any) -> Any:
    """Qdrant only accepts integer or UUID ids; the chunk id stays in the payload."""
    if isinstance(value, int):
        return value
    try:
        return str(uuid.UUID(str(value)))
    except ValueError:
        return str(uuid.uuid5(uuid.NAMESPACE_URL, f"tuition-chunk:{value}"))


def upsert(points: list[dict[str, Any]], name: str = COLLECTION) -> None:
    if not points:
        return
    points = [{**p, "id": _point_id(p["id"])} for p in points]
    with _client() as client:
        res = client.put(f"/collections/{name}/points?wait=true", json={"points": points})
        res.raise_for_status()


def delete_chapter(chapter_id: str, name: str = COLLECTION) -> None:
    with _client() as client:
        client.post(
            f"/collections/{name}/points/delete?wait=true",
            json={"filter": {"must": [{"key": "chapter_id", "match": {"value": chapter_id}}]}},
        )


def search(
    vector: list[float],
    *,
    chapter_id: str,
    grade: str,
    book_version: str,
    limit: int = 6,
    name: str = COLLECTION,
) -> list[dict[str, Any]]:
    body = {
        "vector": vector,
        "limit": limit,
        "with_payload": True,
        "filter": {
            "must": [
                {"key": "chapter_id", "match": {"value": chapter_id}},
                {"key": "grade", "match": {"value": grade}},
                {"key": "book_version", "match": {"value": book_version}},
                {"key": "access_scope", "match": {"value": "student"}},
            ]
        },
    }
    with _client() as client:
        res = client.post(f"/collections/{name}/points/search", json=body)
        res.raise_for_status()
        return res.json().get("result") or []


def has_points(chapter_id: str, name: str = COLLECTION) -> bool:
    """True when the chapter has indexed vectors worth searching."""
    try:
        with httpx.Client(base_url=QDRANT_URL, timeout=3.0) as client:
            res = client.post(
                f"/collections/{name}/points/count",
                json={"filter": {"must": [{"key": "chapter_id", "match": {"value": chapter_id}}]}, "exact": False},
            )
            if res.status_code != 200:
                return False
            return int((res.json().get("result") or {}).get("count") or 0) > 0
    except Exception:
        return False
