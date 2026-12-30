from __future__ import annotations

import io
import json
import os
import re
import shutil
import time
import uuid
import wave
from pathlib import Path
from typing import Any

import httpx
from fastapi import Depends, FastAPI, File, Form, Header, HTTPException, Request, UploadFile, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from . import backup, bookpages, classroom, cloud, db, importer, library, n8n_bootstrap, ollama_client, qdrant_store, seed
from .config import (
    CPU_MODE,
    DATA_DIR,
    EMBED_MODEL,
    LLM_MODEL,
    MAX_UPLOAD_MB,
    SPEECH_URL,
    STATIC_DIR,
    TEACHER_MODE,
)
from .gpu import SCHEDULER
from .security import hash_pin, require_internal, require_parent, sanitize_text, verify_pin

app = FastAPI(title="My Tuition Room", docs_url=None, redoc_url=None)
SESSIONS: dict[str, set[WebSocket]] = {}


class ProfileIn(BaseModel):
    nickname: str = "Student"
    grade: str = "7"
    board: str = "CBSE"
    preferred_language: str = "en"
    speech_speed: float = 1.0
    short_explanations: bool = True
    low_distraction: bool = True
    movement_breaks: bool = True
    encouragement: str = "gentle"
    continuous_mode: bool = True
    mastery_needed: int = 2


class PinIn(BaseModel):
    pin: str = Field(min_length=4, max_length=12)


class StudentIn(BaseModel):
    text: str = ""
    mode: str | None = None
    event_id: str | None = None


class SubjectIn(BaseModel):
    name: str


@app.on_event("startup")
def startup() -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    db.migrate()
    _ensure_profile()
    seed.seed_fixtures()
    if TEACHER_MODE == "live":
        ollama_client.warm_up()
    if os.environ.get("TUITION_SKIP_N8N_BOOTSTRAP") != "1":
        result = {"ok": False, "reason": "not started"}
        for attempt in range(1, 6):
            try:
                result = n8n_bootstrap.bootstrap()
                if result.get("ok"):
                    break
                print(f"n8n bootstrap incomplete attempt {attempt}: {result}", flush=True)
            except Exception as exc:
                result = {"ok": False, "reason": str(exc)}
                print(f"n8n bootstrap failed attempt {attempt}: {exc}", flush=True)
            time.sleep(4)
        if not result.get("ok"):
            print(f"n8n bootstrap incomplete: {result}", flush=True)


def _ensure_profile() -> None:
    with db.tx() as conn:
        row = conn.execute("SELECT id FROM learner_profile WHERE id = 1").fetchone()
        if not row:
            conn.execute(
                """
                INSERT INTO learner_profile(id, nickname, grade, board, preferred_language, speech_speed,
                  short_explanations, low_distraction, movement_breaks, encouragement, continuous_mode, mastery_needed, updated_at)
                VALUES (1, 'Student', '7', 'CBSE', 'en', 1.0, 1, 1, 1, 'gentle', 1, 2, ?)
                """,
                (db.utcnow(),),
            )


@app.get("/api/health")
def health() -> dict[str, Any]:
    return {
        "ok": True,
        "teacher_mode": TEACHER_MODE,
        "cpu_mode": CPU_MODE,
        "qdrant": qdrant_store.healthy(),
    }


@app.get("/api/profile")
def get_profile() -> dict[str, Any]:
    with db.tx() as conn:
        return db.row_to_dict(conn.execute("SELECT * FROM learner_profile WHERE id = 1").fetchone()) or {}


@app.post("/api/profile")
def save_profile(body: ProfileIn) -> dict[str, Any]:
    with db.tx() as conn:
        conn.execute(
            """
            UPDATE learner_profile SET nickname=?, grade=?, board=?, preferred_language=?, speech_speed=?,
              short_explanations=?, low_distraction=?, movement_breaks=?, encouragement=?, continuous_mode=?,
              mastery_needed=?, updated_at=? WHERE id=1
            """,
            (
                sanitize_text(body.nickname, 40),
                body.grade,
                body.board,
                body.preferred_language,
                body.speech_speed,
                int(body.short_explanations),
                int(body.low_distraction),
                int(body.movement_breaks),
                body.encouragement,
                int(body.continuous_mode),
                body.mastery_needed,
                db.utcnow(),
            ),
        )
    return get_profile()


