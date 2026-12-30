from __future__ import annotations

import hashlib
import json
import shutil
import uuid
from pathlib import Path
from typing import Any

from . import db, ollama_client, qdrant_store
from .chunker import chunk_section
from .config import BOOKS_DIR, COLLECTION, CPU_OCR, EMBED_BATCH, PAGES_DIR
from .gpu import SCHEDULER
from .parser import file_hash, parse_file, split_sections
from .planner import PRACTICE, save_heuristic_plan


def ensure_dirs() -> None:
    BOOKS_DIR.mkdir(parents=True, exist_ok=True)
    PAGES_DIR.mkdir(parents=True, exist_ok=True)


def list_subjects() -> list[dict[str, Any]]:
    with db.tx() as conn:
        subjects = db.rows(conn.execute("SELECT * FROM subjects ORDER BY user_defined, name"))
        for subject in subjects:
            chapters = db.rows(
                conn.execute(
                    """
                    SELECT c.id, c.number, c.title, c.status, b.title AS book_title, b.edition
                    FROM chapters c JOIN books b ON b.id = c.book_id
                    WHERE b.subject_id = ?
                    ORDER BY b.title, c.number
                    """,
                    (subject["id"],),
                )
            )
            # Sample chapters are only shown until a real book is added for the subject.
            real = [ch for ch in chapters if ch["edition"] != "demo-1" and ch["status"] in {"indexed", "planned", "ready", "indexed-local"}]
            if real:
                chapters = [ch for ch in chapters if ch["edition"] != "demo-1"]
            subject["chapters"] = chapters
            subject["indexed"] = any(ch["status"] in {"indexed", "planned", "ready", "indexed-local"} for ch in chapters)
        return subjects


