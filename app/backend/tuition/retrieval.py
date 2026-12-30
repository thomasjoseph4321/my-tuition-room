from __future__ import annotations

import re
from typing import Any

from . import db, ollama_client, qdrant_store
from .gpu import SCHEDULER


def keyword_search(chapter_id: str, query: str, limit: int = 6) -> list[dict[str, Any]]:
    tokens = [token for token in re.findall(r"[\w\u0900-\u0D7F]+", query, flags=re.UNICODE) if token]
    q = " OR ".join(f'"{t}"' for t in tokens)
    if not q:
        return []
    with db.tx() as conn:
        try:
            found = db.rows(
                conn.execute(
                    """
                    SELECT c.* FROM chunks_fts f
                    JOIN chunks c ON c.id = f.chunk_id
                    WHERE chunks_fts MATCH ? AND f.chapter_id = ?
                    ORDER BY f.rank
                    LIMIT ?
                    """,
                    (q, chapter_id, limit),
                )
            )
        except Exception:
            found = db.rows(
                conn.execute(
                    "SELECT * FROM chunks WHERE chapter_id = ? AND text LIKE ? LIMIT ?",
                    (chapter_id, f"%{query[:80]}%", limit),
                )
            )
    return found


def chapter_meta(chapter_id: str) -> dict[str, Any]:
    with db.tx() as conn:
        row = conn.execute(
            """
            SELECT c.*, b.grade, b.language, b.edition, b.title AS book_title, b.subject_id, b.id AS book_id
            FROM chapters c JOIN books b ON b.id = c.book_id
            WHERE c.id = ?
            """,
            (chapter_id,),
        ).fetchone()
    if not row:
        raise KeyError("Chapter not found")
    return db.row_to_dict(row)  # type: ignore[return-value]


def assigned_passages(chapter_id: str, evidence_ids: list[str]) -> list[dict[str, Any]]:
    if not evidence_ids:
        with db.tx() as conn:
            return db.rows(
                conn.execute(
                    "SELECT * FROM chunks WHERE chapter_id = ? ORDER BY ordinal LIMIT 4",
                    (chapter_id,),
                )
            )
    placeholders = ",".join("?" for _ in evidence_ids)
    with db.tx() as conn:
        rows = db.rows(
            conn.execute(
                f"SELECT * FROM chunks WHERE chapter_id = ? AND id IN ({placeholders})",
                [chapter_id, *evidence_ids],
            )
        )
        nearby = db.rows(
            conn.execute(
                "SELECT * FROM chunks WHERE chapter_id = ? ORDER BY ordinal",
                (chapter_id,),
            )
        )
    by_id = {r["id"]: r for r in nearby}
    extra: list[dict[str, Any]] = []
    for row in rows:
        extra.append(row)
        idx = next((i for i, item in enumerate(nearby) if item["id"] == row["id"]), None)
        if idx is not None:
            if idx > 0:
                extra.append(nearby[idx - 1])
            if idx + 1 < len(nearby):
                extra.append(nearby[idx + 1])
    # Deduplicate while preserving order
    seen = set()
    ordered = []
    for item in extra:
        if item["id"] not in seen:
            seen.add(item["id"])
            ordered.append(item)
    return ordered


def lesson_passages(chapter_id: str, evidence_ids: list[str]) -> list[dict[str, Any]]:
    """Only the passages assigned to this lesson step, in book order."""
    if not evidence_ids:
        return []
    placeholders = ",".join("?" for _ in evidence_ids)
    with db.tx() as conn:
        return db.rows(conn.execute(
            f"SELECT * FROM chunks WHERE chapter_id = ? AND id IN ({placeholders}) ORDER BY ordinal",
            [chapter_id, *evidence_ids],
        ))


def chapter_is_scanned(chapter_id: str) -> bool:
    with db.tx() as conn:
        return bool(conn.execute("SELECT 1 FROM pages WHERE chapter_id = ? AND flags LIKE '%ocr%' LIMIT 1", (chapter_id,)).fetchone())


def chapter_chunks(chapter_id: str) -> list[dict[str, Any]]:
    with db.tx() as conn:
        return db.rows(conn.execute("SELECT * FROM chunks WHERE chapter_id = ? ORDER BY ordinal", (chapter_id,)))


def fuse_doubt(chapter_id: str, query: str) -> dict[str, Any]:
    meta = chapter_meta(chapter_id)
    keyword_hits = keyword_search(chapter_id, query)
    vector_hits: list[dict[str, Any]] = []
    embed_error = None
    try:
        def _embed_and_search() -> list[dict[str, Any]]:
            vectors = ollama_client.embed([query])
            if not vectors:
                return []
            return qdrant_store.search(
                vectors[0],
                chapter_id=chapter_id,
                grade=str(meta["grade"]),
                book_version=str(meta["edition"] or "1"),
            )

        # The embedding model stays loaded beside the teacher model.
        if qdrant_store.has_points(chapter_id):
            vector_hits = SCHEDULER.run("embed-doubt", _embed_and_search)
    except Exception as exc:
        embed_error = str(exc)

    scores: dict[str, dict[str, Any]] = {}
    for rank, hit in enumerate(vector_hits):
        payload = hit.get("payload") or {}
        cid = payload.get("chunk_id") or hit.get("id")
        scores[str(cid)] = {
            "chunk_id": cid,
            "text": payload.get("text"),
            "page_start": payload.get("page_start"),
            "heading": payload.get("heading"),
            "score": 1.0 / (rank + 1),
        }
    for rank, hit in enumerate(keyword_hits):
        cid = hit["id"]
        entry = scores.setdefault(
            cid,
            {
                "chunk_id": cid,
                "text": hit["text"],
                "page_start": hit["page_start"],
                "heading": hit["heading"],
                "score": 0.0,
            },
        )
        entry["score"] += 1.0 / (rank + 1)
        entry["text"] = entry.get("text") or hit["text"]
    ranked = sorted(scores.values(), key=lambda x: x["score"], reverse=True)
    sufficient = bool(ranked) and ranked[0]["score"] >= 0.3
    return {
        "sufficient": sufficient,
        "passages": ranked[:6],
        "embed_error": embed_error,
        "fallback_page": ranked[0]["page_start"] if ranked else None,
    }


def validate_source_ids(chapter_id: str, source_ids: list[str]) -> list[str]:
    if not source_ids:
        return []
    placeholders = ",".join("?" for _ in source_ids)
    with db.tx() as conn:
        rows = db.rows(
            conn.execute(
                f"SELECT id FROM chunks WHERE chapter_id = ? AND id IN ({placeholders})",
                [chapter_id, *source_ids],
            )
        )
    allowed = {r["id"] for r in rows}
    return [sid for sid in source_ids if sid in allowed]
