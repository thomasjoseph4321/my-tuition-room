import threading

from tuition import classroom, db, n8n_client, ollama_client, qdrant_store, retrieval, seed
from tuition.config import DATA_DIR


def setup_module() -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    db.migrate()
    seed.seed_fixtures()


def _chapter() -> str:
    with db.tx() as conn:
        return conn.execute("SELECT id FROM chapters WHERE title = 'Integers'").fetchone()["id"]


def test_prefetched_turn_is_reused_and_doubt_gets_evidence(monkeypatch):
    calls = []
    seen = threading.Event()

    def fake(workflow, payload, timeout=0):
        calls.append((workflow, payload))
        if workflow == "tutor-turn" and payload.get("intent") != "check":
            seen.set()
        if workflow == "evaluate-answer":
            return {"verdict": "correct", "feedback": "Well done.", "next_hint": ""}
        if payload.get("intent") == "doubt":
            return {"spokenText": "Zero is in the middle. Is that clear?"}
        if payload.get("intent") == "check":
            return {"answer": "In the middle", "problem": ""}
        return {"spokenText": "Integers sit on a number line.", "questionText": "Where is zero on the number line?",
                "expectedAnswer": "Between the positive and negative numbers", "hint": "Look at the centre.", "boardText": "Zero"}

    monkeypatch.setattr(classroom, "TEACHER_MODE", "live")
    monkeypatch.setattr(n8n_client, "invoke", fake)

    sid = classroom.start_or_resume(_chapter())["session"]["id"]
    assert seen.wait(5)
    classroom.interrupt(sid)  # must not invalidate the prepared turn
    turn = classroom.next_teacher_turn(classroom._session(sid), intent="intro_done")
    assert len([c for c in calls if c[1].get("intent") == "intro_done"]) == 1
    assert turn["spokenText"].endswith("Where is zero on the number line?")
    assert "lesson" not in turn
    assert turn["waitForStudent"] and turn["sourceIds"]

    classroom.handle_student(sid, "Why is zero in the middle of the number line?", "doubt")
    prompt = [c for c in calls if c[1].get("intent") == "doubt"][-1][1]["ollamaRequest"]["messages"][1]["content"]
    assert "Pending question: Where is zero on the number line?" in prompt
    assert "Teacher explained: Integers sit on a number line." in prompt
    assert "number line" in prompt.split("Pending question")[0].lower()

    classroom.resume_from_doubt(classroom._session(sid))
    res = classroom.handle_student(sid, "In the middle", "answer")
    assert res["session"]["objective_index"] == 1
    classroom.next_teacher_turn(classroom._session(sid))
    res = classroom.handle_student(sid, "So please continue.", "answer")
    assert "Between the positive" in res["turn"]["spokenText"]
    assert res["session"]["objective_index"] == 2


def test_doubt_skips_embedding_without_index(monkeypatch):
    def boom(*_a, **_k):
        raise AssertionError("embedding should be skipped")

    monkeypatch.setattr(qdrant_store, "has_points", lambda _c: False)
    monkeypatch.setattr(ollama_client, "embed", boom)
    assert retrieval.fuse_doubt(_chapter(), "number line")["embed_error"] is None


def test_help_requests_reteach_without_grading(monkeypatch):
    graded = []

    def fake(workflow, payload, timeout=0):
        if workflow == "evaluate-answer":
            graded.append(payload["response"])
            return {"verdict": "needs_explanation", "feedback": "", "next_hint": ""}
        if payload.get("intent") == "doubt":
            return {"spokenText": "Zero sits between minus one and one. Is that clear?"}
        return {"spokenText": "Integers sit on a number line.", "questionText": "Where is zero on the number line?",
                "expectedAnswer": "Between the positive and negative numbers", "hint": "Look at the centre.", "boardText": "Zero"}

    monkeypatch.setattr(classroom, "TEACHER_MODE", "live")
    monkeypatch.setattr(n8n_client, "invoke", fake)
    sid = classroom.start_or_resume(_chapter())["session"]["id"]
    classroom.next_teacher_turn(classroom._session(sid), intent="intro_done")
    for text, mode in (("I'm not understood.", "doubt"), ("please explain to me very well , i am not undertand", "answer")):
        res = classroom.handle_student(sid, text, mode)
        assert res["turn"]["action"] == "RETEACH"
        assert "Zero sits between minus one and one. Now try this. Where is zero" in res["turn"]["caption"]
        assert res["session"]["objective_index"] == 0 and res["session"]["state"] == "WAIT_ANSWER"
    assert not graded
    res = classroom.handle_student(sid, "I feel weird about all of this", "answer")
    assert res["turn"]["action"] == "RETEACH" and graded
    res = classroom.handle_student(sid, "please reapt", "answer")
    assert res["turn"]["caption"].startswith("Zero sits between")


def test_mixed_mode_works_in_english_inside(monkeypatch):
    from tuition import mixed
    seen = []

    def fake(workflow, payload, timeout=0):
        user = payload["ollamaRequest"]["messages"][1]["content"]
        seen.append((payload.get("intent"), user))
        if workflow == "evaluate-answer":
            seen.append(("graded", payload["response"]))
            return {"verdict": "correct", "feedback": "Well done!", "next_hint": ""}
        if payload.get("intent") == "translate":
            return {"spokenText": "In the middle" if user.startswith("Child") else "ഇത് " + user[9:]}
        return {"spokenText": "Integers sit on a number line.", "questionText": "Where is zero on the number line?",
                "expectedAnswer": "Between the positive and negative numbers", "hint": "Look at the centre.", "boardText": "Zero"}

    monkeypatch.setattr(classroom, "TEACHER_MODE", "live")
    monkeypatch.setattr(n8n_client, "invoke", fake)
    mixed._recent.clear()
    try:
        res = classroom.start_or_resume(_chapter(), language=mixed.CODE)
        sid = res["session"]["id"]
        assert mixed.has_malayalam(res["turn"]["caption"]) and res["turn"]["language"] == mixed.CODE
        turn = classroom.next_teacher_turn(classroom._session(sid), intent="intro_done")
        assert mixed.has_malayalam(turn["caption"]) and mixed.has_malayalam(turn["questionText"])
        inner = classroom._session(sid)
        assert inner["pending_question_text"] == "Where is zero on the number line?"
        assert classroom.public_session(inner)["pending_question_text"] == turn["questionText"]
        assert all("Language: English" in u for i, u in seen if i == "intro_done")
        assert mixed.has_malayalam(classroom.start_or_resume(_chapter(), resume=True)["turn"]["caption"])

        res = classroom.handle_student(sid, "speak in english", "answer")
        assert res["session"]["language"] == "en" and res["turn"]["caption"].startswith("Integers sit")
        assert classroom.set_language(sid, mixed.CODE)["turn"]["questionText"] == turn["questionText"]
        res = classroom.handle_student(sid, "നടുവിലാണ്", "answer")
        assert ("graded", "In the middle") in seen and res["turn"]["caption"] == "മിടുക്ക്!"
    finally:
        with db.tx() as conn:
            conn.execute("UPDATE learner_profile SET preferred_language = 'en' WHERE id = 1")
        mixed._recent.clear()