@app.get("/api/subjects")
def subjects() -> list[dict[str, Any]]:
    return library.list_subjects()


@app.post("/api/parent/pin")
def set_pin(body: PinIn, x_parent_pin: str | None = Header(default=None, alias="X-Parent-Pin")) -> dict[str, str]:
    stored = db.get_setting("parent_pin_hash")
    if stored:
        if not x_parent_pin or not verify_pin(x_parent_pin, stored):
            raise HTTPException(401, "Current PIN required")
    db.set_setting("parent_pin_hash", hash_pin(body.pin))
    return {"ok": "pin-set"}


@app.post("/api/parent/unlock")
def unlock(body: PinIn) -> dict[str, Any]:
    stored = db.get_setting("parent_pin_hash")
    if not stored:
        db.set_setting("parent_pin_hash", hash_pin(body.pin))
        return {"ok": True, "first_setup": True}
    require = stored
    from .security import record_pin_attempt, _recent_failures

    if _recent_failures() >= 8:
        raise HTTPException(429, "Too many PIN attempts")
    if not verify_pin(body.pin, require):
        record_pin_attempt(False)
        raise HTTPException(401, "Invalid PIN")
    record_pin_attempt(True)
    return {"ok": True}


@app.post("/api/parent/subjects")
def add_subject(body: SubjectIn, _: None = Depends(require_parent)) -> dict[str, Any]:
    sid = "user-" + uuid.uuid4().hex[:8]
    with db.tx() as conn:
        conn.execute("INSERT INTO subjects(id, name, user_defined) VALUES (?, ?, 1)", (sid, sanitize_text(body.name, 60)))
    return {"id": sid, "name": body.name}


@app.post("/api/parent/import")
async def import_book(
    _: None = Depends(require_parent),
    file: UploadFile | None = File(default=None),
    pasted_text: str | None = Form(default=None),
    grade: str = Form("7"),
    subject_id: str = Form(...),
    book_title: str = Form(...),
    edition: str = Form("1"),
    language: str = Form("en"),
    chapter_number: int = Form(1),
    chapter_title: str = Form(""),
    mode: str = Form("auto"),
    page_start: int | None = Form(default=None),
    page_end: int | None = Form(default=None),
    ocr: bool = Form(True),
) -> dict[str, Any]:
    try:
        subject = importer.resolve_subject(subject_id)
    except importer.ImportProblem as exc:
        raise HTTPException(400, str(exc))
    data = await file.read() if file and file.filename else b""
    if data:
        if len(data) > MAX_UPLOAD_MB * 1024 * 1024:
            raise HTTPException(413, f"This file is larger than {MAX_UPLOAD_MB} MB.")
        name = Path(file.filename.replace("\\", "/")).name
    elif pasted_text and pasted_text.strip():
        data = sanitize_text(pasted_text, 400_000).encode("utf-8")
        name = "notes.txt"
    else:
        raise HTTPException(400, "Choose a file or paste some notes first.")
    tmp = DATA_DIR / "uploads"
    tmp.mkdir(parents=True, exist_ok=True)
    stored = tmp / f"{uuid.uuid4().hex}{Path(name).suffix.lower()}"
    stored.write_bytes(data)
    meta = {
        "grade": grade.strip() or "7",
        "subject_id": subject,
        "book_title": sanitize_text(book_title.strip(), 120),
        "edition": edition.strip() or "1",
        "language": language.strip().lower() or "en",
        "chapter_number": chapter_number,
        "chapter_title": sanitize_text(chapter_title.strip(), 160),
        "mode": mode,
        "page_start": page_start,
        "page_end": page_end,
        "ocr": ocr,
    }
    return importer.start_job(stored, name, meta)


@app.get("/api/parent/import/{job_id}")
def import_status(job_id: str, _: None = Depends(require_parent)) -> dict[str, Any]:
    job = importer.get_job(job_id)
    if not job:
        raise HTTPException(404, "The import was interrupted. Please try again.")
    return job


class ChapterSpec(BaseModel):
    number: int
    title: str
    page_start: int
    page_end: int


@app.post("/api/parent/drafts/{draft_id}")
def resplit_draft(draft_id: str, specs: list[ChapterSpec], _: None = Depends(require_parent)) -> dict[str, Any]:
    try:
        return importer.resplit(draft_id, [s.model_dump() for s in specs])
    except importer.ImportProblem as exc:
        raise HTTPException(400, str(exc))


