from __future__ import annotations

import json
import uuid
from typing import Any

from . import db
from .prompts import load_prompt

# sections.mapped value for exercise pages: searchable, but not taught as a lesson step.
PRACTICE = 2


def save_heuristic_plan(chapter_id: str) -> dict[str, Any]:
    with db.tx() as conn:
        chapter = conn.execute("SELECT * FROM chapters WHERE id = ?", (chapter_id,)).fetchone()
        sections = db.rows(conn.execute("SELECT * FROM sections WHERE chapter_id = ? ORDER BY ordinal", (chapter_id,)))
        chunks = db.rows(conn.execute("SELECT id, section_id, text FROM chunks WHERE chapter_id = ? ORDER BY ordinal", (chapter_id,)))
        version = int(chapter["plan_version"] or 0) + 1
    objectives = []
    chunks_by_section: dict[str, list[str]] = {}
    for chunk in chunks:
        chunks_by_section.setdefault(chunk["section_id"], []).append(chunk["id"])
    for section in sections:
        if section.get("mapped") == PRACTICE:
            continue
        obj_id = f"obj-{section['ordinal']}"
        objectives.append(
            {
                "id": obj_id,
                "title": section["heading"],
                "sectionIds": [section["id"]],
                "evidenceIds": chunks_by_section.get(section["id"], [])[:4],
                "check": f"Explain or apply: {section['heading']}",
                "summary": section["body"][:280],
            }
        )
    plan = {
        "chapterId": chapter_id,
        "title": chapter["title"],
        "objectives": objectives,
        "unmappedSectionIds": [],
        "coverageRequired": [s["id"] for s in sections],
        "prompt": "heuristic-v1",
    }
    plan_id = str(uuid.uuid4())
    with db.tx() as conn:
        conn.execute(
            "INSERT INTO lesson_plans(id, chapter_id, version, status, plan_json, created_at) VALUES (?, ?, ?, ?, ?, ?)",
            (plan_id, chapter_id, version, "ready", json.dumps(plan, ensure_ascii=False), db.utcnow()),
        )
        for obj in objectives:
            conn.execute(
                """
                INSERT INTO progress(chapter_id, objective_id, coverage, mastery, independent_correct, skipped, needs_revision, last_session_id, updated_at)
                VALUES (?, ?, 'pending', 'unknown', 0, 0, 0, NULL, ?)
                ON CONFLICT(chapter_id, objective_id) DO NOTHING
                """,
                (chapter_id, obj["id"], db.utcnow()),
            )
    return {"id": plan_id, "version": version, "plan": plan}


def latest_plan(chapter_id: str) -> dict[str, Any] | None:
    with db.tx() as conn:
        row = conn.execute(
            "SELECT * FROM lesson_plans WHERE chapter_id = ? ORDER BY version DESC LIMIT 1",
            (chapter_id,),
        ).fetchone()
    if not row:
        return None
    data = db.row_to_dict(row)
    data["plan"] = json.loads(data["plan_json"])
    return data


def planner_prompt() -> str:
    return load_prompt("planner")
