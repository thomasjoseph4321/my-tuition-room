from __future__ import annotations

import json
import logging
import re
import threading
import uuid
from concurrent.futures import Future, ThreadPoolExecutor
from typing import Any

from . import bookpages, cloud, db, diagrams, intent, lesson, mixed, n8n_client, ollama_client, retrieval, worked
from .config import TEACHER_MODE
from .evaluator import evaluate_deterministic
from .planner import latest_plan
from .prompts import load_prompt
from .state_machine import require_transition

log = logging.getLogger("tuition")

LANGUAGES = {"en": "English", "hi": "Hindi", "ml": "Malayalam", "sa": "Sanskrit"}
EXCERPT_BUDGET = 4000  # characters, keeps real textbook chunks inside the context window

_prefetch_pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="prefetch")
_prefetch: dict[str, tuple[tuple[Any, ...], Future]] = {}
_prefetch_lock = threading.Lock()
_turn_locks: dict[str, threading.Lock] = {}


def turn_lock(session_id: str) -> threading.Lock:
    """Serialise requests that advance one session."""
    with _prefetch_lock:
        return _turn_locks.setdefault(session_id, threading.Lock())

INTENT_PATTERNS = [
    ("repeat", r"\b(repeat|again|once more)\b"),
    ("stop", r"\b(stop|quiet)\b"),
    ("pause", r"\b(pause|wait)\b"),
    ("continue", r"\b(continue|go on|resume)\b"),
    ("slower", r"\b(slower|slow down)\b"),
    ("malayalam", r"(malayalam|മലയാളം|explain in malayalam)"),
    ("back", r"\b(go back|previous)\b"),
    ("steps", r"\b(show steps|steps)\b"),
    ("hint", r"\b(hint|help me)\b"),
    ("break", r"\b(break|rest)\b"),
    ("unclear", r"(i don'?t understand|not clear|സംശയം)"),
]


def classify_intent(text: str, explicit: str | None = None) -> dict[str, Any]:
    if explicit in {"answer", "doubt"}:
        return {"intent": explicit, "ambiguous": False}
    lowered = text.strip().lower()
    hits = [name for name, pat in INTENT_PATTERNS if re.search(pat, lowered, re.I)]
    if "malayalam" in hits or "why" in lowered or lowered.endswith("?") or "doubt" in hits:
        return {"intent": "doubt", "ambiguous": False, "controls": hits}
    if len(hits) > 1:
        return {"intent": hits[0], "ambiguous": True, "controls": hits}
    if hits:
        return {"intent": hits[0], "ambiguous": False, "controls": hits}
    return {"intent": "answer", "ambiguous": False, "controls": []}


def _profile() -> dict[str, Any]:
    with db.tx() as conn:
        row = conn.execute("SELECT * FROM learner_profile WHERE id = 1").fetchone()
    if row:
        return db.row_to_dict(row)  # type: ignore[return-value]
    return {
        "nickname": "Student",
        "preferred_language": "en",
        "speech_speed": 1.0,
        "continuous_mode": 1,
        "mastery_needed": 2,
        "grade": "7",
        "board": "CBSE",
    }


def _session(session_id: str) -> dict[str, Any]:
    with db.tx() as conn:
        row = conn.execute("SELECT * FROM sessions WHERE id = ?", (session_id,)).fetchone()
    if not row:
        raise KeyError("session not found")
    data = db.row_to_dict(row)
    data["board"] = json.loads(data["board_json"] or "[]")
    data["checkpoint"] = json.loads(data["checkpoint_json"] or "{}")
    data["doubt_stack"] = json.loads(data["doubt_stack_json"] or "[]")
    return data


def _save_session(session: dict[str, Any], **fields: Any) -> dict[str, Any]:
    session.update(fields)
    session["updated_at"] = db.utcnow()
    with db.tx() as conn:
        current = conn.execute("SELECT state_version FROM sessions WHERE id = ?", (session["id"],)).fetchone()
        if not current:
            raise RuntimeError("Session missing")
        expected = int(current["state_version"])
        session["state_version"] = expected + 1
        conn.execute(
            """
            UPDATE sessions SET state=?, audio_state=?, state_version=?, objective_index=?, section_index=?,
              board_json=?, board_reveal=?, language=?, pending_question_id=?, pending_question_text=?,
              last_sentence=?, checkpoint_json=?, doubt_stack_json=?, hint_level=?, mode=?, updated_at=?
            WHERE id=? AND state_version=?
            """,
            (
                session["state"],
                session.get("audio_state", "IDLE"),
                session["state_version"],
                session["objective_index"],
                session.get("section_index", 0),
                json.dumps(session.get("board") or []),
                session.get("board_reveal", 0),
                session.get("language", "en"),
                session.get("pending_question_id"),
                session.get("pending_question_text"),
                session.get("last_sentence"),
                json.dumps(session.get("checkpoint") or {}),
                json.dumps(session.get("doubt_stack") or []),
                session.get("hint_level", 0),
                session.get("mode", "continuous"),
                session["updated_at"],
                session["id"],
                expected,
            ),
        )
        changed = conn.execute("SELECT changes() AS n").fetchone()["n"]
        if not changed:
            raise RuntimeError("Stale session version")
    return session


def chapter_overview(chapter_id: str) -> dict[str, Any]:
    meta = retrieval.chapter_meta(chapter_id)
    plan = latest_plan(chapter_id)
    with db.tx() as conn:
        last = conn.execute(
            "SELECT * FROM sessions WHERE chapter_id = ? ORDER BY updated_at DESC LIMIT 1",
            (chapter_id,),
        ).fetchone()
        progress = db.rows(conn.execute("SELECT * FROM progress WHERE chapter_id = ?", (chapter_id,)))
        source_ok = conn.execute("SELECT COUNT(*) AS n FROM chunks WHERE chapter_id = ?", (chapter_id,)).fetchone()["n"]
    return {
        "chapter": meta,
        "plan": plan["plan"] if plan else None,
        "source_available": bool(source_ok),
        "last_session": db.row_to_dict(last) if last else None,
        "progress": progress,
        "estimated_minutes": meta.get("estimated_minutes", 25),
    }


def start_or_resume(chapter_id: str, resume: bool = False, language: str | None = None) -> dict[str, Any]:
    overview = chapter_overview(chapter_id)
    if not overview["source_available"]:
        return {
            "error": "missing_source",
            "message": "This chapter has no indexed book text yet. Ask a parent to import the textbook.",
        }
    profile = _profile()
    chosen = language if TEACHER_MODE == "live" and language in {"en", mixed.CODE} else None
    if chosen and chosen != profile.get("preferred_language"):
        with db.tx() as conn:
            conn.execute("UPDATE learner_profile SET preferred_language = ? WHERE id = 1", (chosen,))
        profile = {**profile, "preferred_language": chosen}
    if resume and overview["last_session"] and overview["last_session"]["state"] not in {"COMPLETE"}:
        session = _session(overview["last_session"]["id"])
        if TEACHER_MODE == "live":
            session = _leave_doubt(session)
            pref = profile.get("preferred_language") or "en"
            now = session.get("language") or "en"
            if pref != now and pref in {"en", mixed.CODE} and (chosen or (now in {"en", mixed.CODE})):
                session = _switch(session, pref)
            if session["state"] == "WAIT_ANSWER" and not lesson.current(session):
                # Questions from before answers were stored are replaced.
                session = _save_session(session, state="TEACH", hint_level=0, pending_question_id=None, pending_question_text=None)
        if session["state"] == "WAIT_ANSWER" and session.get("pending_question_text"):
            spoken = session.get("last_sentence") or session["pending_question_text"]
            cur = lesson.current(session) if TEACHER_MODE == "live" else None
            if cur:
                spoken = f"{cur['spoken']} {cur['question']}"
                board = _lesson_board(session["chapter_id"], cur)
                if board != session.get("board"):
                    session = _save_session(session, board=board, board_reveal=len(board))
            turn = _public_turn(
                session,
                "WAIT_ANSWER",
                spoken,
                session.get("board") or [],
                True,
                None,
                [],
                session.get("pending_question_id"),
                session.get("pending_question_text"),
            )
            return {"session": public_session(session), "turn": turn, "resumed": True}
        turn = next_teacher_turn(session, intent="resume")
        return {"session": public_session(session), "turn": turn, "resumed": True}

    plan = overview["plan"] or latest_plan(chapter_id)["plan"]
    session_id = str(uuid.uuid4())
    now = db.utcnow()
    with db.tx() as conn:
        conn.execute(
            """
            INSERT INTO sessions(id, chapter_id, state, audio_state, state_version, plan_version, objective_index,
              section_index, board_json, board_reveal, language, pending_question_id, pending_question_text,
              last_sentence, checkpoint_json, doubt_stack_json, hint_level, mode, created_at, updated_at)
            VALUES (?, ?, 'READY', 'IDLE', 1, ?, 0, 0, '[]', 0, ?, NULL, NULL, NULL, '{}', '[]', 0, ?, ?, ?)
            """,
            (
                session_id,
                chapter_id,
                overview["plan"] and 1 or 1,
                profile.get("preferred_language") or "en",
                "continuous" if profile.get("continuous_mode") else "guided",
                now,
                now,
            ),
        )
    session = _session(session_id)
    require_transition("READY", "INTRO")
    nickname = profile.get("nickname") or "Student"
    title = overview["chapter"]["title"]
    spoken = (
        f"Hello {nickname}. Today we'll explore {title}. "
        f"I'll lead the class, and you can stop me any time to answer or ask a doubt."
    )
    turn = _public_turn(
        session,
        action="INTRO",
        spoken=spoken,
        board=[{"op": "show_text", "text": title}],
        wait=False,
        objective_id=(plan["objectives"][0]["id"] if plan and plan.get("objectives") else None),
    )
    session = _save_session(
        session,
        state="INTRO",
        last_sentence=spoken,
        board=turn["boardOps"],
        board_reveal=1,
        checkpoint={"after": "intro"},
    )
    prefetch_turn(session, "intro_done")
    return {"session": public_session(session), "turn": turn, "resumed": False, "plan": plan}


def _schema(**fields: dict[str, Any]) -> dict[str, Any]:
    return {"type": "object", "properties": fields, "required": list(fields)}


_TEXT = {"type": "string"}


def _language(code: str | None) -> str:
    return LANGUAGES.get(code or "en", "English")


def _work_lang(code: str | None) -> str:
    """Mixed mode prepares and checks everything in English."""
    return "en" if code == mixed.CODE else (code or "en")


def _is_mixed(session: dict[str, Any]) -> bool:
    return TEACHER_MODE == "live" and session.get("language") == mixed.CODE


def _translator(session: dict[str, Any]):
    def call(name: str, user: str) -> str:
        cap = 200 if name == "to_english" else min(1600, 150 + len(user) * 2)
        # The workflow only passes on replies that carry spokenText.
        raw = _llm(session, "translate", ollama_client.build_request(load_prompt(name), user, _schema(spokenText=_TEXT), cap, temperature=0.1))
        return str(raw.get("spokenText") or "")
    return call


