"""Background import of books uploaded from the Parent page."""
from __future__ import annotations

import json
import logging
import shutil
import threading
import time
import uuid
from pathlib import Path
from typing import Any

from . import db, library, ocr, ollama_client, textbook
from .config import BOOKS_DIR, DATA_DIR, TEACHER_MODE
from .parser import file_hash, parse_file, split_sections

log = logging.getLogger("tuition")

_jobs: dict[str, dict[str, Any]] = {}
_lock = threading.Lock()
_run_lock = threading.Lock()

ALIASES = {"maths": "math", "mathematics": "math", "sst": "social", "social studies": "social", "computer": "cs", "computers": "cs"}


class ImportProblem(ValueError):
    """A problem the parent can fix."""


def resolve_subject(value: str) -> str:
    key = (value or "").strip().lower()
    with db.tx() as conn:
        rows = db.rows(conn.execute("SELECT id, name FROM subjects"))
    for row in rows:
        if key in (row["id"].lower(), row["name"].lower()):
            return row["id"]
    if key in ALIASES and any(r["id"] == ALIASES[key] for r in rows):
        return ALIASES[key]
    raise ImportProblem(f"“{value}” is not a known subject. Choose a subject from the list.")


def _draft_path(digest: str) -> Path:
    return DATA_DIR / "ocr-cache" / f"draft-{digest}.json"


def _name_chapters(toc: list[str], chapters: list[dict[str, Any]]) -> list[str]:
    listing = "\n".join(
        f"{c['number']}. known title: {c['title'] or '?'}; headings: {'; '.join(c['headings'])}; start: {c['text'][:250]}"
        for c in chapters[:20]
    )
    schema = {"type": "object", "properties": {"titles": {"type": "array", "items": {"type": "string"}}}, "required": ["titles"]}
    req = ollama_client.build_request(
        "Give one short title per textbook chapter, in order. Prefer titles from the contents list when they match.",
        f"Contents list: {json.dumps(toc[:40], ensure_ascii=False)}\nChapters:\n{listing}",
        schema, 500, temperature=0.1,
    )
    with ollama_client._client(60) as client:
        res = client.post("/api/chat", json=req)
        res.raise_for_status()
    return [str(t) for t in json.loads(res.json()["message"]["content"])["titles"]]


def _sections(pages: list[dict[str, Any]], title: str, is_pdf: bool) -> list[dict[str, Any]]:
    if is_pdf and (len(pages) > 2 or any("ocr" in p.get("flags", []) for p in pages)):
        return textbook.split_lessons(pages, title)
    return split_sections(pages, title)


def _chapter_pages(draft: dict[str, Any], start: int, end: int) -> list[dict[str, Any]]:
    pages = [dict(p) for p in draft["pages"] if start <= p["page_number"] <= end]
    if any("ocr" in p.get("flags", []) for p in pages):
        joined = textbook.fix_geometry("\f".join(p["text"] for p in pages)).split("\f")
        if len(joined) == len(pages):
            for p, t in zip(pages, joined):
                p["text"] = t
    return pages


