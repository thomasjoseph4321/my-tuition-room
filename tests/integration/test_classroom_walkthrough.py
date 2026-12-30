import os
from pathlib import Path

from tuition import classroom, db, seed
from tuition.config import DATA_DIR


def setup_module() -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    db_path = DATA_DIR / "tuition.sqlite"
    if db_path.exists():
        db_path.unlink()
    db.migrate()
    seed.seed_fixtures()


def _chapter(title: str) -> str:
    with db.tx() as conn:
        row = conn.execute("SELECT id FROM chapters WHERE title = ?", (title,)).fetchone()
    assert row, title
    return row["id"]


def test_duplicate_seed_does_not_duplicate_books():
    seed.seed_fixtures()
    with db.tx() as conn:
        n = conn.execute("SELECT COUNT(*) AS n FROM books WHERE edition='demo-1'").fetchone()["n"]
    assert n == 4


def test_chapter_isolation_identical_titles_not_required():
    math_id = _chapter("Integers")
    sci_id = _chapter("Nutrition in Plants")
    assert math_id != sci_id
    with db.tx() as conn:
        math_chunks = conn.execute("SELECT COUNT(*) AS n FROM chunks WHERE chapter_id=?", (math_id,)).fetchone()["n"]
        sci_chunks = conn.execute("SELECT text FROM chunks WHERE chapter_id=?", (sci_id,)).fetchall()
    assert math_chunks >= 1
    assert all("photosynthesis" in r["text"].lower() or "plant" in r["text"].lower() or "stomata" in r["text"].lower() or "cuscuta" in r["text"].lower() or "leaf" in r["text"].lower() or "nutrition" in r["text"].lower() or "chlorophyll" in r["text"].lower() or "glucose" in r["text"].lower() for r in sci_chunks)


def test_integers_walkthrough_partial_doubt_resume():
    chapter_id = _chapter("Integers")
    started = classroom.start_or_resume(chapter_id, resume=False)
    session_id = started["session"]["id"]
    assert "Hello" in started["turn"]["spokenText"]
    cont = classroom.next_teacher_turn(classroom._session(session_id), intent="intro_done")
    assert cont["spokenText"]
    asked = classroom.next_teacher_turn(classroom._session(session_id), intent="continue")
    # Drive until waiting
    session = classroom._session(session_id)
    if session["state"] != "WAIT_ANSWER":
        classroom.handle_student(session_id, "ok", "answer")
    wrong = classroom.handle_student(session_id, "Minus eight.", "answer", event_id="e1")
    assert wrong.get("original_unsolved") is True
    assert wrong["evaluation"]["verdict"] in {"incorrect", "partially_correct"}
    dup = classroom.handle_student(session_id, "Minus eight.", "answer", event_id="e1")
    assert dup.get("duplicate") is True
    partial = classroom.handle_student(session_id, "Minus two", "answer", event_id="e2")
    assert partial.get("original_unsolved") is True
    doubt = classroom.handle_student(session_id, "Why right? Explain in Malayalam.", "doubt", event_id="e3")
    assert doubt.get("counts_as_attempt") is False
    assert "സംഖ്യ" in doubt["turn"]["spokenText"] or "അധ്യായ" in doubt["turn"]["spokenText"] or doubt["turn"].get("doubt")
    resumed = classroom.resume_from_doubt(classroom._session(session_id))
    assert resumed.get("resumed_question") is True
    good = classroom.handle_student(session_id, "Two", "answer", event_id="e4")
    assert good["evaluation"]["verdict"] == "correct"
    # reopen
    again = classroom.start_or_resume(chapter_id, resume=True)
    assert again["resumed"] is True


def test_missing_source_guidance():
    with db.tx() as conn:
        conn.execute(
            "INSERT INTO books(id, subject_id, title, edition, grade, language, file_hash, source_path, created_at) VALUES ('b-empty','math','Empty','1','7','en','h','/x', ?)",
            (db.utcnow(),),
        )
        conn.execute(
            "INSERT INTO chapters(id, book_id, number, title, status, estimated_minutes, plan_version) VALUES ('c-empty','b-empty',9,'Empty Chapter','imported',20,0)"
        )
    result = classroom.start_or_resume("c-empty")
    assert result["error"] == "missing_source"


def test_hindi_and_malayalam_fixtures_present():
    with db.tx() as conn:
        hindi = conn.execute("SELECT id FROM chapters WHERE title = ?", ("मेरा विद्यालय",)).fetchone()
        eng = conn.execute("SELECT id FROM chapters WHERE title = ?", ("Tenses in a School Diary",)).fetchone()
    assert hindi and eng
    overview = classroom.chapter_overview(hindi["id"])
    assert overview["source_available"]