@app.get("/api/parent/preview/{chapter_id}")
def preview(chapter_id: str, _: None = Depends(require_parent)) -> dict[str, Any]:
    return library.preview(chapter_id)


@app.post("/api/parent/chapters/{chapter_id}/approve")
def approve(chapter_id: str, _: None = Depends(require_parent)) -> dict[str, Any]:
    try:
        result = library.approve_and_index(chapter_id)
    except KeyError:
        raise HTTPException(404, "This preview has expired. Please import the file again.")
    if TEACHER_MODE == "live":
        try:
            from . import n8n_client

            # The plan-chapter workflow's output was never saved, so it is skipped.
            n8n_client.invoke("ingest-chapter", {"jobId": str(uuid.uuid4()), "documentId": chapter_id, "chapterId": chapter_id}, timeout=30)
        except Exception as exc:
            result["n8n_warning"] = str(exc)
    return result


@app.delete("/api/parent/chapters/{chapter_id}")
def remove_chapter(chapter_id: str, confirm: str, _: None = Depends(require_parent)) -> dict[str, str]:
    if confirm != "DELETE":
        raise HTTPException(400, "Type DELETE to confirm")
    library.delete_chapter(chapter_id)
    return {"ok": "deleted"}


@app.get("/api/chapters/{chapter_id}")
def chapter(chapter_id: str) -> dict[str, Any]:
    try:
        overview = classroom.chapter_overview(chapter_id)
    except KeyError:
        raise HTTPException(404, "Chapter not found")
    if TEACHER_MODE == "live" and overview["source_available"]:
        ollama_client.warm_up(with_embed=qdrant_store.has_points(chapter_id))
    return overview


@app.post("/api/chapters/{chapter_id}/start")
def start_class(chapter_id: str, resume: bool = False, language: str | None = None) -> dict[str, Any]:
    if TEACHER_MODE == "live":
        ollama_client.warm_up()
    try:
        return classroom.start_or_resume(chapter_id, resume=resume, language=language)
    except KeyError:
        raise HTTPException(404, "Chapter not found")


def _require_session(session_id: str) -> dict[str, Any]:
    try:
        return classroom._session(session_id)
    except KeyError:
        raise HTTPException(404, "This class has ended. Please start the chapter again.")


@app.post("/api/sessions/{session_id}/continue")
def continue_class(session_id: str, skip: bool = False) -> dict[str, Any]:
    with classroom.turn_lock(session_id):
        return _continue_class(session_id, skip)


def _continue_class(session_id: str, skip: bool = False) -> dict[str, Any]:
    session = _require_session(session_id)
    if session["state"] == "PAUSED":
        prev = (session.get("checkpoint") or {}).get("state") or "TEACH"
        classroom._save_session(session, state=prev)
        session = classroom._session(session_id)
    if session["state"] == "DOUBT":
        return classroom.resume_from_doubt(session)
    if session["state"] == "INTRO":
        turn = classroom.next_teacher_turn(session, intent="intro_done")
        return {"session": classroom.public_session(classroom._session(session_id)), "turn": turn}
    if session["state"] in {"TEACH", "EXAMPLE", "RETEACH"}:
        turn = classroom.next_teacher_turn(session, intent="continue")
        return {"session": classroom.public_session(classroom._session(session_id)), "turn": turn}
    if skip and TEACHER_MODE == "live" and session["state"] == "WAIT_ANSWER":
        return classroom.skip_ahead(session)
    return {"session": classroom.public_session(session), "waiting": session["state"] == "WAIT_ANSWER"}


@app.post("/api/sessions/{session_id}/language")
def switch_language(session_id: str, body: dict[str, Any]) -> dict[str, Any]:
    with classroom.turn_lock(session_id):
        _require_session(session_id)
        try:
            return classroom.set_language(session_id, str(body.get("language") or ""))
        except ValueError as exc:
            raise HTTPException(400, str(exc))


@app.post("/api/sessions/{session_id}/student")
def student(session_id: str, body: StudentIn) -> dict[str, Any]:
    with classroom.turn_lock(session_id):
        _require_session(session_id)
        return classroom.handle_student(session_id, sanitize_text(body.text, 2000), body.mode, body.event_id)


