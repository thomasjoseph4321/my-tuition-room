from __future__ import annotations

import json
import uuid
from pathlib import Path

from . import db, library
from .config import FIXTURES_DIR
from .planner import save_heuristic_plan

FIXTURE_BOOKS = [
    {
        "file": "integers.md",
        "keys": "integers.keys.json",
        "subject_id": "math",
        "book_title": "Fixture Mathematics",
        "edition": "demo-1",
        "grade": "7",
        "language": "en",
        "chapter_number": 1,
        "chapter_title": "Integers",
    },
    {
        "file": "plant-nutrition.md",
        "keys": "plant-nutrition.keys.json",
        "subject_id": "science",
        "book_title": "Fixture Science",
        "edition": "demo-1",
        "grade": "7",
        "language": "en",
        "chapter_number": 1,
        "chapter_title": "Nutrition in Plants",
    },
    {
        "file": "hindi-reading.md",
        "keys": "hindi-reading.keys.json",
        "subject_id": "hindi",
        "book_title": "Fixture Hindi",
        "edition": "demo-1",
        "grade": "7",
        "language": "hi",
        "chapter_number": 1,
        "chapter_title": "मेरा विद्यालय",
    },
    {
        "file": "english-grammar.md",
        "keys": "english-grammar.keys.json",
        "subject_id": "english",
        "book_title": "Fixture English",
        "edition": "demo-1",
        "grade": "7",
        "language": "en",
        "chapter_number": 2,
        "chapter_title": "Tenses in a School Diary",
    },
]


def seed_fixtures() -> None:
    books_dir = Path(FIXTURES_DIR) / "books"
    if not books_dir.exists():
        return
    with db.tx() as conn:
        existing = conn.execute("SELECT COUNT(*) AS n FROM books WHERE edition = 'demo-1'").fetchone()["n"]
    if existing:
        return
    library.ensure_dirs()
    for spec in FIXTURE_BOOKS:
        path = books_dir / spec["file"]
        if not path.exists():
            continue
        result = library.import_document(
            stored_path=path,
            original_name=spec["file"],
            grade=spec["grade"],
            subject_id=spec["subject_id"],
            book_title=spec["book_title"],
            edition=spec["edition"],
            language=spec["language"],
            chapter_number=spec["chapter_number"],
            chapter_title=spec["chapter_title"],
        )
        chapter_id = result["chapter_id"]
        # Local index without requiring GPU on first boot; parent can reindex later.
        _index_local(chapter_id)
        keys_path = Path(FIXTURES_DIR) / "plans" / spec["keys"]
        if keys_path.exists():
            _store_keys(chapter_id, json.loads(keys_path.read_text(encoding="utf-8")))


def _index_local(chapter_id: str) -> None:
    from .chunker import chunk_section

    with db.tx() as conn:
        chapter = conn.execute(
            """
            SELECT c.*, b.grade, b.language, b.edition, b.subject_id
            FROM chapters c JOIN books b ON b.id = c.book_id WHERE c.id = ?
            """,
            (chapter_id,),
        ).fetchone()
        sections = db.rows(conn.execute("SELECT * FROM sections WHERE chapter_id = ? ORDER BY ordinal", (chapter_id,)))
    ordinal = 1
    chunks = []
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
        conn.execute("UPDATE chapters SET status = 'ready' WHERE id = ?", (chapter_id,))
    save_heuristic_plan(chapter_id)


def _store_keys(chapter_id: str, keys: list[dict]) -> None:
    with db.tx() as conn:
        plan = conn.execute(
            "SELECT plan_json FROM lesson_plans WHERE chapter_id = ? ORDER BY version DESC LIMIT 1",
            (chapter_id,),
        ).fetchone()
        objectives = json.loads(plan["plan_json"])["objectives"] if plan else []
        for i, key in enumerate(keys):
            if i < len(objectives):
                key["objective_id"] = objectives[i]["id"]
                key["question_id"] = key.get("question_id") or f"{objectives[i]['id']}-q1"
            conn.execute(
                """
                INSERT INTO teacher_keys(id, chapter_id, question_id, answer, rubric, hints, misconceptions)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    str(uuid.uuid4()),
                    chapter_id,
                    key["question_id"],
                    key["answer"],
                    json.dumps(key, ensure_ascii=False),
                    json.dumps(key.get("hints") or [], ensure_ascii=False),
                    json.dumps(key.get("misconceptions") or [], ensure_ascii=False),
                ),
            )
