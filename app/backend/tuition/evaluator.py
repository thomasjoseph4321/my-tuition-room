from __future__ import annotations

import re
from fractions import Fraction
from typing import Any

SAFE_EXPR = re.compile(r"^[\d\s\.\+\-\*/\(\)]+$")
TOKEN_RE = re.compile(r"\d+(?:\.\d+)?|[+\-*/()]")


def normalize_answer(text: str) -> str:
    value = text.strip().lower()
    value = value.replace("−", "-").replace("–", "-")
    value = value.strip(" .,!?;:\"'")
    replacements = {
        "minus ": "-",
        "negative ": "-",
        "plus ": "",
        "positive ": "",
        "the answer is ": "",
        "it's ": "",
        "it is ": "",
    }
    for src, dst in replacements.items():
        value = value.replace(src, dst)
    value = re.sub(r"[^a-z0-9\-\./\s]", "", value)
    return re.sub(r"\s+", " ", value).strip()


def parse_number(text: str) -> Fraction | None:
    raw = normalize_answer(text).replace(" ", "")
    if not raw:
        return None
    if re.fullmatch(r"-?\d+/\-?\d+", raw):
        try:
            return Fraction(raw)
        except ZeroDivisionError:
            return None
    if re.fullmatch(r"-?\d+(\.\d+)?", raw):
        return Fraction(raw)
    words = {
        "zero": 0,
        "one": 1,
        "two": 2,
        "three": 3,
        "four": 4,
        "five": 5,
        "six": 6,
        "seven": 7,
        "eight": 8,
        "nine": 9,
        "ten": 10,
    }
    n = normalize_answer(text)
    sign = -1 if n.startswith("-") or n.startswith("minus") else 1
    token = n.lstrip("-").strip()
    if token in words:
        return Fraction(sign * words[token])
    return None


def safe_eval_arithmetic(expr: str) -> Fraction | None:
    compact = expr.replace(" ", "")
    if not compact or not SAFE_EXPR.match(expr) or any(tok in expr for tok in ("**", "//", "%")):
        return None
    tokens = TOKEN_RE.findall(compact)
    if "".join(tokens) != compact:
        return None
    pos = 0

    def peek() -> str | None:
        return tokens[pos] if pos < len(tokens) else None

    def take() -> str:
        nonlocal pos
        tok = tokens[pos]
        pos += 1
        return tok

    def parse_factor() -> Fraction:
        tok = peek()
        if tok == "+":
            take()
            return parse_factor()
        if tok == "-":
            take()
            return -parse_factor()
        if tok == "(":
            take()
            value = parse_expr()
            if peek() != ")":
                raise ValueError("unbalanced")
            take()
            return value
        if tok is None or tok in "+-*/)":
            raise ValueError("expected number")
        take()
        return Fraction(tok)

    def parse_term() -> Fraction:
        value = parse_factor()
        while peek() in {"*", "/"}:
            op = take()
            rhs = parse_factor()
            if op == "*":
                value *= rhs
            else:
                if rhs == 0:
                    raise ValueError("division by zero")
                value /= rhs
        return value

    def parse_expr() -> Fraction:
        value = parse_term()
        while peek() in {"+", "-"}:
            op = take()
            rhs = parse_term()
            value = value + rhs if op == "+" else value - rhs
        return value

    try:
        result = parse_expr()
        if pos != len(tokens):
            return None
        return result.limit_denominator(1000)
    except Exception:
        return None


def equivalent(student: str, expected: str) -> bool:
    a = parse_number(student)
    b = parse_number(expected)
    if a is not None and b is not None:
        return a == b
    return normalize_answer(student) == normalize_answer(expected)


def evaluate_deterministic(student: str, key: dict[str, Any]) -> dict[str, Any] | None:
    expected = str(key.get("answer", "")).strip()
    if not expected:
        return None
    text = student.strip()
    if not text:
        return {
            "verdict": "unanswered",
            "misconception": None,
            "feedback": "I did not catch an answer. Please try once more.",
            "next_hint": None,
            "suggested_action": "WAIT_ANSWER",
        }
    if equivalent(text, expected):
        return {
            "verdict": "correct",
            "misconception": None,
            "feedback": "That matches the value we were looking for.",
            "next_hint": None,
            "suggested_action": "CONTINUE",
        }
    accepted = key.get("accepted") or []
    if any(equivalent(text, str(item)) for item in accepted):
        return {
            "verdict": "correct",
            "misconception": None,
            "feedback": "Yes, that is an equivalent correct answer.",
            "next_hint": None,
            "suggested_action": "CONTINUE",
        }
    partials = key.get("partial") or []
    for item in partials:
        if equivalent(text, str(item.get("answer", ""))):
            return {
                "verdict": "partially_correct",
                "misconception": item.get("misconception"),
                "feedback": item.get("feedback") or "That is part of the way. Continue from here.",
                "next_hint": item.get("next_hint"),
                "suggested_action": "HINT",
                "subquestion": item.get("subquestion"),
            }
    misconceptions = key.get("misconceptions") or []
    for item in misconceptions:
        if equivalent(text, str(item.get("answer", ""))):
            return {
                "verdict": "incorrect",
                "misconception": item.get("name"),
                "feedback": item.get("feedback") or "That is not the landing point yet.",
                "next_hint": item.get("hint"),
                "suggested_action": "HINT",
                "subquestion": item.get("subquestion"),
            }
    # Numeric near-miss still incorrect, but deterministic
    if parse_number(text) is not None and parse_number(expected) is not None:
        return {
            "verdict": "incorrect",
            "misconception": "numeric_mismatch",
            "feedback": "That number is not the landing point. Let us take one small step.",
            "next_hint": (key.get("hints") or [None])[0],
            "suggested_action": "HINT",
        }
    return None