def _store(draft: dict[str, Any], specs: list[dict[str, Any]]) -> dict[str, Any]:
    """Replace this book's unapproved chapters with the given ones."""
    first, last = draft["first"], draft["last"]
    built = []
    for spec in specs:
        title = str(spec.get("title") or "").strip()[:160]
        start, end = int(spec["page_start"]), int(spec["page_end"])
        if not title:
            raise ImportProblem("Every chapter needs a title.")
        if start > end or start < first or end > last:
            raise ImportProblem(f"Pages for “{title}” must be between {first} and {last}.")
        pages = _chapter_pages(draft, start, end)
        sections = _sections(pages, title, draft["is_pdf"])
        if not sections:
            raise ImportProblem(f"No readable text was found on pages {start}–{end}.")
        built.append((int(spec["number"]), title, start, end, pages, sections))

    with db.tx() as conn:
        book = conn.execute("SELECT id FROM books WHERE file_hash = ?", (draft["digest"],)).fetchone()
        old = db.rows(conn.execute("SELECT id, number, title, status FROM chapters WHERE book_id = ?", (book["id"],))) if book else []
    kept = {c["number"]: c for c in old if c["status"] != "preview"}
    for c in old:
        if c["status"] == "preview":
            library.delete_chapter(c["id"])

    meta = draft["meta"]
    out = []
    with db.tx() as conn:
        if book:
            book_id = book["id"]
            if not kept:
                conn.execute(
                    "UPDATE books SET subject_id=?, title=?, edition=?, grade=?, language=? WHERE id=?",
                    (meta["subject_id"], meta["book_title"], meta["edition"], meta["grade"], meta["language"], book_id),
                )
        else:
            book_id = str(uuid.uuid4())
            library.ensure_dirs()
            dest = BOOKS_DIR / f"{book_id}_{Path(draft['name']).name}"
            shutil.copy2(draft["path"], dest)
            conn.execute(
                """INSERT INTO books(id, subject_id, title, edition, grade, language, file_hash, source_path, created_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (book_id, meta["subject_id"], meta["book_title"], meta["edition"], meta["grade"], meta["language"],
                 draft["digest"], str(dest), db.utcnow()),
            )
        for number, title, start, end, pages, sections in built:
            if number in kept:
                c = kept[number]
                out.append({"chapter_id": c["id"], "number": number, "title": c["title"], "page_start": start,
                            "page_end": end, "status": c["status"], "sections": []})
                continue
            cid = str(uuid.uuid4())
            lessons = sum(1 for s in sections if not s.get("practice"))
            conn.execute(
                "INSERT INTO chapters(id, book_id, number, title, status, estimated_minutes, plan_version) VALUES (?, ?, ?, ?, 'preview', ?, 0)",
                (cid, book_id, number, title, max(10, min(90, lessons * 4)) if draft["is_pdf"] else 25),
            )
            conn.executemany(
                "INSERT INTO pages(id, chapter_id, page_number, text, image_path, flags) VALUES (?, ?, ?, ?, NULL, ?)",
                [(str(uuid.uuid4()), cid, p["page_number"], p["text"], json.dumps(p.get("flags") or [])) for p in pages],
            )
            conn.executemany(
                "INSERT INTO sections(id, chapter_id, ordinal, heading, body, page_start, page_end, mapped) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                [(str(uuid.uuid4()), cid, i, s["heading"], s["body"], s["page_start"], s["page_end"],
                  library.PRACTICE if s.get("practice") else 0) for i, s in enumerate(sections, start=1)],
            )
            out.append({
                "chapter_id": cid, "number": number, "title": title, "page_start": start, "page_end": end,
                "status": "preview",
                "sections": [{"heading": s["heading"], "page_start": s["page_start"], "sample": s["body"][:400]}
                             for s in sections if not s.get("practice")],
            })
    draft["specs"] = specs
    _save(draft)
    return {
        "draft_id": draft["digest"], "book_id": book_id, "chapters": out, "is_pdf": draft["is_pdf"],
        "first_page": first, "last_page": last, "ocr_pages": draft["ocr_pages"], "detected": draft["detected"],
        "chapter_id": out[0]["chapter_id"] if out else None,
        "duplicate": bool(out) and all(c["status"] != "preview" for c in out),
    }


def _save(draft: dict[str, Any]) -> None:
    path = _draft_path(draft["digest"])
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(draft, ensure_ascii=False), encoding="utf-8")


def resplit(draft_id: str, specs: list[dict[str, Any]]) -> dict[str, Any]:
    if not draft_id.isalnum() or not _draft_path(draft_id).exists():
        raise ImportProblem("This preview has expired. Please import the file again.")
    if not specs:
        raise ImportProblem("Keep at least one chapter.")
    numbers = [int(s["number"]) for s in specs]
    if len(set(numbers)) != len(numbers):
        raise ImportProblem("Two chapters have the same number.")
    draft = json.loads(_draft_path(draft_id).read_text(encoding="utf-8"))
    with db.tx() as conn:
        row = conn.execute("SELECT source_path FROM books WHERE file_hash = ?", (draft_id,)).fetchone()
    if row:
        draft["path"] = row["source_path"]
    with _run_lock:
        return _store(draft, specs)


def run_import(path: Path, name: str, meta: dict[str, Any], update=lambda **kw: None) -> dict[str, Any]:
    is_pdf = path.suffix.lower() == ".pdf"
    digest = file_hash(path)
    update(message="Opening the file…")
    try:
        pages = parse_file(path)
    except ValueError as exc:
        if "Unsupported" in str(exc):
            raise ImportProblem("This file type is not supported. Use a PDF, DOCX, TXT or MD file.") from exc
        raise ImportProblem("This file could not be opened. It may be damaged or password protected.") from exc
    except Exception as exc:
        raise ImportProblem("This file could not be opened. It may be damaged or password protected.") from exc
    if not pages:
        raise ImportProblem("This file has no pages.")
    total = len(pages)
    start, end = meta.get("page_start"), meta.get("page_end")
    ranged = is_pdf and bool(start or end)
    if ranged:
        start, end = start or 1, end or total
        if start < 1 or end > total or start > end:
            raise ImportProblem(f"Choose pages between 1 and {total}. This file has {total} pages.")
        pages = [p for p in pages if start <= p["page_number"] <= end]

    scanned = sum(1 for p in pages if "scan" in p.get("flags", []))
    ocr_pages = 0
    if scanned and meta.get("ocr", True) and ocr.available():
        update(message=f"Reading scanned pages: 0 of {scanned}", done=0, total=scanned)
        ocr_pages = ocr.fill_pages(
            path, pages, digest, meta["language"],
            lambda d, t: update(message=f"Reading scanned pages: {d} of {t}", done=d, total=t),
        )
    if is_pdf:
        pages = textbook.prepare(pages)
    if sum(len(p["text"].strip()) for p in pages) < 20:
        if scanned:
            raise ImportProblem("This PDF is made of scanned pictures and no text could be read from it."
                                + ("" if meta.get("ocr", True) else " Turn on “Read text from scanned pages” and try again."))
        raise ImportProblem("No readable text was found in this file.")

    update(message="Finding chapters and topics…", done=0, total=0)
    specs: list[dict[str, Any]] = []
    if is_pdf and not ranged and meta.get("mode", "auto") == "auto":
        specs = textbook.detect_chapters(pages, _name_chapters if TEACHER_MODE == "live" else None)
    detected = len(specs) > 1
    if not detected:
        title = (meta.get("chapter_title") or "").strip() or Path(name).stem
        specs = [{"number": meta.get("chapter_number") or 1, "title": title,
                  "page_start": pages[0]["page_number"], "page_end": pages[-1]["page_number"]}]
    draft = {
        "digest": digest, "path": str(path), "name": name, "is_pdf": is_pdf, "pages": pages,
        "first": pages[0]["page_number"], "last": pages[-1]["page_number"], "ocr_pages": ocr_pages,
        "detected": detected, "meta": meta,
    }
    return _store(draft, specs)


def start_job(path: Path, name: str, meta: dict[str, Any]) -> dict[str, Any]:
    job_id = uuid.uuid4().hex
    job = {"job_id": job_id, "state": "running", "message": "Waiting to start…", "done": 0, "total": 0, "created": time.time()}
    with _lock:
        for k in [k for k, j in _jobs.items() if time.time() - j["created"] > 7200]:
            _jobs.pop(k)
        _jobs[job_id] = job

    def update(**kw: Any) -> None:
        job.update(kw)

    def work() -> None:
        try:
            with _run_lock:
                result = run_import(path, name, meta, update)
            update(state="done", result=result)
        except ImportProblem as exc:
            update(state="error", error=str(exc))
        except Exception as exc:
            log.exception("Import failed")
            update(state="error", error=f"The import failed: {exc}")
        finally:
            path.unlink(missing_ok=True)

    threading.Thread(target=work, daemon=True, name="import").start()
    return dict(job)


def get_job(job_id: str) -> dict[str, Any] | None:
    job = _jobs.get(job_id)
    return dict(job) if job else None
