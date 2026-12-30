import json
import zipfile

import httpx
import pytest
from fastapi.testclient import TestClient

from tuition import backup, classroom, cloud, db, main, mixed, n8n_client, seed
from tuition.config import DATA_DIR

KEY = "sk-test-" + "a" * 30


def setup_module() -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    db.migrate()
    seed.seed_fixtures()


def _reply(obj):
    return httpx.Response(200, json={"output": [{"type": "reasoning"}, {"type": "message", "content": [{"type": "output_text", "text": json.dumps(obj)}]}]})


@pytest.fixture
def openai(monkeypatch):
    state = {"sent": [], "reply": lambda body: _reply({"answer": "Plants make food from sunlight. Is that clear?", "mixed": "Plants സൂര്യപ്രകാശത്തിൽ നിന്ന് food ഉണ്ടാക്കുന്നു. മനസ്സിലായോ?"})}
    real = httpx.Client

    def handler(req):
        if not req.url.path.endswith("/responses"):
            return httpx.Response(404, json={})
        body = json.loads(req.content)
        state["sent"].append(body)
        assert req.headers["authorization"] == f"Bearer {KEY}"
        return state["reply"](body)

    monkeypatch.setattr(cloud.httpx, "Client", lambda **kw: real(transport=httpx.MockTransport(handler), **kw))
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    cloud.disconnect()
    db.set_setting("cloud_usage", "{}")
    yield state
    cloud.disconnect()
    cloud._paused_until = 0.0


def test_key_is_checked_hidden_and_kept_out_of_backups(openai, tmp_path):
    client = TestClient(main.app)
    assert client.get("/api/parent/cloud").status_code in (401, 403)
    main.app.dependency_overrides[main.require_parent] = lambda: None
    try:
        openai["reply"] = lambda b: httpx.Response(401, json={"error": {"message": f"Incorrect API key {KEY}"}})
        res = client.post("/api/parent/cloud", json={"api_key": KEY})
        assert res.status_code == 400 and KEY not in res.text and not cloud.status()["connected"]
        openai["reply"] = lambda b: _reply({})
        res = client.post("/api/parent/cloud", json={"api_key": KEY, "daily_limit": 5})
        assert res.json()["connected"] and KEY not in res.text
        assert KEY not in client.get("/api/parent/cloud").text
        assert oct(cloud.KEY_FILE.stat().st_mode)[-3:] == "600"
        with zipfile.ZipFile(backup.export_backup(tmp_path)) as z:
            assert not any(n.startswith("secrets") for n in z.namelist())
        assert not client.delete("/api/parent/cloud").json()["connected"]
    finally:
        main.app.dependency_overrides.clear()


def test_limits_and_failures(openai):
    assert cloud.ask("ctx", "q") is None
    cloud.configure(KEY, daily_limit=1)
    assert cloud.ask("ctx", "Why?")["answer"].startswith("Plants")
    assert openai["sent"][-1]["store"] is False
    assert cloud.ask("ctx", "Again?") is None  # daily limit
    cloud.configure(daily_limit=9)
    openai["reply"] = lambda b: httpx.Response(429, json={"error": {"code": "insufficient_quota"}})
    assert cloud.ask("ctx", "Why?") is None
    assert "credit" in cloud.status()["last_error"] and not cloud.available()
    assert cloud.scrub("I am Anu, mail a@b.com or 9876543210. 12345 + 6", "Anu") == "I am the student, mail [email] or [phone]. 12345 + 6"


def test_only_uncovered_doubts_go_to_the_cloud(openai, monkeypatch):
    local = {"route": "book"}

    def fake(workflow, payload, timeout=0):
        if payload.get("intent") == "translate":
            return {"spokenText": "ഇത് " + payload["ollamaRequest"]["messages"][1]["content"][9:]}
        if payload.get("intent") == "route":
            return {"route": local["route"], "spokenText": "ok"}
        if payload.get("intent") == "doubt":
            return {"spokenText": "Zero is in the middle. Is that clear?"}
        return {"spokenText": "Integers sit on a number line.", "questionText": "Where is zero on the number line?",
                "expectedAnswer": "Between the positive and negative numbers", "hint": "Look at the centre.", "boardText": "Zero"}

    monkeypatch.setattr(classroom, "TEACHER_MODE", "live")
    monkeypatch.setattr(n8n_client, "invoke", fake)
    with db.tx() as conn:
        ch = conn.execute("SELECT id FROM chapters WHERE title = 'Integers'").fetchone()["id"]
    cloud.configure(KEY)
    openai["sent"].clear()
    sid = classroom.start_or_resume(ch)["session"]["id"]
    classroom.next_teacher_turn(classroom._session(sid), intent="intro_done")

    res = classroom.handle_student(sid, "Why is zero in the middle of the number line?", "doubt")
    assert res["turn"]["caption"].startswith("Zero is") and not openai["sent"]

    res = classroom.handle_student(sid, "What is photosynthesis?", "doubt")
    assert res["turn"]["outside"] and res["turn"]["caption"].startswith("Plants")
    assert res["session"]["state"] == "DOUBT" and res["session"]["pending_question_text"]

    # Asking again, or switching language, keeps the outside answer.
    res = classroom.handle_student(sid, "what is photosynthesis", "answer")
    assert res["turn"]["outside"] and len(openai["sent"]) == 1
    res = classroom.handle_student(sid, "why is the sky blue colour", "answer")
    assert res["turn"]["outside"] and len(openai["sent"]) == 2
    assert classroom.handle_student(sid, "I don't understand", "answer")["turn"]["outside"]
    assert classroom.handle_student(sid, "Why?", "doubt")["turn"]["outside"]
    assert classroom.set_language(sid, mixed.CODE)["turn"]["outside"]

    local["route"] = "outside"
    res = classroom.handle_student(sid, "Why is zero on the number line?", "doubt")
    assert res["turn"]["caption"].startswith("Plants സൂര്യ")

    openai["reply"] = lambda b: httpx.Response(500, json={})
    res = classroom.handle_student(sid, "Why are integers on the number line?", "doubt")
    assert not res["turn"].get("outside") and "look it up" in res["turn"]["caption"]
    classroom.set_language(sid, "en")
    mixed._recent.clear()