def import_document(
    *,
    stored_path: Path,
    original_name: str,
    grade: str,
    subject_id: str,
    book_title: str,
    edition: str,
    language: str,
    chapter_number: int,
    chapter_title: str,
    pasted_text: str | None = None,
) -> dict[str, Any]:
    ensure_dirs()
    digest = hashlib.sha256(pasted_text.encode("utf-8")).hexdigest() if pasted_text else file_hash(stored_path)
    with db.tx() as conn:
        if not conn.execute("SELECT 1 FROM subjects WHERE id = ?", (subject_id,)).fetchone():
            raise ValueError(f"Unknown subject: {subject_id}")
        dup = conn.execute("SELECT id FROM books WHERE file_hash = ?", (digest,)).fetchone()
        if dup:
            chapter = conn.execute(
                "SELECT id FROM chapters WHERE book_id = ? AND number = ?",
                (dup["id"], chapter_number),
            ).fetchone()
            return {"duplicate": True, "book_id": dup["id"], "chapter_id": chapter["id"] if chapter else None}

    book_id = str(uuid.uuid4())
    chapter_id = str(uuid.uuid4())
    dest = BOOKS_DIR / f"{book_id}_{Path(original_name).name}"
    if pasted_text:
        dest = BOOKS_DIR / f"{book_id}.txt"
        dest.write_text(pasted_text, encoding="utf-8")
    else:
        shutil.copy2(stored_path, dest)

    pages = parse_file(dest)
    scan_pages = [p["page_number"] for p in pages if "scan" in p.get("flags", [])]
    sections = split_sections(pages, chapter_title)

    with db.tx() as conn:
        conn.execute(
            """
            INSERT INTO books(id, subject_id, title, edition, grade, language, file_hash, source_path, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (book_id, subject_id, book_title, edition, grade, language, digest, str(dest), db.utcnow()),
        )
        conn.execute(
            """
            INSERT INTO chapters(id, book_id, number, title, status, estimated_minutes, plan_version)
            VALUES (?, ?, ?, ?, ?, ?, 0)
            """,
            (chapter_id, book_id, chapter_number, chapter_title, "preview", 25),
        )
        for page in pages:
            conn.execute(
                "INSERT INTO pages(id, chapter_id, page_number, text, image_path, flags) VALUES (?, ?, ?, ?, ?, ?)",
                (
                    str(uuid.uuid4()),
                    chapter_id,
                    page["page_number"],
                    page["text"],
                    None,
                    json.dumps(page.get("flags") or []),
                ),
            )
        for i, section in enumerate(sections, start=1):
            conn.execute(
                """
                INSERT INTO sections(id, chapter_id, ordinal, heading, body, page_start, page_end, mapped)
                VALUES (?, ?, ?, ?, ?, ?, ?, 0)
                """,
                (
                    str(uuid.uuid4()),
                    chapter_id,
                    i,
                    section["heading"],
                    section["body"],
                    section["page_start"],
                    section["page_end"],
                ),
            )
    job_id = str(uuid.uuid4())
    with db.tx() as conn:
        conn.execute(
            """
            INSERT INTO jobs(id, kind, status, document_id, chapter_id, progress, error, payload, created_at, updated_at)
            VALUES (?, 'ingest', 'preview', ?, ?, 0.2, NULL, ?, ?, ?)
            """,
            (
                job_id,
                book_id,
                chapter_id,
                json.dumps({"scan_pages": scan_pages, "ocr_available": True, "cpu_ocr_opt_in": CPU_OCR}),
                db.utcnow(),
                db.utcnow(),
            ),
        )
    return {
        "duplicate": False,
        "book_id": book_id,
        "chapter_id": chapter_id,
        "job_id": job_id,
        "pages": pages,
        "sections": sections,
        "scan_pages": scan_pages,
        "needs_ocr": bool(scan_pages),
    }


def preview(chapter_id: str) -> dict[str, Any]:
    with db.tx() as conn:
        chapter = db.row_to_dict(conn.execute("SELECT * FROM chapters WHERE id = ?", (chapter_id,)).fetchone())
        pages = db.rows(conn.execute("SELECT page_number, text, flags FROM pages WHERE chapter_id = ? ORDER BY page_number", (chapter_id,)))
        sections = db.rows(conn.execute("SELECT id, ordinal, heading, page_start, page_end, mapped FROM sections WHERE chapter_id = ? ORDER BY ordinal", (chapter_id,)))
    return {"chapter": chapter, "pages": pages, "sections": sections}


def approve_and_index(chapter_id: str) -> dict[str, Any]:
    with db.tx() as conn:
        chapter = conn.execute(
            """
            SELECT c.*, b.grade, b.language, b.edition, b.subject_id, b.title AS book_title
            FROM chapters c JOIN books b ON b.id = c.book_id WHERE c.id = ?
            """,
            (chapter_id,),
        ).fetchone()
        sections = db.rows(conn.execute("SELECT * FROM sections WHERE chapter_id = ? ORDER BY ordinal", (chapter_id,)))
    if not chapter:
        raise KeyError("chapter missing")
    chunks: list[dict[str, Any]] = []
    ordinal = 1
    for section in sections:
        produced = chunk_section(
            section,
            chapter_id=chapter_id,
            book_version=chapter["edition"] or "1",
            subject=chapter["subject_id"],
            grade=chapter["grade"],
            language=chapter["language"],
            start_ordinal=ordinal,
        )
        chunks.extend(produced)
        ordinal += len(produced)

    with db.tx() as conn:
        old = db.rows(conn.execute("SELECT id FROM chunks WHERE chapter_id = ?", (chapter_id,)))
        conn.execute("DELETE FROM chunks WHERE chapter_id = ?", (chapter_id,))
        conn.execute("DELETE FROM chunks_fts WHERE chapter_id = ?", (chapter_id,))
        for chunk in chunks:
            conn.execute(
                """
                INSERT INTO chunks(id, chapter_id, section_id, ordinal, text, page_start, page_end, heading, language,
                                   book_version, subject, grade, access_scope, content_hash, token_estimate)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    chunk["id"],
                    chunk["chapter_id"],
                    chunk["section_id"],
                    chunk["ordinal"],
                    chunk["text"],
                    chunk["page_start"],
                    chunk["page_end"],
                    chunk["heading"],
                    chunk["language"],
                    chunk["book_version"],
                    chunk["subject"],
                    chunk["grade"],
                    chunk["access_scope"],
                    chunk["content_hash"],
                    chunk["token_estimate"],
                ),
            )
            conn.execute(
                "INSERT INTO chunks_fts(chunk_id, chapter_id, text, heading) VALUES (?, ?, ?, ?)",
                (chunk["id"], chapter_id, chunk["text"], chunk["heading"] or ""),
            )
        conn.execute("UPDATE chapters SET status = 'indexing' WHERE id = ?", (chapter_id,))

    try:
        qdrant_store.delete_chapter(chapter_id)
    except Exception:
        pass

    dim = None
    indexed = 0
    embed_error = None
    try:
        for i in range(0, len(chunks), EMBED_BATCH):
            batch = chunks[i : i + EMBED_BATCH]
            vectors = SCHEDULER.run("embed-index", lambda b=batch: ollama_client.embed([c["text"] for c in b]))
            if not vectors:
                raise RuntimeError("Empty embeddings")
            dim = len(vectors[0])
            qdrant_store.ensure_collection(dim)
            points = []
            for chunk, vector in zip(batch, vectors):
                points.append(
                    {
                        "id": chunk["id"],
                        "vector": vector,
                        "payload": {**chunk, "chunk_id": chunk["id"], "book_id": chapter["book_id"]},
                    }
                )
            qdrant_store.upsert(points)
            indexed += len(points)
    except Exception as exc:
        embed_error = str(exc)

    plan = save_heuristic_plan(chapter_id)
    status = "ready" if embed_error is None else "indexed-local"
    with db.tx() as conn:
        conn.execute(
            "UPDATE chapters SET status = ?, plan_version = ? WHERE id = ?",
            (status, plan["version"], chapter_id),
        )
        conn.execute("UPDATE sections SET mapped = 1 WHERE chapter_id = ? AND mapped != ?", (chapter_id, PRACTICE))
    return {
        "chapter_id": chapter_id,
        "chunks": len(chunks),
        "indexed": indexed,
        "collection": COLLECTION,
        "embed_error": embed_error,
        "plan": plan,
        "status": status,
    }


def delete_chapter(chapter_id: str) -> None:
    with db.tx() as conn:
        conn.execute("DELETE FROM chunks_fts WHERE chapter_id = ?", (chapter_id,))
        conn.execute("DELETE FROM chunks WHERE chapter_id = ?", (chapter_id,))
        conn.execute("DELETE FROM sections WHERE chapter_id = ?", (chapter_id,))
        conn.execute("DELETE FROM pages WHERE chapter_id = ?", (chapter_id,))
        conn.execute("DELETE FROM teacher_keys WHERE chapter_id = ?", (chapter_id,))
        conn.execute("DELETE FROM lesson_plans WHERE chapter_id = ?", (chapter_id,))
        conn.execute("DELETE FROM progress WHERE chapter_id = ?", (chapter_id,))
        conn.execute("DELETE FROM chapters WHERE id = ?", (chapter_id,))
    try:
        qdrant_store.delete_chapter(chapter_id)
    except Exception:
        pass
    chapter_pages = PAGES_DIR / chapter_id
    if chapter_pages.exists():
        shutil.rmtree(chapter_pages)