def _retell(session: dict[str, Any], text: str, known: list[str] | None = None) -> str:
    if known is None:
        cur = lesson.current(session) if session.get("id") else None
        known = [cur["spoken"], cur.get("question") or "", *lesson.reteachings(session["id"])] if cur else []
    return mixed.render(text, _translator(session), known)


def _shown_question(session: dict[str, Any], q: str | None) -> str | None:
    return (mixed.cached(q) or q) if q and _is_mixed(session) else q


def _prepare_mixed(session: dict[str, Any], built: dict[str, Any]) -> None:
    if _is_mixed(session):
        call = _translator(session)
        mixed.translate(built["spoken"], call)
        if built.get("question"):
            mixed.translate(built["question"], call)


def _switch(session: dict[str, Any], code: str) -> dict[str, Any]:
    session = _save_session(session, language=code)
    with _prefetch_lock:
        _prefetch.pop(session["id"], None)
    cur = lesson.current(session)
    if cur and session.get("pending_question_text") and re.search(r"[\u0900-\u0d7f]", cur["spoken"]):
        # This lesson was written in another language, so build it again in English.
        try:
            objective = _objectives(session["chapter_id"])[session["objective_index"]]
            built = _build_lesson(session, objective, [], "continue")
        except Exception as exc:
            log.warning("Could not rebuild the lesson in English: %s", exc)
            return _save_session(session, state="TEACH", pending_question_id=None, pending_question_text=None)
        cur = {**built, "index": session["objective_index"]}
        lesson.save(session["id"], "lesson", cur)
        board = _lesson_board(session["chapter_id"], cur)
        session = _save_session(session, pending_question_text=cur["question"], board=board, board_reveal=len(board), hint_level=0)
    return session


def set_language(session_id: str, code: str) -> dict[str, Any]:
    """Switch between English and mixed mode in the middle of a lesson."""
    if code not in {"en", mixed.CODE}:
        raise ValueError("Unsupported language")
    before = _session(session_id)
    shown = _last_outside(before)
    session = _leave_doubt(before)
    if session["state"] == "PAUSED":
        session = _save_session(session, state="WAIT_ANSWER" if session.get("pending_question_text") else "TEACH")
    session = _switch(session, code)
    with db.tx() as conn:
        conn.execute("UPDATE learner_profile SET preferred_language = ? WHERE id = 1", (code,))
    if shown and shown.get("lang") == "en":
        return _outside_reply(session, shown["a"], shown.get("m") or "")
    cur = lesson.current(session)
    if cur and session.get("pending_question_text"):
        again = lesson.reteachings(session_id)
        return _say(session, "WAIT_ANSWER", f"{again[-1] if again else cur['spoken']} {cur['question']}")
    if session["state"] in {"INTRO", "TEACH"}:
        prefetch_turn(session, "continue")
    return {"session": public_session(session), "turn": None}


def _token_cap(code: str | None, base: int) -> int:
    # Indic scripts need several times more tokens per word.
    return base if (code or "en") == "en" else base * 4