@app.post("/api/sessions/{session_id}/interrupt")
def interrupt(session_id: str) -> dict[str, Any]:
    _require_session(session_id)
    return classroom.interrupt(session_id)


@app.post("/api/sessions/{session_id}/pause")
def pause(session_id: str) -> dict[str, Any]:
    _require_session(session_id)
    return classroom.pause_session(session_id)


@app.get("/api/sessions/{session_id}")
def get_session(session_id: str) -> dict[str, Any]:
    return classroom.public_session(classroom.refresh_board(_require_session(session_id)))


@app.get("/api/chapters/{chapter_id}/pages/{number}")
def book_page(chapter_id: str, number: int) -> FileResponse:
    try:
        path = bookpages.render(chapter_id, number)
    except KeyError:
        raise HTTPException(404, "This page is not available.")
    except Exception:
        raise HTTPException(500, "This page could not be opened.")
    return FileResponse(path, media_type="image/jpeg", headers={"Cache-Control": "private, max-age=86400"})


@app.get("/api/reports/{chapter_id}")
def report(chapter_id: str) -> dict[str, Any]:
    return classroom.build_report(chapter_id)


@app.get("/api/parent/cloud")
def cloud_status(_: None = Depends(require_parent)) -> dict[str, Any]:
    return cloud.status()


@app.post("/api/parent/cloud")
def cloud_save(body: dict[str, Any], _: None = Depends(require_parent)) -> dict[str, Any]:
    # A plain dict, so a validation error can never echo the key back.
    try:
        limit = int(body.get("daily_limit", cloud.DEFAULT_LIMIT))
    except (TypeError, ValueError):
        raise HTTPException(400, "The daily limit must be a number.")
    try:
        return cloud.configure(str(body.get("api_key") or ""), bool(body.get("enabled", True)), str(body.get("model") or cloud.DEFAULT_MODEL), limit)
    except cloud.CloudError as exc:
        raise HTTPException(400, str(exc))


@app.delete("/api/parent/cloud")
def cloud_remove(_: None = Depends(require_parent)) -> dict[str, Any]:
    return cloud.disconnect()


@app.get("/api/parent/diagnostics")
def diagnostics(_: None = Depends(require_parent)) -> dict[str, Any]:
    ollama = {}
    speech = {}
    try:
        ollama = {"models": ollama_client.list_models(), "ps": ollama_client.ps(), "split": ollama_client.processor_split()}
    except Exception as exc:
        ollama = {"error": str(exc)}
    try:
        with httpx.Client(timeout=5) as client:
            speech = client.get(f"{SPEECH_URL}/status").json()
    except Exception as exc:
        speech = {"error": str(exc)}
    return {
        "scheduler": SCHEDULER.snapshot(),
        "ollama": ollama,
        "speech": speech,
        "qdrant": qdrant_store.healthy(),
        "models": {"llm": LLM_MODEL, "embed": EMBED_MODEL},
        "teacher_mode": TEACHER_MODE,
        "cpu_mode": CPU_MODE,
        "gpu_verification": "missing" if not SCHEDULER.snapshot()["gpu"].get("ok") else "available-from-host-or-sidecar",
    }


_speech = httpx.Client(base_url=SPEECH_URL, timeout=90)


def _speech_parts(text: str, limit: int = 560) -> list[str]:
    """The voice engine reads at most 600 characters at a time."""
    parts, cur = [], ""
    for sent in re.split(r"(?<=[.!?।])\s+", text.strip()):
        while len(sent) > limit:
            cut = sent.rfind(" ", 0, limit)
            cut = cut if cut > 0 else limit
            if cur:
                parts.append(cur)
                cur = ""
            parts.append(sent[:cut])
            sent = sent[cut:].strip()
        if cur and len(cur) + len(sent) + 1 > limit:
            parts.append(cur)
            cur = sent
        else:
            cur = f"{cur} {sent}".strip()
    return parts + ([cur] if cur else [])


