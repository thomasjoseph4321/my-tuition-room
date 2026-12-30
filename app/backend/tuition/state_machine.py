from __future__ import annotations

LESSON_STATES = {
    "READY",
    "INTRO",
    "TEACH",
    "EXAMPLE",
    "ASK",
    "WAIT_ANSWER",
    "EVALUATE",
    "HINT",
    "RETEACH",
    "DOUBT",
    "PRACTICE",
    "REVIEW",
    "QUIZ",
    "COMPLETE",
    "PAUSED",
    "ERROR",
}

AUDIO_STATES = {"IDLE", "LISTENING", "TRANSCRIBING", "THINKING", "SPEAKING"}

ALLOWED: dict[str, set[str]] = {
    "READY": {"INTRO", "PAUSED", "ERROR"},
    "INTRO": {"TEACH", "DOUBT", "PAUSED", "ERROR"},
    "TEACH": {"EXAMPLE", "ASK", "DOUBT", "PAUSED", "REVIEW", "ERROR"},
    "EXAMPLE": {"ASK", "TEACH", "DOUBT", "PAUSED", "ERROR"},
    "ASK": {"WAIT_ANSWER", "DOUBT", "PAUSED", "ERROR"},
    "WAIT_ANSWER": {"EVALUATE", "DOUBT", "HINT", "PAUSED", "WAIT_ANSWER", "ERROR"},
    "EVALUATE": {"TEACH", "HINT", "RETEACH", "PRACTICE", "ASK", "REVIEW", "QUIZ", "COMPLETE", "DOUBT", "ERROR"},
    "HINT": {"WAIT_ANSWER", "RETEACH", "DOUBT", "PAUSED", "ERROR"},
    "RETEACH": {"ASK", "EXAMPLE", "WAIT_ANSWER", "DOUBT", "PAUSED", "ERROR"},
    "DOUBT": {"DOUBT", "WAIT_ANSWER", "TEACH", "ASK", "PAUSED", "ERROR"},
    "PRACTICE": {"ASK", "WAIT_ANSWER", "REVIEW", "QUIZ", "DOUBT", "PAUSED", "ERROR"},
    "REVIEW": {"QUIZ", "TEACH", "COMPLETE", "DOUBT", "PAUSED", "ERROR"},
    "QUIZ": {"WAIT_ANSWER", "EVALUATE", "COMPLETE", "DOUBT", "PAUSED", "ERROR"},
    "COMPLETE": {"READY", "REVIEW"},
    "PAUSED": {"INTRO", "TEACH", "EXAMPLE", "ASK", "WAIT_ANSWER", "HINT", "RETEACH", "DOUBT", "PRACTICE", "REVIEW", "QUIZ", "READY"},
    "ERROR": {"READY", "PAUSED", "WAIT_ANSWER", "TEACH"},
}


def can_transition(current: str, nxt: str) -> bool:
    if current not in LESSON_STATES or nxt not in LESSON_STATES:
        return False
    if current == nxt:
        return True
    return nxt in ALLOWED.get(current, set())


def require_transition(current: str, nxt: str) -> None:
    if not can_transition(current, nxt):
        raise ValueError(f"Illegal lesson transition {current} -> {nxt}")