def _excerpts(passages: list[dict[str, Any]], budget: int = EXCERPT_BUDGET) -> tuple[str, list[str]]:
    parts: list[str] = []
    ids: list[str] = []
    left = budget
    for p in passages:
        text = str(p.get("text") or "").strip()
        if not text or left < 200:
            continue
        # Non-Latin characters cost roughly four times as many tokens.
        cost = 4 if sum(ord(ch) > 0x900 for ch in text[:200]) > 50 else 1
        text = text[: left // cost]
        left -= len(text) * cost
        parts.append(text)
        pid = p.get("id") or p.get("chunk_id")
        if pid:
            ids.append(str(pid))
    return "\n---\n".join(parts), ids


def _objectives(chapter_id: str) -> list[dict[str, Any]]:
    return ((latest_plan(chapter_id) or {}).get("plan") or {}).get("objectives") or []


_chapter_flags: dict[str, tuple[bool, bool]] = {}


def _flags(chapter_id: str) -> tuple[bool, bool]:
    if chapter_id not in _chapter_flags:
        text = "\n".join(c["text"] for c in retrieval.chapter_chunks(chapter_id))
        scanned = retrieval.chapter_is_scanned(chapter_id)
        _chapter_flags[chapter_id] = (scanned and lesson.is_congruence(text), scanned)
    return _chapter_flags[chapter_id]


def _clean(chapter_id: str, text: str) -> str:
    congruence, scanned = _flags(chapter_id)
    return lesson.teaching_text(text, congruence, scanned)


def _llm(session: dict[str, Any], intent: str, request: dict[str, Any], workflow: str = "tutor-turn", **extra: Any) -> dict[str, Any]:
    return n8n_client.invoke(workflow, {
        "sessionId": session["id"], "turnId": str(uuid.uuid4()), "stateVersion": session["state_version"],
        "intent": intent, "ollamaRequest": request, **extra,
    })


def _sentence(text: str) -> str:
    text = text.strip()
    return text if not text or text[-1] in ".!?।" else text + "."


def _speakable(text: str) -> str:
    """The voice cannot read some symbols, so spell them out."""
    text = re.sub(r"(symbol|sign)\s*['\"]?≅['\"]?", r"congruence \1", text, flags=re.I)
    text = re.sub(r"\s*≅\s*", " is congruent to ", text)
    text = re.sub(r"(\d)\s*°", r"\1 degrees", text)
    text = re.sub(r"(?<=[\d)])\s*-\s*(?=[\d(]|[a-z]\b)|(?<=\b[a-z])\s*-\s*(?=[\d(]|[a-z]\b)", " minus ", text)
    text = re.sub(r"(?<![\w.])(\d+)/(\d+)(?![\w/])", r"\1 over \2", text)
    return re.sub(r"\s+", " ", text).strip()


def _generic_hint(draft: dict[str, str]) -> str:
    q = draft["question"]
    if lesson.equation_in(q):
        return "Do the same operation on both sides until the variable is alone."
    if q.startswith("I think of a number"):
        return "Call the number x, write an equation, and solve it."
    if q.startswith("The HCF of two numbers"):
        return "The product of the HCF and LCM equals the product of the two numbers."
    if draft.get("verified"):
        return "Use the same steps as in my example, one at a time."
    return "Think back to the rule I just explained."


def _use(draft: dict[str, str], pair: tuple[str, str]) -> None:
    draft["question"], draft["answer"] = pair
    draft["verified"] = "1"
    draft["hint"] = _generic_hint(draft)


def _review(excerpts: str, draft: dict[str, str], lang: str, strict: bool = True, topic: str = "", maths: bool = True) -> str:
    """Return a description of what is wrong with a draft lesson, or ''."""
    if lang != "en":
        return ""
    spoken = draft["spoken"] = lesson.tidy_explanation(draft["spoken"])
    question, answer = draft["question"], draft["answer"]
    bad = lesson.false_arithmetic(spoken)
    if bad:
        head = lesson.drop_example(spoken)
        if strict or head == spoken or lesson.false_arithmetic(head):
            return f"The explanation has wrong arithmetic: {bad}."
        spoken = draft["spoken"] = head
    thin = lesson.thin_explanation(spoken) if strict else None
    if thin:
        return thin

    def fresh() -> tuple[str, str] | None:
        return lesson.practice(spoken, topic) if maths else None

    problem = lesson.question_problem(question, answer)
    if not problem and lesson.gives_away(spoken, question, answer):
        problem = "The question depends on data from the example. Ask about the idea you explained."
    if not problem and lesson.mentions_hidden_figure(spoken, question):
        problem = "That question needs a figure. Ask about the rule in general words, without letter names."
    if not problem:
        label = lesson.unknown_label(spoken, question, answer)
        if label:
            problem = f"The answer uses {label}, which you never mentioned. Explain the idea without point labels."
    if problem:
        alt = fresh() if re.search(r"\d|\b(mean|median|mode|range|average|hcf|lcm)\b", f"{question} {answer}", re.I) else None
        if not alt and not strict:
            alt = fresh()
        if alt:
            _use(draft, alt)
            return ""
        return problem
    if re.search(r"graph", topic, re.I) and lesson.check_maths(question, answer):
        return "Ask about what such a graph is used for or how to read it, not a calculation."
    if lesson.repeats_example(spoken, question, answer):
        alt = lesson.vary(question) or fresh()
        if alt and lesson.too_hard(*alt):
            alt = fresh() or alt
        if alt:
            _use(draft, alt)
            return ""
        if strict:
            return "The explanation already gives away the answer. Ask about different numbers or about the rule."
        # Keep the rule and let the student work the example.
        head = re.split(r"(?<=[.!?])\s+(?=(?:For )?[Ee]xample|E\.g|For instance)", spoken)[0]
        if head != spoken and len(head.split()) >= 8:
            draft["spoken"] = spoken = head
    checked = lesson.check_maths(question, answer)
    if checked and lesson.too_hard(question, checked[0]):
        alt = fresh()
        if alt:
            _use(draft, alt)
            return ""
    if not checked and maths and lesson.correspondence(question, answer):
        checked = (lesson.correspondence(question, answer), True)
    if checked:
        draft["answer"], draft["verified"] = checked[0], "1"
    elif maths and lesson.unchecked_calculation(question, answer):
        # A made-up calculation we cannot verify is the usual source of wrong answers.
        alt = fresh()
        if alt:
            _use(draft, alt)
            return ""
        nums = set(re.findall(r"\d+(?:\.\d+)?", f"{question} {answer}"))
        if not nums <= set(re.findall(r"\d+(?:\.\d+)?", excerpts)):
            return "Do not invent calculations. Ask about the rule or definition you explained."
    if not draft["hint"] or lesson.leaks(draft["hint"], draft["answer"]):
        draft["hint"] = _generic_hint(draft)
    # A non-numeric answer should come from the lesson or the excerpt.
    aw = lesson.content_words(draft["answer"])
    if strict and not checked and len(aw) >= 2 and not (aw & lesson.content_words(spoken + " " + excerpts)):
        return "The answer is not covered by the explanation. Ask about what you explained."
    return ""


def _build_lesson(session: dict[str, Any], objective: dict[str, Any], passages: list[dict[str, Any]], intent: str) -> dict[str, Any]:
    lang = _work_lang(session.get("language"))
    cid = session["chapter_id"]
    own = retrieval.lesson_passages(cid, objective.get("evidenceIds") or []) or passages[:1]
    cleaned = [{**p, "text": _clean(cid, str(p.get("text") or ""))} for p in own]
    excerpts, ids = _excerpts(cleaned, 3200)
    if not excerpts:
        excerpts = str(objective.get("summary") or "")
    part = re.match(r"(.*)\s*\(part (\d+)\)$", objective.get("title") or "")
    if part and part.group(2) != "1":
        # Later parts are mostly worked examples, so keep the opening definition in view.
        raw_text = "\n".join(str(p.get("text") or "") for p in own)
        rest = lesson.skip_leftover_exercises(raw_text)
        if rest != raw_text:
            excerpts = _clean(cid, rest)[:3200]
        first = next((o for o in _objectives(cid) if o.get("title") == f"{part.group(1)} (part 1)"), None)
        opening = retrieval.lesson_passages(cid, (first or {}).get("evidenceIds") or [])
        if opening:
            intro = _clean(cid, str(opening[0].get("text") or ""))[:700].rsplit(" ", 1)[0]
            excerpts = (f"{excerpts[:2600]}\n(Background from an earlier part, already taught. Use it only to recall a rule. "
                        f"Teach the new idea or method from the text above:)\n{intro}")
    key = lesson.cache_key(cid, objective["id"], lang, excerpts)
    hit = lesson.cached(key)
    if hit:
        return hit
    meta = retrieval.chapter_meta(cid)
    topic = re.sub(r"\s*\(part \d+\)$", "", objective.get("title") or "")
    header = f"Language: {_language(lang)}\nChapter: {meta['title']}\nTopic: {topic}\n"
    # "working" comes before the answer so the model works it out first. It is not shown.
    schema = _schema(spokenText=_TEXT, questionText=_TEXT, working=_TEXT, expectedAnswer=_TEXT, hint=_TEXT, boardText=_TEXT)
    feedback = ""
    draft: dict[str, str] = {}
    problem = ""
    for attempt in range(3):
        user = f"{header}Excerpt:\n{excerpts}{feedback}"
        raw = _llm(session, intent, ollama_client.build_request(
            load_prompt("tutor"), user, schema, _token_cap(lang, 480), temperature=0.2 + 0.15 * attempt),
            objectiveId=objective["id"])
        draft = {k: str(raw.get(src) or "").strip() for k, src in
                 (("spoken", "spokenText"), ("question", "questionText"), ("answer", "expectedAnswer"),
                  ("hint", "hint"), ("board", "boardText"))}
        if not draft["spoken"]:
            raise ValueError("Empty tutor turn")
        problem = _review(excerpts, draft, lang, strict=attempt < 2, topic=topic, maths=meta.get("subject_id") == "math")
        if not problem:
            break
        log.warning("Lesson draft rejected for %s: %s | %s", topic, problem, draft["question"])
        feedback = f"\n\nYour previous draft was rejected: {problem}\nRejected question: {draft['question']}\nWrite a better, simpler lesson."
    if problem:
        # Fall back to a safe question about the explanation itself.
        if lesson.false_arithmetic(draft["spoken"]):
            kept = [x for x in re.split(r"(?<=[.!?])\s+", draft["spoken"]) if not lesson.false_arithmetic(x) and not re.search(r"\d", x)]
            if not kept:
                raise ValueError("Lesson draft kept failing checks")
            draft["spoken"] = " ".join(kept)
        if lang == "en":
            draft.update(question="In your own words, what is the main idea I just explained?",
                         answer=_first_sentences(draft["spoken"], 1), hint="Think about the main rule I just explained.")
            draft.pop("verified", None)
            alt = lesson.practice(draft["spoken"], topic) if meta.get("subject_id") == "math" else None
            if alt:
                _use(draft, alt)
    result = {**draft, "sourceIds": ids[:1], "excerpt": excerpts, "topic": topic, "chapter": meta["title"]}
    lesson.cache(key, result)
    return result


def _lesson_board(chapter_id: str, built: dict[str, Any], title: str = "") -> list[dict[str, Any]]:
    """Only show what this lesson is about."""
    board: list[dict[str, Any]] = [{"op": "show_text", "text": built.get("board") or title or built.get("topic") or ""}]
    if retrieval.chapter_meta(chapter_id).get("subject_id") == "math":
        fig = diagrams.choose(built.get("chapter") or "", built.get("topic") or title, built.get("spoken") or "",
                              built.get("question") or "", built.get("excerpt") or "")
        if fig:
            board.append(fig)
    return board


def refresh_board(session: dict[str, Any]) -> dict[str, Any]:
    """Add a diagram to a lesson that was opened before diagrams existed."""
    if TEACHER_MODE != "live" or any(op.get("op") == "diagram" for op in session.get("board") or []):
        return session
    cur = lesson.current(session)
    board = _lesson_board(session["chapter_id"], cur) if cur else []
    if len(board) > 1:
        try:
            return _save_session(session, board=board, board_reveal=len(board))
        except RuntimeError:
            return _session(session["id"])
    return session


def _generate_turn(session: dict[str, Any], objective: dict[str, Any], passages: list[dict[str, Any]], intent: str) -> dict[str, Any]:
    built = _build_lesson(session, objective, passages, intent)
    spoken, question = built["spoken"], built["question"]
    if question and question.lower().rstrip("?.! ") not in spoken.lower():
        spoken = f"{spoken} {question}"
    board = _lesson_board(session["chapter_id"], built, objective.get("title") or "")
    _prepare_mixed(session, built)
    return {
        "turnId": str(uuid.uuid4()),
        "objectiveId": objective["id"],
        "action": "ASK" if question else "TEACH",
        "spokenText": spoken,
        "boardOps": board,
        "questionId": f"{objective['id']}-live" if question else None,
        "questionText": question or None,
        "waitForStudent": bool(question),
        "sourceIds": built["sourceIds"],
        "lesson": {**built, "index": session["objective_index"]},
    }


def _prefetch_key(session: dict[str, Any]) -> tuple[Any, ...]:
    return (session["objective_index"], session.get("language") or "en")


def prefetch_turn(session: dict[str, Any], intent: str = "continue") -> None:
    """Start generating the next turn while the current one is being spoken."""
    if TEACHER_MODE != "live":
        return
    try:
        plan_row = latest_plan(session["chapter_id"])
        objectives = ((plan_row or {}).get("plan") or {}).get("objectives") or []
        if session["objective_index"] >= len(objectives):
            return
        objective = objectives[session["objective_index"]]
        passages = retrieval.assigned_passages(session["chapter_id"], objective.get("evidenceIds") or [])
        key = _prefetch_key(session)
        with _prefetch_lock:
            current = _prefetch.get(session["id"])
            if current and current[0] == key:
                return
            if len(_prefetch) > 8:
                _prefetch.pop(next(iter(_prefetch)))[1].cancel()
            _prefetch[session["id"]] = (key, _prefetch_pool.submit(_generate_turn, dict(session), objective, passages, intent))
    except Exception as exc:
        log.warning("Could not prefetch turn: %s", exc)


def _prepare_next(session: dict[str, Any]) -> None:
    """Build the following lesson while the student thinks."""
    try:
        objectives = _objectives(session["chapter_id"])
        nxt = session["objective_index"] + 1
        if nxt < len(objectives) and len(_prefetch) < 4:
            ahead = {**session, "objective_index": nxt}
            _prefetch_pool.submit(_safe_build, ahead, objectives[nxt])
    except Exception as exc:
        log.warning("Could not prepare next lesson: %s", exc)


def _safe_build(session: dict[str, Any], objective: dict[str, Any]) -> None:
    try:
        _prepare_mixed(session, _build_lesson(session, objective, [], "continue"))
    except Exception as exc:
        log.warning("Could not prepare next lesson: %s", exc)


def _take_prefetched(session: dict[str, Any]) -> dict[str, Any] | None:
    with _prefetch_lock:
        entry = _prefetch.pop(session["id"], None)
    if not entry:
        return None
    key, future = entry
    if key != _prefetch_key(session):
        future.cancel()
        return None
    return future.result(timeout=200)


def next_teacher_turn(session: dict[str, Any], intent: str = "continue") -> dict[str, Any]:
    plan_row = latest_plan(session["chapter_id"])
    if not plan_row:
        raise RuntimeError("No lesson plan")
    plan = plan_row["plan"]
    objectives = plan.get("objectives") or []
    if session["objective_index"] >= len(objectives):
        return finish_sequence(session)
    objective = objectives[session["objective_index"]]
    passages = retrieval.assigned_passages(session["chapter_id"], objective.get("evidenceIds") or [])
    if TEACHER_MODE == "live":
        try:
            raw = _take_prefetched(session) or _generate_turn(session, objective, passages, intent)
            if raw.get("lesson") and _is_mixed(session):
                turn = validate_public_turn({**session, "language": "en"}, raw, passages)
                turn["caption"] = turn["spokenText"] = _retell(session, turn["caption"], [raw["lesson"]["spoken"], raw["lesson"].get("question") or ""])
                if not mixed.has_malayalam(turn["caption"]):
                    turn["spokenText"] = _speakable(turn["caption"])
                turn["questionText"] = _shown_question(session, turn["questionText"])
                turn["language"] = mixed.CODE
                raw = {**raw, "english": raw["spokenText"]}
            else:
                turn = validate_public_turn(session, raw, passages)
            if raw.get("lesson"):
                turn["bookPage"] = _book_page(session, raw["lesson"])
            wait = bool(turn.get("waitForStudent"))
            _save_session(
                session,
                state="WAIT_ANSWER" if wait else "TEACH",
                last_sentence=raw.get("english") or turn.get("spokenText"),
                board=turn.get("boardOps") or [],
                board_reveal=max(1, len(turn.get("boardOps") or [])),
                pending_question_id=turn.get("questionId") if wait else None,
                pending_question_text=(raw.get("questionText") if raw.get("english") else turn.get("questionText")) if wait else None,
                checkpoint={"objective": objective["id"], "state": "WAIT_ANSWER" if wait else "TEACH"},
            )
            if raw.get("lesson"):
                lesson.save(session["id"], "lesson", raw["lesson"])
            if not wait:
                prefetch_turn(session)
            else:
                _prepare_next(session)
            return turn
        except Exception as exc:
            # Live path failed: do not silently invent a chapter. Use source excerpts only.
            log.warning("Live tutor-turn failed, using source excerpts: %s", exc)
    return fixture_teacher_turn(session, objective, passages, intent)


def _evaluation_request(session: dict[str, Any], qid: str | None, text: str) -> dict[str, Any]:
    ctx = private_rubric(session["id"], qid)
    lang = _work_lang(ctx["language"])
    rubric = {k: v for k, v in (ctx["rubric"] or {}).items() if k in {"answer", "accepted"} and v}
    question = ctx["questionText"] or ctx["lastTeacherSentence"] or ""
    cur = lesson.current(session)
    if cur:
        user = f"Chapter: {cur['chapter']}\nTopic: {cur['topic']}\nTeacher explained: {cur['spoken']}\nLanguage: {_language(lang)}\n"
        rubric = rubric or {"answer": cur["answer"]}
    else:
        excerpts, _ = _excerpts([{"text": e} for e in ctx["excerpts"][:1]], 2000)
        user = f"Background: {excerpts}\nLanguage: {_language(lang)}\n"
    if rubric:
        user += f"Expected answer: {json.dumps(rubric, ensure_ascii=False) if len(rubric) > 1 else rubric['answer']}\n"
    user += f"Question: {question}\nStudent answer: {text[:800]}"
    schema = _schema(
        verdict={"type": "string", "enum": ["correct", "partially_correct", "incorrect", "unclear",
                                            "needs_explanation", "needs_repeat", "has_doubt"]},
        feedback=_TEXT,
        next_hint=_TEXT,
    )
    return ollama_client.build_request(load_prompt("evaluator"), user, schema, _token_cap(lang, 140), temperature=0.0)


def _say(session: dict[str, Any], action: str, spoken: str, wait: bool = True, **extra: Any) -> dict[str, Any]:
    lesson.save(session["id"], "said", {"text": spoken})
    fresh = _session(session["id"])
    turn = _public_turn(fresh, action, spoken, fresh.get("board") or [], wait, None, [],
                        fresh.get("pending_question_id"), fresh.get("pending_question_text"))
    return {"session": public_session(fresh), "turn": turn, **extra}


def _move_on(session: dict[str, Any], spoken: str, **extra: Any) -> dict[str, Any]:
    session = _advance_objective(_save_session(session, doubt_stack=[]))
    if session["state"] == "COMPLETE":
        turn = finish_sequence(session)
        turn["spokenText"] = turn["caption"] = f"{_retell(session, spoken, []) if _is_mixed(session) else spoken} {turn['spokenText']}"
        return {"session": public_session(_session(session["id"])), "turn": turn, **extra}
    session = _save_session(session, last_sentence=spoken, state="TEACH")
    prefetch_turn(session)
    return _say(session, "TEACH", spoken, False, **extra)


def skip_ahead(session: dict[str, Any]) -> dict[str, Any]:
    cur = lesson.current(session)
    spoken = f"All right. The answer is: {_sentence(cur['answer'])} Let us move on." if cur and cur.get("answer") else "All right, let us move on."
    return _move_on(session, spoken)


def _live_hint(session: dict[str, Any], cur: dict[str, Any], lead: str = "Here is a hint.") -> dict[str, Any]:
    level = int(session.get("hint_level") or 0)
    if level >= 2:
        return skip_ahead(session)
    spoken = f"{lead} {_sentence(cur.get('hint') or _first_sentences(cur['spoken'], 1))} {cur['question']}"
    session = _save_session(session, state="WAIT_ANSWER", doubt_stack=[], hint_level=level + 1, last_sentence=spoken)
    return _say(session, "HINT", spoken)


def _leave_doubt(session: dict[str, Any]) -> dict[str, Any]:
    if session["state"] != "DOUBT":
        return session
    stack = session.get("doubt_stack") or []
    first = stack[0] if stack else {}
    state = "WAIT_ANSWER" if session.get("pending_question_text") else (first.get("state") or "TEACH")
    if state in {"DOUBT", "WAIT_ANSWER"} and not session.get("pending_question_text"):
        state = "TEACH"
    return _save_session(session, state=state, doubt_stack=[])


def _live_student(session: dict[str, Any], text: str, mode: str | None, cmd: str | None = None) -> dict[str, Any]:
    cur = lesson.current(session)
    if not cmd:
        if _is_mixed(session):
            own = intent.strip_echo(text, mixed.recent())
            if own != text:
                if not own:
                    return _live_student(session, text, mode, "repeat")
                text = own
        want = mixed.switch_request(text)
        now = session.get("language") or "en"
        if want and (want == now or (want == mixed.CODE and now == "ml")) and len(text.split()) <= 8:
            return _live_student(session, text, mode, "explain" if re.search(r"explain|understand", text, re.I) else "repeat")
        if want and want != now and not (want == mixed.CODE and now == "ml"):
            res = set_language(session["id"], want)
            if res["turn"]:
                return res
            session = _session(session["id"])
            turn = next_teacher_turn(session, intent="continue")
            return {"session": public_session(_session(session["id"])), "turn": turn}
        if _is_mixed(session) or mixed.has_malayalam(text):
            text = mixed.to_english(text, _translator(session))
    if cur and not cmd:
        # A child may paste the teacher's words along with their request.
        own = intent.strip_echo(text, [f"{cur['spoken']} {cur['question']}", session.get("last_sentence") or ""])
        if own != text:
            if not own:
                return _live_student(session, text, mode, "repeat")
            text = own
    cmd = cmd or lesson.command(text)
    waiting = bool(session.get("pending_question_text"))
    if cmd in {"explain", "repeat"} and not re.search(r"\b(question|lesson|topic|chapter)\b", text, re.I):
        shown = _last_outside(session)
        if shown and cmd == "repeat":
            return _outside_reply(session, shown["a"], shown.get("m") or "")
        if shown and cloud.available():
            res = _live_doubt(session, f"I did not understand your answer. Please explain it again more simply: {shown['q']}", follow=True)
            if res:
                return res
    if session["state"] == "PAUSED":
        session = _save_session(session, state="WAIT_ANSWER" if waiting else "TEACH")
    if cmd == "next" or (session["state"] == "DOUBT" and lesson.is_ack(text)):
        if session["state"] == "DOUBT":
            return resume_from_doubt(session)
        if waiting:
            return skip_ahead(session)
        turn = next_teacher_turn(session, intent="continue")
        return {"session": public_session(_session(session["id"])), "turn": turn}
    if cmd == "repeat":
        if cur and waiting:
            again = lesson.reteachings(session["id"])
            only_q = re.search(r"\bquestion\b", text, re.I) and not re.search(r"lesson|topic|explain", text, re.I)
            spoken = cur["question"] if only_q else f"{again[-1] if again else cur['spoken']} {cur['question']}"
        else:
            spoken = session.get("pending_question_text") or session.get("last_sentence") or "Let us begin."
        return _say(_leave_doubt(session), "WAIT_ANSWER", spoken, waiting)
    if cmd == "explain":
        return _reteach(session, cur, text) if cur else _live_doubt(session, text, explain=True)
    if cmd == "reveal" and waiting:
        return skip_ahead(session)
    if cmd == "dontknow" and waiting and cur and (mode == "doubt" or (int(session.get("hint_level") or 0) >= 1 and not lesson.reteachings(session["id"]))):
        return _reteach(session, cur, text)
    if cmd in {"hint", "dontknow"} and waiting and cur:
        return _live_hint(session, cur, "That is all right. Here is a hint." if cmd == "dontknow" else "Here is a hint.")
    if cmd == "doubt" or mode == "doubt":
        return _live_doubt(session, text)
    session = _leave_doubt(session)
    if not waiting:
        turn = next_teacher_turn(session, intent="continue")
        return {"session": public_session(_session(session["id"])), "turn": turn}
    return evaluate_answer(session, text)


def _quick_grade(cur: dict[str, Any], text: str) -> dict[str, Any] | None:
    if cur.get("verified") and "×" in (cur.get("answer") or ""):
        given_f = lesson.factors_in(text)
        if given_f is None:
            return None
        if given_f == lesson.factors_in(cur["answer"]):
            return {"verdict": "correct", "feedback": f"Well done! {cur['answer']} is correct.", "next_hint": ""}
        return {"verdict": "incorrect", "feedback": "Not quite.", "next_hint": cur.get("hint") or ""}
    expected = lesson.number_in(cur.get("answer") or "")
    given = lesson.number_in(text)
    if expected is None or given is None:
        return None
    if expected == given:
        return {"verdict": "correct", "feedback": f"Well done! {cur['answer']} is correct.", "next_hint": ""}
    return {"verdict": "incorrect", "feedback": "Not quite.", "next_hint": cur.get("hint") or ""}


def _focus(text: str, words: set[str], size: int) -> str:
    if len(text) <= size:
        return text
    low = text.lower()
    spots = [low.find(w) for w in words if w in low]
    start = max(0, min(spots, default=0) - 300)
    return text[start:start + size]


_OPENERS = ["No problem, let us go through it again slowly.", "That is all right. Let me try another way.", "Take your time. Let us look at it once more."]


_APPROACHES = [
    "Give the plain meaning first, then one slow example.",
    "Start from a concrete everyday situation or picture that was not used before, and use new numbers. Do not reuse any earlier comparison.",
    "Break the idea into the smallest possible steps, using the smallest numbers and very short sentences. Use new numbers.",
    "Show one case where the idea applies and one where it does not, then say how to tell them apart.",
]


def _reteach(session: dict[str, Any], cur: dict[str, Any], text: str) -> dict[str, Any]:
    """Teach the same idea again in simpler words, keeping the same question waiting."""
    lang = _work_lang(session.get("language"))
    taught, question, answer = cur["spoken"], cur.get("question") or "", cur.get("answer") or ""
    earlier = lesson.reteachings(session["id"])
    calc = bool(cur.get("verified"))
    sample = worked.example(question, len(earlier)) if calc else None
    user = (f"Language: {_language(lang)}\nChapter: {cur['chapter']}\nCurrent topic: {cur['topic']}\n"
            f"Background from the book:\n{_focus(cur.get('excerpt') or '', lesson.content_words(taught), 1200)}\n\n"
            f"What you taught: {taught}\n")
    for e in earlier[-2:]:
        user += f"Earlier attempt that did not help: {e}\n"
    user += f"Approach for this attempt: {_APPROACHES[len(earlier) % len(_APPROACHES)]}\n"
    if sample:
        user += f"Worked example to use: {sample}\n"
    elif calc:
        user += f"Pending question (do not use these numbers): {question}\n"
    else:
        user += f"Pending question: {question}\nYour explanation must still give the child what they need to answer it: {answer}\n"
    user += f"Child says: {text[:400]}"

    spoken, note = "", ""
    for attempt in range(2):
        try:
            raw = _llm(session, "doubt", ollama_client.build_request(
                load_prompt("remedial"), user + note, _schema(spokenText=_TEXT), _token_cap(lang, 320),
                temperature=0.3 + 0.1 * min(len(earlier), 3)), doubt=text)
            spoken = lesson.drop_praise(str(raw.get("spokenText") or "").strip())
        except Exception as exc:
            log.warning("Re-explanation failed: %s", exc)
            spoken = ""
            break
        if lang != "en" or not spoken:
            break
        spoken = re.sub(r"[*_#]+", "", re.sub(r"\s+", " ", spoken)).strip()
        spoken = re.sub(r"(?<=[\w)])\s*[øØ]\s*(?=[\d(])", " ÷ ", spoken)
        spoken = re.sub(r"(?<=[\d)])\s+[xX]\s+(?=[\d(\-])", " × ", spoken)
        parts = re.split(r"(?<=[.!?])\s+", spoken)
        if len(parts) > 2 and re.match(r"(let us|let's|let me|okay|ok|sure|of course|no problem|don't worry|do not worry)\b", parts[0], re.I) \
                and re.search(r"again|simpl|slow|another way|differently|worry|problem|^(okay|ok|sure)", parts[0], re.I) and not re.search(r"\d", parts[0]):
            parts.pop(0)
        while len(parts) > 1 and parts[-1].endswith("?"):
            parts.pop()
        spoken = " ".join(parts)
        bad = lesson.false_arithmetic(spoken) or worked.wrong_solution(spoken)
        if not bad and calc and lesson.repeats_example(spoken, question, answer):
            bad = "it solves the pending question"
        if not bad:
            break
        log.warning("Re-explanation rejected: %s", bad)
        note = f"\nYour last draft had a mistake ({bad}). Write it again carefully."
        spoken = ""
    if not spoken:
        spoken = f"{_first_sentences(taught, 2)} {sample}" if sample else taught

    lead = _OPENERS[min(len(earlier), len(_OPENERS) - 1)] if lang == "en" else ""
    waiting = bool(session.get("pending_question_text"))
    full = " ".join(x for x in (lead, spoken) if x)
    if waiting:
        full += f" Now try this. {question}" if lang == "en" else f" {question}"
    lesson.save(session["id"], "reteach", {"text": spoken})

    board = session.get("board") or []
    if re.search(r"\d", spoken):
        # Redraw only when the new explanation brings numbers of its own.
        fresh = _lesson_board(session["chapter_id"], {**cur, "spoken": f"{spoken} {sample or ''}".strip()})
        if len(fresh) > 1 and (len(board) < 2 or fresh[1].get("rule", True) or not board[1].get("rule")):
            board = fresh
    session = _save_session(_leave_doubt(session), last_sentence=full, board=board, board_reveal=max(1, len(board)))
    return _say(session, "RETEACH", full, True, counts_as_attempt=False)


def _last_outside(session: dict[str, Any]) -> dict[str, Any] | None:
    """The outside answer the child is looking at right now."""
    if session.get("state") != "DOUBT":
        return None
    last = lesson.outside_answers(session["id"], 1)
    return last[0] if last and last[0]["a"] == session.get("last_sentence") else None


def _live_doubt(session: dict[str, Any], text: str, explain: bool = False, follow: bool = False) -> dict[str, Any]:
    cid = session["chapter_id"]
    lang = _work_lang(session.get("language"))
    cur = lesson.current(session)
    objectives = _objectives(cid)
    obj = objectives[min(session["objective_index"], len(objectives) - 1)] if objectives else {}
    if cur:
        excerpt, topic, chapter = cur["excerpt"], cur["topic"], cur["chapter"]
        taught, question = cur["spoken"], cur["question"]
    else:
        own = retrieval.lesson_passages(cid, obj.get("evidenceIds") or [])
        excerpt, _ = _excerpts([{**p, "text": _clean(cid, p["text"])} for p in own], 3000)
        topic, chapter = obj.get("title") or "", retrieval.chapter_meta(cid)["title"]
        taught, question = session.get("last_sentence") or "", session.get("pending_question_text") or ""

    other = ""
    hits: list[dict[str, Any]] = []
    helper = not explain and cloud.available()
    if not explain:
        asked = lesson.content_words(text)
        here = lesson.content_words(f"{excerpt} {taught} {question} {topic}")
        missing = asked - here
        if missing:
            own_ids = set((cur or {}).get("sourceIds") or obj.get("evidenceIds") or [])
            try:
                hits = retrieval.fuse_doubt(cid, " ".join(sorted(asked)))["passages"]
            except Exception:
                hits = []
            pool = [(h.get("chunk_id"), str(h.get("text") or "")) for h in hits]
            pool += [(ch["id"], ch["text"]) for ch in retrieval.chapter_chunks(cid)]
            best, score = None, 0.0
            for chunk_id, body in pool:
                if chunk_id in own_ids:
                    continue
                words = lesson.content_words(body)
                low = body.lower()
                s = sum(1 + min(low.count(w), 6) / 10 for w in missing & words)
                if s > score:
                    best, score = body, s
            if best and (score >= 2 or score >= 1.3 or len(missing) * 2 >= len(asked)):
                other = _focus(_clean(cid, best), missing, 1800)

    history = "\n".join(lesson.recent(session["id"])[:-1])
    tried = False

    def outside() -> dict[str, Any] | None:
        nonlocal tried
        tried = True
        return _cloud_doubt(session, text, cur, topic, excerpt, other, hits, history)

    local_history = history
    if follow:
        return outside()  # type: ignore[return-value]
    if helper:
        earlier = lesson.outside_answers(session["id"])
        same = next((e for e in earlier if _plain_q(e["q"]) == _plain_q(text) and e.get("lang") == lang), None)
        if same:
            return _outside_reply(session, same["a"], same.get("m") or "")
        # Answers from outside the book must not make the book look as if it covers that topic.
        gone = [e["a"][:120] for e in earlier] + [e["q"][:120] for e in earlier]
        local_history = "\n".join(h for h in history.split("\n") if not any(g and g in h for g in gone))
        if _needs_outside(session, text, cur, chapter, topic, excerpt, other, taught, question, earlier, in_doubt=session["state"] == "DOUBT"):
            res = outside()
            if res:
                return res
            if lang == "en":
                return _doubt_reply(session, _NO_LOOKUP)

    if not helper and not explain and not other and lang == "en" and not _refers_back(text) and not re.search(r"\b(i|me|my|you|we)\b", text, re.I):
        asked = lesson.content_words(text)
        known = lesson.content_words(" ".join(ch["text"] for ch in retrieval.chapter_chunks(cid)) + f" {taught} {question} {chapter}")
        if asked and not (asked & known):
            return _doubt_reply(session, _NOT_CAUGHT)
    user = f"Language: {_language(lang)}\nChapter: {chapter}\nCurrent topic: {topic}\nExcerpt for current topic:\n{excerpt[:2600 if not other else 1500]}\n"
    if other:
        user += f"Excerpt from another part of this chapter:\n{other}\n"
    shown = question if question and not (cur and cur.get("verified")) else "none"
    user += f"\nTeacher explained: {taught}\nPending question: {shown}\n"
    if local_history:
        user += f"Recent conversation:\n{local_history}\n"
    user += f"Student says: {text[:600]}"
    schema = _schema(spokenText=_TEXT)
    try:
        raw = _llm(session, "doubt", ollama_client.build_request(
            load_prompt("remedial" if explain else "doubt"), user, schema, _token_cap(lang, 220), temperature=0.2), doubt=text)
        spoken = lesson.drop_praise(str(raw.get("spokenText") or "").strip())
        if not spoken:
            raise ValueError("empty")
    except Exception as exc:
        log.warning("Live doubt turn failed: %s", exc)
        raw = {}
        spoken = f"Let me say the main idea again. {taught}" if taught else "I could not answer that just now. Please ask again."
    if helper and not tried:
        gap = not raw
        if not gap and lang == "en":
            about = lesson.topic_words(text)
            # A reply that touches none of the question's subject is about something else.
            astray = bool(about) and not (about & lesson.stems(spoken)) and not _points_back(text)
            gap = bool(astray or lesson.false_arithmetic(spoken) or worked.wrong_solution(spoken) or _UNCOVERED.search(spoken))
        if gap:
            res = outside()
            if res:
                return res

    if cur and cur.get("verified"):
        val = lesson.number_in(cur["answer"])
        if val is not None:
            num = re.escape(lesson.show(val))
            leak = rf"(?:\b[a-z]\s*(?:=|is|equals)\s*{num}\b|\b(?:answer|result|mean|hcf|lcm|product|sum)\s+(?:is|=)\s*{num}\b)"
            parts = re.split(r"(?<=[.!?])\s+", spoken)
            kept = [x for x in parts if not re.search(leak, x, re.I) or x in taught]
            if len(kept) < len(parts):
                spoken = " ".join(kept + [f"For your question: {cur['hint']}"])

    if explain:
        if question and question.lower()[:25] not in spoken.lower():
            spoken = f"{spoken} {question}"
        session = _save_session(_leave_doubt(session), last_sentence=spoken)
        return _say(session, "RETEACH", spoken, bool(question))
    return _doubt_reply(session, spoken)


_NOT_CAUGHT = "Sorry, I did not quite catch that. Could you ask your question again in other words?"
_UNCOVERED = re.compile(r"(?:chapter|book|lesson|text)\s+(?:does not|doesn't|do not|did not)\s+(?:cover|mention|discuss|talk about|explain|say|include|tell)|(?:is not|isn't|not)\s+(?:covered|mentioned|discussed|part of)\s+(?:in\s+)?(?:this|the|our)\s+(?:chapter|book|lesson)|outside (?:of )?(?:this|the|our) (?:chapter|lesson)|i (?:do not|don't) know|i(?: am|'m) not sure", re.I)


_NO_LOOKUP = "This chapter does not cover that, and I could not look it up just now. Please ask me again in a little while."


def _plain_q(text: str) -> str:
    return " ".join(re.findall(r"\w+", text.lower()))


def _points_back(text: str) -> bool:
    return bool(re.search(r"\b(this|that|it|these|those|they|them|example|you said|here|there|above|previous)\b", text, re.I))


def _needs_outside(session: dict[str, Any], text: str, cur: dict[str, Any] | None, chapter: str, topic: str, excerpt: str,
                   other: str, taught: str, question: str, earlier: list[dict[str, Any]], in_doubt: bool) -> bool:
    about = lesson.topic_words(text)
    if about:
        book = lesson.stems(" ".join(ch["text"] for ch in retrieval.chapter_chunks(session["chapter_id"])) + f" {taught} {question} {chapter} {topic}")
        fresh = about - book
        if fresh and not (about & book) and not re.search(r"\d", text):
            return True
        if fresh and any(fresh & lesson.stems(f"{e['q']} {e['a']}") for e in earlier):
            return True
    elif earlier and in_doubt and earlier[0]["a"] == session.get("last_sentence"):
        return True  # "Why?" right after an outside answer continues that topic.
    user = (f"Chapter: {chapter}\nCurrent topic: {topic}\nTeacher explained: {taught}\nPending question: {question or 'none'}\n"
            f"Textbook material:\n{excerpt[:2200 if not other else 1400]}\n")
    if other:
        user += f"---\n{other[:1400]}\n"
    user += f"\nChild's message: {text[:500]}"
    try:
        raw = _llm(session, "route", ollama_client.build_request(
            load_prompt("doubt_route"), user, _schema(route={"type": "string", "enum": ["book", "outside"]}, spokenText=_TEXT), 30, temperature=0.0))
    except Exception as exc:
        log.warning("Could not route the doubt: %s", exc)
        return True
    return raw.get("route") == "outside"


def _outside_reply(session: dict[str, Any], spoken: str, retold: str = "") -> dict[str, Any]:
    if retold and _is_mixed(session):
        mixed.seed(spoken, retold)
    res = _doubt_reply(session, spoken)
    res["turn"]["outside"] = True
    return res


def _cloud_doubt(session: dict[str, Any], text: str, cur: dict[str, Any] | None, topic: str, excerpt: str, other: str,
                 hits: list[dict[str, Any]], history: str) -> dict[str, Any] | None:
    """Ask the cloud model about a doubt the book could not answer."""
    cid = session["chapter_id"]
    meta = retrieval.chapter_meta(cid)
    profile = _profile()
    name = profile.get("nickname") or ""
    lang = _work_lang(session.get("language"))
    extra = [other] if other else []
    extra += [_clean(cid, str(h.get("text") or ""))[:1500] for h in hits[:2]]
    taught = (cur or {}).get("spoken") or ""
    ctx = (f"Class: {profile.get('grade') or meta.get('grade') or '7'}, {profile.get('board') or 'CBSE'}\nSubject: {meta.get('subject_id')}\n"
           f"Language for the answer: {_language(lang)}\nChapter: {meta['title']}\nCurrent topic: {topic}\n"
           f"Textbook excerpt for the current topic:\n{excerpt[:3000]}\n")
    if extra:
        ctx += "Other excerpts from the chapter:\n" + "\n---\n".join(e for e in extra if e)[:3500] + "\n"
    if taught:
        ctx += f"\nThe teacher explained: {taught}\n"
    if cur and session.get("pending_question_text"):
        ctx += f"Pending question the child must solve alone: {cur['question']} (hidden answer: {cur.get('answer') or 'unknown'})\n"
        sample = worked.example(cur["question"], 0) if cur.get("verified") else None
        if sample:
            ctx += f"If the child asks about the pending question, explain only this safe example: {sample}\n"
    earlier = lesson.outside_answers(session["id"], 2)
    for e in reversed(earlier):
        ctx += f"Earlier the child asked: {e['q']}\nYou answered: {e['a']}\n"
    if history:
        ctx += f"Recent conversation:\n{history}\n"
    out = cloud.ask(cloud.scrub(ctx, name), cloud.scrub(text, name), mixed=_is_mixed(session))
    if not out:
        return None
    spoken = out["answer"]
    if lang == "en" and lesson.false_arithmetic(spoken):
        log.warning("Cloud answer has doubtful arithmetic: %s", lesson.false_arithmetic(spoken))
    if cur and cur.get("verified") and session.get("pending_question_text"):
        val = lesson.number_in(cur["answer"])
        nums = set(re.findall(r"\d+(?:\.\d+)?", cur["question"]))
        if val is not None and nums and nums <= set(re.findall(r"\d+(?:\.\d+)?", f"{text} {spoken}")):
            num = re.escape(lesson.show(val))
            leak = rf"(?:\b[a-z]\s*(?:=|is|equals)\s*{num}(?![\d.]*\d)|\b(?:answer|result|mean|hcf|lcm|product|sum)\s+(?:is|=)\s*{num}(?![\d.]*\d))"
            if re.search(leak, spoken, re.I):
                spoken = f"For your question: {cur['hint']}"
        elif val is not None and len(nums) >= 2 and nums <= set(re.findall(r"\d+(?:\.\d+)?", text)):
            # A different example that ends on the same value gives the answer away.
            num = re.escape(lesson.show(val))
            if re.search(rf"=\s*{num}(?!\.?\d)(?!\s*[-+×÷*/])", spoken):
                spoken = f"For your question: {cur['hint']}"
    retold = out.get("mixed", "") if spoken == out["answer"] else ""
    q = re.sub(r"^I did not understand your answer\. Please explain it again more simply: ", "", text)
    lesson.save(session["id"], "outside", {"q": q[:500], "a": spoken, "m": retold, "lang": lang})
    return _outside_reply(session, spoken, retold)


def _refers_back(text: str) -> bool:
    return bool(re.search(r"\b(this|that|it|these|those|example|again|why|how|mean|meaning|you said|explain)\b", text, re.I)) and len(text.split()) <= 8


def _doubt_reply(session: dict[str, Any], spoken: str) -> dict[str, Any]:
    lang = session.get("language") or "en"
    stack = session.get("doubt_stack") or []
    if session["state"] != "DOUBT" or not stack:
        stack = [{"state": session["state"], "objective_index": session["objective_index"],
                  "pending_question_id": session.get("pending_question_id"),
                  "pending_question_text": session.get("pending_question_text"),
                  "board": session.get("board"), "language": lang}]
    session = _save_session(session, state="DOUBT", doubt_stack=stack[:1], last_sentence=spoken, audio_state="IDLE")
    res = _say(session, "DOUBT", spoken, True, counts_as_attempt=False)
    res["turn"]["doubt"] = True
    return res


def fixture_teacher_turn(
    session: dict[str, Any],
    objective: dict[str, Any],
    passages: list[dict[str, Any]],
    intent: str,
) -> dict[str, Any]:
    excerpt = passages[0]["text"] if passages else objective.get("summary") or ""
    keys = _keys_for_chapter(session["chapter_id"])
    key = next((k for k in keys if k.get("objective_id") == objective["id"] or k["question_id"].startswith(objective["id"])), None)
    title = objective["title"]
    language = session.get("language") or "en"
    profile = _profile()
    if intent == "intro_done" or session["state"] == "INTRO":
        spoken = (
            f"Our first idea is {title}. "
            f"{_first_sentences(excerpt, 2)} "
            "Listen for the example, then I will ask you a question."
        )
        board = _board_for_objective(objective, excerpt)
        turn = _public_turn(session, "TEACH", spoken, board, False, objective["id"], [p["id"] for p in passages[:2]])
        _save_session(session, state="TEACH", last_sentence=spoken, board=board, board_reveal=1)
        return turn
    if session["state"] in {"TEACH", "EXAMPLE", "RETEACH"} or intent in {"continue", "resume"}:
        question = (key or {}).get("question") or f"In your own words, what is the main idea of {title}?"
        qid = (key or {}).get("question_id") or f"{objective['id']}-q1"
        spoken = f"Here is a short example from this chapter. {_first_sentences(excerpt, 2)} Your turn. {question}"
        board = _board_for_objective(objective, excerpt)
        turn = _public_turn(session, "ASK", spoken, board, True, objective["id"], [p["id"] for p in passages[:2]], qid, question)
        _save_session(
            session,
            state="WAIT_ANSWER",
            pending_question_id=qid,
            pending_question_text=question,
            last_sentence=spoken,
            board=board,
            checkpoint={"objective": objective["id"], "question": question, "state": "WAIT_ANSWER"},
        )
        return turn
    spoken = f"We are still working on {title}. {session.get('pending_question_text') or ''}"
    return _public_turn(
        session,
        "WAIT_ANSWER",
        spoken,
        session.get("board") or [],
        True,
        objective["id"],
        [],
        session.get("pending_question_id"),
        session.get("pending_question_text"),
    )


def handle_student(session_id: str, text: str, mode: str | None, event_id: str | None = None) -> dict[str, Any]:
    session = _session(session_id)
    if event_id:
        with db.tx() as conn:
            seen = conn.execute("SELECT id FROM events WHERE id = ?", (event_id,)).fetchone()
            if seen:
                return {"duplicate": True, "session": public_session(session)}
            conn.execute(
                "INSERT INTO events(id, session_id, kind, payload, created_at) VALUES (?, ?, ?, ?, ?)",
                (event_id, session_id, "student", json.dumps({"text": text, "mode": mode}), db.utcnow()),
            )
    if TEACHER_MODE == "live":
        return _live_student(session, text, mode)
    classified = classify_intent(text, mode)
    intent = classified["intent"]
    if classified.get("ambiguous"):
        return {
            "session": public_session(session),
            "confirm": True,
            "message": "Did you want to answer, or ask a doubt?",
            "turn": _public_turn(session, "WAIT_ANSWER", "Please choose Answer or Ask a doubt.", session.get("board") or [], True, None),
        }
    if intent in {"stop", "pause", "break"}:
        return pause_session(session_id)
    if intent == "malayalam":
        session["language"] = "ml"
        text = text or "Please explain in Malayalam."
        intent = "doubt"
    if intent == "doubt" or mode == "doubt":
        return handle_doubt(session, text)
    if intent == "hint":
        return give_hint(session)
    if intent == "repeat":
        spoken = session.get("last_sentence") or session.get("pending_question_text") or "Let me say that again."
        return {"session": public_session(session), "turn": _public_turn(session, session["state"], spoken, session.get("board") or [], session["state"] == "WAIT_ANSWER", None)}
    if session["state"] == "INTRO":
        turn = next_teacher_turn(session, intent="intro_done")
        return {"session": public_session(_session(session_id)), "turn": turn}
    if session["state"] == "WAIT_ANSWER" or mode == "answer" or intent == "answer":
        return evaluate_answer(session, text)
    turn = next_teacher_turn(session, intent=intent)
    return {"session": public_session(_session(session_id)), "turn": turn}


def evaluate_answer(session: dict[str, Any], text: str) -> dict[str, Any]:
    qid = session.get("pending_question_id")
    key = _key(session["chapter_id"], qid) if qid else None
    result = evaluate_deterministic(text, key) if key else None
    cur = lesson.current(session) if TEACHER_MODE == "live" else None
    if result is None and cur:
        result = _quick_grade(cur, text)
    used_n8n = False
    if result is None and TEACHER_MODE == "live":
        try:
            result = n8n_client.invoke(
                "evaluate-answer",
                {
                    "sessionId": session["id"],
                    "turnId": str(uuid.uuid4()),
                    "stateVersion": session["state_version"],
                    "questionId": qid,
                    "response": text,
                    "ollamaRequest": _evaluation_request(session, qid, text),
                },
            )
            used_n8n = True
        except Exception as exc:
            log.warning("Live evaluate-answer failed: %s", exc)
            result = None
    if result is None and cur:
        return _say(session, "WAIT_ANSWER", "Sorry, I could not check that just now. Please say your answer again.")
    if result is None:
        result = {
            "verdict": "unclear" if len(text.strip()) < 2 else "incorrect",
            "misconception": None,
            "feedback": "Let us look at that once more with a smaller step.",
            "next_hint": "Try the first step only.",
            "suggested_action": "HINT",
        }
    verdict = result.get("verdict") or "unclear"
    if cur and verdict in {"needs_explanation", "needs_repeat", "has_doubt"} and not intent.may_need_help(text):
        verdict = result["verdict"] = "unclear"
    if cur and verdict in {"needs_explanation", "needs_repeat", "has_doubt"}:
        return _live_student(session, text, "answer", {"needs_explanation": "explain", "needs_repeat": "repeat", "has_doubt": "doubt"}[verdict])
    if verdict in {"needs_explanation", "needs_repeat", "has_doubt"}:
        verdict = "unclear"
    assisted = 1 if session.get("hint_level", 0) else 0
    with db.tx() as conn:
        conn.execute(
            """
            INSERT INTO attempts(id, session_id, chapter_id, objective_id, question_id, response, verdict, assisted, hint_level, misconception, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                str(uuid.uuid4()),
                session["id"],
                session["chapter_id"],
                None,
                qid,
                text,
                verdict,
                assisted,
                session.get("hint_level", 0),
                result.get("misconception"),
                db.utcnow(),
            ),
        )
    if cur:
        level = int(session.get("hint_level") or 0)
        if verdict == "unclear" and level < 1:
            spoken = f"I am not sure I heard that clearly. {cur['question']}"
            return _say(_save_session(session, hint_level=level + 1), "WAIT_ANSWER", spoken, evaluation=_public_eval(result))
        if verdict == "correct":
            _mark_progress(session, independent=not assisted)
            return _move_on(session, result.get("feedback") or "Well done!", evaluation=_public_eval(result), n8n=used_n8n)
        if level >= 1:
            return _move_on(session, f"Good try. The answer is: {_sentence(cur['answer'])} Let us go on to the next idea.",
                            evaluation=_public_eval(result), original_unsolved=True)
        clue = result.get("next_hint") or cur.get("hint") or ""
        spoken = " ".join(x for x in (_sentence(result.get("feedback") or "Not quite."), _sentence(clue), "Try once more.") if x)
        session = _save_session(session, state="WAIT_ANSWER", hint_level=level + 1, last_sentence=spoken)
        return _say(session, "HINT", spoken, evaluation=_public_eval(result), original_unsolved=True)
    if verdict == "unclear":
        spoken = "I am not sure I heard that clearly. Could you say the answer again?"
        turn = _public_turn(session, "WAIT_ANSWER", spoken, session.get("board") or [], True, None, [], qid, session.get("pending_question_text"))
        return {"session": public_session(session), "turn": turn, "evaluation": _public_eval(result), "n8n": used_n8n}
    if verdict == "correct":
        _mark_progress(session, independent=not assisted)
        spoken = result.get("feedback") or "Yes. That reasoning holds."
        session = _advance_objective(session)
        if session["state"] == "COMPLETE":
            turn = finish_sequence(session)
            return {"session": public_session(_session(session["id"])), "turn": turn, "evaluation": _public_eval(result)}
        session = _save_session(session, last_sentence=spoken, state="TEACH")
        prefetch_turn(session)
        turn = _public_turn(session, "TEACH", spoken, session.get("board") or [], False, None)
        return {"session": public_session(session), "turn": turn, "evaluation": _public_eval(result), "ack": spoken}
    # incorrect or partial: do not mark original solved
    hint_level = int(session.get("hint_level") or 0) + 1
    sub = result.get("subquestion") or result.get("next_hint") or "Take one smaller step. What happens first?"
    spoken = f"{result.get('feedback') or 'Not yet.'} {sub}"
    turn = _public_turn(session, "HINT", spoken, session.get("board") or [], True, None, [], qid, sub)
    _save_session(session, state="WAIT_ANSWER", hint_level=hint_level, last_sentence=spoken, pending_question_text=session.get("pending_question_text"))
    return {"session": public_session(_session(session["id"])), "turn": turn, "evaluation": _public_eval(result), "original_unsolved": True}


def handle_doubt(session: dict[str, Any], text: str) -> dict[str, Any]:
    stack = session.get("doubt_stack") or []
    if len(stack) >= 4:
        spoken = "Let us pause the extra questions and return to the saved task."
        return resume_from_doubt(session, spoken)
    checkpoint = {
        "state": session["state"],
        "objective_index": session["objective_index"],
        "board_reveal": session.get("board_reveal"),
        "last_sentence": session.get("last_sentence"),
        "pending_question_id": session.get("pending_question_id"),
        "pending_question_text": session.get("pending_question_text"),
        "board": session.get("board"),
        "language": session.get("language"),
    }
    stack.append(checkpoint)
    evidence = retrieval.fuse_doubt(session["chapter_id"], text)
    language = session.get("language") or "en"
    if not evidence["sufficient"]:
        spoken = "I can’t find that in this chapter. Let’s check the book together."
        if evidence.get("fallback_page"):
            spoken += f" The closest page is {evidence['fallback_page']}."
    else:
        excerpt = evidence["passages"][0].get("text") or ""
        if language == "ml" or "malayalam" in text.lower() or "മലയാളം" in text:
            spoken = _malayalam_doubt(text, excerpt)
            language = "ml"
        else:
            spoken = f"Here is what this chapter says. {_first_sentences(excerpt, 2)} Does that clear the doubt?"
        if TEACHER_MODE == "live":
            try:
                words = set(re.findall(r"\w{4,}", text.lower()))
                ranked = sorted(
                    evidence["passages"],
                    key=lambda p: -len(words & set(re.findall(r"\w{4,}", str(p.get("text") or "").lower()))),
                )
                excerpts, _ = _excerpts(ranked[:3])
                user = (
                    f"Language: {_language(language)}\nExcerpts:\n{excerpts}\n"
                    f"Pending question: {session.get('pending_question_text') or 'none'}\nStudent doubt: {text[:800]}"
                )
                raw = n8n_client.invoke(
                    "tutor-turn",
                    {
                        "sessionId": session["id"],
                        "turnId": str(uuid.uuid4()),
                        "stateVersion": session["state_version"],
                        "intent": "doubt",
                        "doubt": text,
                        "ollamaRequest": ollama_client.build_request(
                            load_prompt("doubt"), user, _schema(spokenText=_TEXT), _token_cap(language, 160)
                        ),
                    },
                )
                spoken = raw.get("spokenText") or spoken
            except Exception as exc:
                log.warning("Live doubt turn failed, using excerpt fallback: %s", exc)
    _save_session(session, state="DOUBT", doubt_stack=stack, last_sentence=spoken, language=language, audio_state="IDLE")
    turn = _public_turn(session, "DOUBT", spoken, session.get("board") or [], True, None)
    turn["doubt"] = True
    return {"session": public_session(_session(session["id"])), "turn": turn, "counts_as_attempt": False}


def resume_from_doubt(session: dict[str, Any], ack: str | None = None) -> dict[str, Any]:
    if TEACHER_MODE == "live":
        session = _leave_doubt(session)
        q = session.get("pending_question_text")
        if not q:
            turn = next_teacher_turn(session, intent="continue")
            return {"session": public_session(_session(session["id"])), "turn": turn}
        spoken = f"Let us go back to the question. {q}"
        return _say(_save_session(session, last_sentence=spoken), "WAIT_ANSWER", spoken, resumed_question=True)
    stack = session.get("doubt_stack") or []
    checkpoint = stack.pop() if stack else session.get("checkpoint") or {}
    question = checkpoint.get("pending_question_text") or session.get("pending_question_text")
    spoken = (ack + " " if ack else "") + (f"Shall we return? {question}" if question else "Shall we continue?")
    _save_session(
        session,
        state=checkpoint.get("state") or "WAIT_ANSWER",
        doubt_stack=stack,
        objective_index=checkpoint.get("objective_index", session["objective_index"]),
        pending_question_id=checkpoint.get("pending_question_id", session.get("pending_question_id")),
        pending_question_text=question,
        last_sentence=spoken,
        board=checkpoint.get("board") or session.get("board"),
        language=checkpoint.get("language") or session.get("language"),
    )
    turn = _public_turn(
        _session(session["id"]),
        "WAIT_ANSWER",
        spoken,
        checkpoint.get("board") or [],
        True,
        None,
        [],
        checkpoint.get("pending_question_id"),
        question,
    )
    return {"session": public_session(_session(session["id"])), "turn": turn, "resumed_question": True}


def give_hint(session: dict[str, Any]) -> dict[str, Any]:
    key = _key(session["chapter_id"], session.get("pending_question_id"))
    hints = []
    if key:
        hints = json.loads(key["hints"]) if isinstance(key["hints"], str) else key.get("hints") or []
    level = min(int(session.get("hint_level") or 0), max(0, len(hints) - 1))
    hint = hints[level] if hints else "Look at the first step only."
    spoken = f"Here is a small hint. {hint}"
    _save_session(session, state="WAIT_ANSWER", hint_level=level + 1, last_sentence=spoken)
    return {"session": public_session(_session(session["id"])), "turn": _public_turn(session, "HINT", spoken, session.get("board") or [], True, None, [], session.get("pending_question_id"), session.get("pending_question_text"))}


def pause_session(session_id: str) -> dict[str, Any]:
    session = _session(session_id)
    prev = session["state"] if session["state"] != "PAUSED" else (session.get("checkpoint") or {}).get("state", "WAIT_ANSWER")
    checkpoint = session.get("checkpoint") or {}
    checkpoint["state"] = prev
    _save_session(session, state="PAUSED", checkpoint=checkpoint, audio_state="IDLE")
    return {"session": public_session(_session(session_id)), "paused": True}


def interrupt(session_id: str) -> dict[str, Any]:
    session = _session(session_id)
    checkpoint = {
        "state": session["state"],
        "objective_index": session["objective_index"],
        "board_reveal": session.get("board_reveal"),
        "last_sentence": session.get("last_sentence"),
        "pending_question_id": session.get("pending_question_id"),
        "pending_question_text": session.get("pending_question_text"),
        "board": session.get("board"),
    }
    _save_session(session, checkpoint=checkpoint, audio_state="IDLE")
    return {"session": public_session(_session(session_id)), "interrupted": True}


def finish_sequence(session: dict[str, Any]) -> dict[str, Any]:
    spoken = "We have presented every required idea in this chapter for now. Next we can recap, try a mixed quiz, and note what still needs revision."
    _save_session(session, state="REVIEW", last_sentence=spoken, pending_question_id=None)
    report = build_report(session["chapter_id"], session["id"])
    return _public_turn(session, "REVIEW", spoken, [{"op": "show_text", "text": "Chapter recap"}], True, None) | {"report": report}


def build_report(chapter_id: str, session_id: str | None = None) -> dict[str, Any]:
    with db.tx() as conn:
        progress = db.rows(conn.execute("SELECT * FROM progress WHERE chapter_id = ?", (chapter_id,)))
        attempts = db.rows(conn.execute("SELECT * FROM attempts WHERE chapter_id = ? ORDER BY created_at", (chapter_id,)))
        chapter = db.row_to_dict(conn.execute("SELECT * FROM chapters WHERE id = ?", (chapter_id,)).fetchone())
    completed = [p for p in progress if p["coverage"] == "taught" and p["mastery"] == "mastered"]
    revision = [p for p in progress if p["needs_revision"]]
    skipped = [p for p in progress if p["skipped"]]
    taught = [p for p in progress if p["coverage"] == "taught"]
    report = {
        "chapter": chapter,
        "coverage_taught": len(taught),
        "coverage_total": len(progress),
        "mastered": len(completed),
        "needs_revision": revision,
        "skipped": skipped,
        "completed": completed,
        "attempts": len(attempts),
        "review_date_hint": "Review weak ideas in two days.",
        "homework": [
            {"prompt": "Retry one independent question from a weak objective.", "answer_hidden": True}
        ],
    }
    rid = str(uuid.uuid4())
    with db.tx() as conn:
        conn.execute(
            "INSERT INTO reports(id, chapter_id, session_id, report_json, created_at) VALUES (?, ?, ?, ?, ?)",
            (rid, chapter_id, session_id, json.dumps(report, default=str), db.utcnow()),
        )
    # The close-session workflow's recap was never used and only delayed the report.
    return report


def public_session(session: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": session["id"],
        "chapter_id": session["chapter_id"],
        "state": session["state"],
        "audio_state": session.get("audio_state"),
        "state_version": session["state_version"],
        "objective_index": session["objective_index"],
        "language": session.get("language"),
        "pending_question_text": _shown_question(session, session.get("pending_question_text")),
        "board": session.get("board"),
        "board_reveal": session.get("board_reveal"),
        "mode": session.get("mode"),
        "bookPage": _book_page(session) if TEACHER_MODE == "live" else None,
    }


def tutor_context(session_id: str) -> dict[str, Any]:
    session = _session(session_id)
    plan = latest_plan(session["chapter_id"])
    objectives = (plan or {}).get("plan", {}).get("objectives") or []
    objective = objectives[session["objective_index"]] if session["objective_index"] < len(objectives) else None
    passages = retrieval.assigned_passages(session["chapter_id"], (objective or {}).get("evidenceIds") or [])
    return {
        "session": public_session(session),
        "objective": objective,
        "passages": [{"id": p["id"], "text": p["text"], "page": p.get("page_start"), "heading": p.get("heading")} for p in passages],
        "prompt": load_prompt("tutor"),
        "profile": _profile(),
    }


def private_rubric(session_id: str, question_id: str | None) -> dict[str, Any]:
    session = _session(session_id)
    key = _key(session["chapter_id"], question_id)
    profile = _profile()
    excerpts: list[str] = []
    plan_row = latest_plan(session["chapter_id"])
    objectives = ((plan_row or {}).get("plan") or {}).get("objectives") or []
    if session["objective_index"] < len(objectives):
        objective = objectives[session["objective_index"]]
        passages = retrieval.assigned_passages(session["chapter_id"], objective.get("evidenceIds") or [])
        excerpts = [str(p.get("text") or "") for p in passages[:2] if p.get("text")]
    return {
        "questionId": question_id,
        "questionText": session.get("pending_question_text"),
        "grade": profile.get("grade") or "7",
        "board": profile.get("board") or "CBSE",
        "language": session.get("language") or "en",
        "lastTeacherSentence": session.get("last_sentence"),
        "rubric": key or {},
        "excerpts": excerpts,
        "instruction": load_prompt("evaluator"),
    }


def validate_public_turn(session: dict[str, Any], raw: dict[str, Any], passages: list[dict[str, Any]]) -> dict[str, Any]:
    allowed_ops = {"show_text", "show_math", "number_line", "highlight", "fraction", "timeline", "label_diagram", "diagram", "clear"}
    board = []
    for op in raw.get("boardOps") or []:
        if isinstance(op, dict) and op.get("op") in allowed_ops:
            board.append(op)
    source_ids = retrieval.validate_source_ids(session["chapter_id"], raw.get("sourceIds") or [])
    spoken = str(raw.get("spokenText") or raw.get("caption") or "").strip()
    if not spoken:
        raise ValueError("Empty tutor turn")
    if raw.get("stateVersion") and int(raw["stateVersion"]) < int(session["state_version"]):
        raise ValueError("Stale tutor result")
    return _public_turn(
        session,
        raw.get("action") or "TEACH",
        spoken,
        board,
        bool(raw.get("waitForStudent")),
        raw.get("objectiveId"),
        source_ids,
        raw.get("questionId"),
        raw.get("questionText"),
        raw.get("turnId"),
    )


def _public_turn(
    session: dict[str, Any],
    action: str,
    spoken: str,
    board: list[dict[str, Any]],
    wait: bool,
    objective_id: str | None,
    source_ids: list[str] | None = None,
    question_id: str | None = None,
    question_text: str | None = None,
    turn_id: str | None = None,
) -> dict[str, Any]:
    chips = []
    if source_ids:
        with db.tx() as conn:
            for sid in source_ids:
                row = conn.execute(
                    """
                    SELECT c.page_start, c.heading, ch.title AS chapter_title, b.title AS book_title
                    FROM chunks c JOIN chapters ch ON ch.id = c.chapter_id JOIN books b ON b.id = ch.book_id
                    WHERE c.id = ?
                    """,
                    (sid,),
                ).fetchone()
                if row:
                    chips.append(
                        {
                            "book": row["book_title"],
                            "chapter": row["chapter_title"],
                            "page": row["page_start"],
                            "heading": row["heading"],
                        }
                    )
    voice = _speakable(spoken) if TEACHER_MODE == "live" else spoken
    if _is_mixed(session):
        cur = lesson.current(session) if session.get("id") else None
        known = [cur["spoken"], cur.get("question") or "", *lesson.reteachings(session["id"])] if cur else []
        if question_text:
            known.append(question_text)
        spoken = voice = _retell(session, spoken, known)
        if not mixed.has_malayalam(spoken):
            voice = _speakable(spoken)
        question_text = _shown_question(session, question_text)
    return {
        "language": session.get("language") or "en",
        "turnId": turn_id or str(uuid.uuid4()),
        "objectiveId": objective_id,
        "action": action,
        "spokenText": voice,
        "caption": spoken,
        "boardOps": board,
        "questionId": question_id,
        "questionText": question_text,
        "waitForStudent": wait,
        "sourceIds": source_ids or [],
        "sourceChips": chips,
        "bookPage": _book_page(session) if TEACHER_MODE == "live" and action not in {"ASK", "REVIEW"} else None,
        "progress": {"objectiveIndex": session.get("objective_index", 0)},
    }


def _book_page(session: dict[str, Any], cur: dict[str, Any] | None = None) -> dict[str, Any] | None:
    try:
        return _find_book_page(session, cur)
    except Exception as exc:  # The lesson matters more than the page button.
        log.warning("Could not find the book page: %s", exc)
        return None


def _find_book_page(session: dict[str, Any], cur: dict[str, Any] | None = None) -> dict[str, Any] | None:
    cid = session.get("chapter_id")
    if not cid or not bookpages.page_list(cid):
        return None
    cur = cur or lesson.current(session)
    ids = (cur or {}).get("sourceIds") or []
    objectives = _objectives(cid)
    i = (cur or {}).get("index", session.get("objective_index") or 0)
    whole = (objectives[i].get("evidenceIds") or []) if i < len(objectives) else []
    if not ids or set(ids) <= set(whole):
        ids = whole or ids  # Search every page of this lesson step.
    rows = retrieval.lesson_passages(cid, ids)
    start = rows[0].get("page_start") if rows else None
    end = rows[-1].get("page_end") if rows else None
    words = lesson.content_words(cur["spoken"]) if cur else set()
    return bookpages.info(cid, start, end, words)


def _public_eval(result: dict[str, Any]) -> dict[str, Any]:
    return {
        "verdict": result.get("verdict"),
        "feedback": result.get("feedback"),
        "misconception": result.get("misconception"),
    }


def _keys_for_chapter(chapter_id: str) -> list[dict[str, Any]]:
    with db.tx() as conn:
        rows = db.rows(conn.execute("SELECT * FROM teacher_keys WHERE chapter_id = ?", (chapter_id,)))
    out = []
    for row in rows:
        rubric = json.loads(row["rubric"])
        rubric["question_id"] = row["question_id"]
        rubric["answer"] = row["answer"]
        rubric["hints"] = json.loads(row["hints"])
        out.append(rubric)
    return out


def _key(chapter_id: str, question_id: str | None) -> dict[str, Any] | None:
    if not question_id:
        return None
    with db.tx() as conn:
        row = conn.execute(
            "SELECT * FROM teacher_keys WHERE chapter_id = ? AND question_id = ?",
            (chapter_id, question_id),
        ).fetchone()
    if not row:
        return None
    rubric = json.loads(row["rubric"])
    rubric["answer"] = row["answer"]
    rubric["hints"] = json.loads(row["hints"])
    rubric["misconceptions"] = json.loads(row["misconceptions"] or "[]")
    rubric["question_id"] = row["question_id"]
    return rubric


def _mark_progress(session: dict[str, Any], independent: bool) -> None:
    plan = latest_plan(session["chapter_id"])
    objectives = (plan or {}).get("plan", {}).get("objectives") or []
    if session["objective_index"] >= len(objectives):
        return
    obj_id = objectives[session["objective_index"]]["id"]
    needed = int(_profile().get("mastery_needed") or 2)
    with db.tx() as conn:
        row = conn.execute(
            "SELECT * FROM progress WHERE chapter_id = ? AND objective_id = ?",
            (session["chapter_id"], obj_id),
        ).fetchone()
        independent_correct = int(row["independent_correct"] if row else 0) + (1 if independent else 0)
        mastery = "mastered" if independent_correct >= needed else "practising"
        conn.execute(
            """
            INSERT INTO progress(chapter_id, objective_id, coverage, mastery, independent_correct, skipped, needs_revision, last_session_id, updated_at)
            VALUES (?, ?, 'taught', ?, ?, 0, ?, ?, ?)
            ON CONFLICT(chapter_id, objective_id) DO UPDATE SET
              coverage='taught', mastery=excluded.mastery, independent_correct=excluded.independent_correct,
              needs_revision=excluded.needs_revision, last_session_id=excluded.last_session_id, updated_at=excluded.updated_at
            """,
            (
                session["chapter_id"],
                obj_id,
                mastery,
                independent_correct,
                0 if mastery == "mastered" else 1,
                session["id"],
                db.utcnow(),
            ),
        )


def _advance_objective(session: dict[str, Any]) -> dict[str, Any]:
    plan = latest_plan(session["chapter_id"])
    objectives = (plan or {}).get("plan", {}).get("objectives") or []
    nxt = session["objective_index"] + 1
    state = "COMPLETE" if nxt >= len(objectives) else "TEACH"
    return _save_session(
        session,
        objective_index=nxt,
        state=state,
        hint_level=0,
        pending_question_id=None,
        pending_question_text=None,
    )


def _first_sentences(text: str, n: int) -> str:
    parts = re.split(r"(?<=[.!?।])\s+", text.strip())
    return " ".join(parts[:n])[:320]


def _board_for_objective(objective: dict[str, Any], excerpt: str) -> list[dict[str, Any]]:
    title = objective.get("title") or ""
    if re.search(r"number line|integers?", title + " " + excerpt, re.I):
        return [
            {"op": "number_line", "min": -10, "max": 10, "highlight": -2},
            {"op": "show_text", "text": title},
        ]
    if re.search(r"fraction", title + excerpt, re.I):
        return [{"op": "fraction", "num": 1, "den": 2}, {"op": "show_text", "text": title}]
    return [{"op": "show_text", "text": title}, {"op": "show_text", "text": _first_sentences(excerpt, 1)}]


def _malayalam_doubt(text: str, excerpt: str) -> str:
    if re.search(r"right|വലത്|positive|add", text + excerpt, re.I):
        return (
            "സംഖ്യാരേഖയിൽ വലത്തോട്ട് പോകുമ്പോൾ സംഖ്യയുടെ മൂല്യം കൂടും. "
            "അതുകൊണ്ട് ഒരു ധനസംഖ്യ കൂട്ടുമ്പോൾ നമ്മൾ വലത്തോട്ട് നീങ്ങുന്നു. "
            "ഇപ്പോൾ സംശയം മാറിയോ?"
        )
    return "ഈ അധ്യായത്തിലെ ഭാഗം നോക്കാം. ആശയം വ്യക്തമായോ?"