def _join_wav(clips: list[bytes]) -> bytes:
    out = io.BytesIO()
    with wave.open(out, "wb") as w:
        for i, clip in enumerate(clips):
            with wave.open(io.BytesIO(clip)) as r:
                if i == 0:
                    w.setparams(r.getparams())
                else:
                    w.writeframes(b"\0" * (r.getframerate() // 4 * r.getsampwidth() * r.getnchannels()))
                w.writeframes(r.readframes(r.getnframes()))
    return out.getvalue()


@app.post("/api/speech/tts")
def tts_proxy(payload: dict[str, Any]) -> Response:
    try:
        text = str(payload.get("text") or "")
        if len(text) > 600:
            clips = []
            for part in _speech_parts(text[:4000]):
                res = _speech.post("/tts", json={**payload, "text": part})
                if res.status_code >= 400:
                    return JSONResponse({"error": res.text, "fallback": "captions"}, status_code=503)
                clips.append(res.content)
            return Response(content=_join_wav(clips), media_type="audio/wav")
        res = _speech.post("/tts", json=payload)
        if res.status_code >= 400:
            return JSONResponse({"error": res.text, "fallback": "captions"}, status_code=503)
        headers = {k: v for k, v in res.headers.items() if k.lower().startswith("x-")}
        return Response(content=res.content, media_type="audio/wav", headers=headers)
    except Exception as exc:
        return JSONResponse({"error": str(exc), "fallback": "captions"}, status_code=503)


@app.post("/api/speech/stt")
def stt_proxy(audio: UploadFile = File(...), language: str = Form("en")) -> dict[str, Any]:
    raw = audio.file.read()
    try:
        res = _speech.post(
            "/stt",
            files={"audio": ("clip.webm", raw, audio.content_type or "application/octet-stream")},
            data={"language": language},
        )
        if res.status_code >= 400:
            raise HTTPException(503, res.text)
        return res.json()
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(503, f"Speech recognition unavailable: {exc}")


@app.post("/api/parent/backup")
def do_backup(_: None = Depends(require_parent)) -> dict[str, str]:
    path = backup.export_backup(DATA_DIR / "backups")
    return {"archive": str(path)}


@app.post("/api/parent/restore")
async def do_restore(confirm: str = Form(...), file: UploadFile = File(...), _: None = Depends(require_parent)) -> dict[str, str]:
    dest = DATA_DIR / "uploads" / file.filename
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_bytes(await file.read())
    backup.restore_backup(dest, confirm)
    return {"ok": "restored"}


@app.get("/internal/sessions/{session_id}/tutor-context")
def internal_context(session_id: str, request: Request) -> dict[str, Any]:
    require_internal(request)
    return classroom.tutor_context(session_id)


@app.get("/internal/sessions/{session_id}/rubric")
def internal_rubric(session_id: str, request: Request, question_id: str | None = None) -> dict[str, Any]:
    require_internal(request)
    return classroom.private_rubric(session_id, question_id)


@app.post("/internal/validate-turn")
async def internal_validate(request: Request) -> dict[str, Any]:
    require_internal(request)
    body = await request.json()
    turn = body.get("turn") or {}
    if not isinstance(turn, dict) or not str(turn.get("spokenText") or "").strip():
        raise HTTPException(502, "Empty tutor turn")
    # The caller fills in IDs, board and sources.
    return turn


@app.post("/internal/parse")
async def internal_parse(request: Request) -> dict[str, Any]:
    require_internal(request)
    body = await request.json()
    return library.preview(body["chapterId"])


@app.websocket("/ws/session/{session_id}")
async def session_ws(ws: WebSocket, session_id: str) -> None:
    await ws.accept()
    SESSIONS.setdefault(session_id, set()).add(ws)
    try:
        while True:
            message = await ws.receive_json()
            kind = message.get("type")
            if kind == "interrupt":
                payload = classroom.interrupt(session_id)
                await ws.send_json({"type": "interrupted", **payload})
            elif kind == "ping":
                await ws.send_json({"type": "pong", "session": classroom.public_session(classroom._session(session_id))})
    except WebSocketDisconnect:
        SESSIONS.get(session_id, set()).discard(ws)


if STATIC_DIR.exists():
    app.mount("/assets", StaticFiles(directory=STATIC_DIR / "assets"), name="assets")

    @app.get("/{full_path:path}")
    def spa(full_path: str) -> FileResponse:
        candidate = STATIC_DIR / full_path
        if full_path and candidate.exists() and candidate.is_file():
            return FileResponse(candidate)
        return FileResponse(STATIC_DIR / "index.html")
else:
    @app.get("/")
    def root() -> dict[str, str]:
        return {"app": "My Tuition Room", "ui": "frontend not built"}
