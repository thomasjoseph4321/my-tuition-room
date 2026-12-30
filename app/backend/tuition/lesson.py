"""Prepare textbook text for teaching and check generated questions and answers."""
from __future__ import annotations

import hashlib
import uuid
import json
import math
import random
import re
from fractions import Fraction
from typing import Any

from . import db, intent
from .config import LLM_MODEL
import ast
import operator

from .evaluator import parse_number, safe_eval_arithmetic as _approx_eval

VERSION = "9"

_OPS = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv}


def _exact(node: ast.AST, src: str) -> Fraction:
    if isinstance(node, ast.Expression):
        return _exact(node.body, src)
    if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
        return Fraction(ast.get_source_segment(src, node))
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.USub, ast.UAdd)):
        v = _exact(node.operand, src)
        return -v if isinstance(node.op, ast.USub) else v
    if isinstance(node, ast.BinOp) and type(node.op) in _OPS:
        return _OPS[type(node.op)](_exact(node.left, src), _exact(node.right, src))
    raise ValueError("unsupported")


def safe_eval_arithmetic(expr: str) -> Fraction | None:
    """Exact value of a plain arithmetic expression, keeping long decimals intact."""
    src = expr.strip()
    if not src or len(src) > 120 or not re.fullmatch(r"[\d\s.+\-*/()]+", src) or "**" in src or "//" in src:
        return None
    src = re.sub(r"(?<![\d.])0+(?=\d)", "", src)
    try:
        return _exact(ast.parse(src, mode="eval"), src)
    except (ValueError, SyntaxError, ZeroDivisionError, TypeError, RecursionError):
        return _approx_eval(src)

STOP = set("""a an the is are was were be been am do does did of to in on at for and or but if then so it its this that these those
i me my you your we us our he she they them what which who whom whose why how when where can could would should will shall may
please tell explain give gave given say said about with from by as have has had not no yes there here just like one more again
mean means meant know understand doubt question answer teacher sir madam first second scenario example thing get got want need like let going""".split())


def content_words(text: str) -> set[str]:
    out = set()
    for w in re.findall(r"[a-z]{3,}|[\u0900-\u0d7f]{3,}", text.lower()):
        if w in STOP:
            continue
        out.add(re.sub(r"(ies|es|s|ing|ed)$", "", w) if len(w) > 5 else w)
    return out


# ---------- cleaning ----------

_OUTCOME_START = re.compile(r"learning (outcomes|objectives)|(after|by the end of) (completing |studying |reading )?this (chapter|unit|lesson).{0,30}able to|in this (chapter|unit|lesson),? (you|we|students) will", re.I)
_OUTCOME_ITEM = re.compile(
    r"^\W{0,3}(?:\S{1,3}\s+)?(define|identify|apply|solve|compute|construct|divide|multiply|understand|explain|describe|find|calculate|"
    r"recall|recogni[sz]e|differentiate|distinguish|represent|interpret|draw|use|learn|know|state|list|classify|determine|verify|"
    r"prove|tile|read|write|oul|perform|appreciate|analy[sz]e|evaluate|compare|form|express|convert|illustrate|observe|deduce)\b", re.I)
_EXERCISE = re.compile(
    r"think and answer|^\W{0,3}try (this|these)|check your (progress|understanding)|let'?s? (practi[sc]e|check)|figure it out|"
    r"choose the correct|tick the correct|fill in the blanks|answer the following|which (one )?of the following|"
    r"^\W{0,3}(exercises?\s*\d|in-?text questions|let us do|test yourself)", re.I)
_RESUME = re.compile(r"^\W{0,3}(\w{0,3}\s)?(for example|example\s*\d|solution|rule\s*\d|theorem|definition|note\b|remark)", re.I)


def fix_symbols(text: str, congruence: bool) -> str:
    t = text.replace("−", "-")
    # Dashes between operands are minus signs.
    t = re.sub(r"(?<=[\w)}])\s*[—–]-?\s*(?=[\d({]|[a-z]\b)", " - ", t)
    t = re.sub(r"(?<![\w])[—–]\s?(?=\d)", "-", t)
    if congruence:
        t = re.sub(r"\bPOR(S?)\b", r"PQR\1", t)
        if "PQ" in t:
            t = re.sub(r"\bOR\b(?=\s*=)|(?<== )OR\b|(?<=and )OR\b", "QR", t)
        t = re.sub(r"(symbol|sign)\s*[‘'\"“]?\s*[=≡~]\s*[’'\"”]?", r"\1 ≅ (an equals sign with a curved line above it)", t, flags=re.I)
        t = re.sub(r"\bA,\s*=\s*A,+\s*means", "P ≅ Q means", t)
        t = re.sub(r"figures A, and A,+", "figures P and Q", t)
        t = re.sub(r"figure A, is congruent to(\s+)figure A,+", r"figure P is congruent to\1figure Q", t)
        shape = r"((?:triangle|angle|square|rectangle|circle|quadrilateral|segment)\s+[A-Z]{1,4})"
        t = re.sub(shape + r"\s*[=≡~]\s*(?=(?:triangle|angle|square|rectangle|circle|quadrilateral|segment)\s+[A-Z])", r"\1 ≅ ", t)
        t = re.sub(r"(written as|denoted (as|by)|expressed as)\s+([A-Z]{2,4})\s*=\s*([A-Z]{2,4})", r"\1 \3 ≅ \4", t)
        t = re.sub(r"\b([A-Z]{3})\s*=\s*([A-Z]{3})\b", r"\1 ≅ \2", t)
        t = re.sub(r"(?<![\w=])(angle [A-Z]{1,3})\s*=\s*(angle [A-Z]{1,3})(?!\s*=)", r"\1 ≅ \2", t)
    return t


def _repair_division(text: str) -> str:
    """OCR often reads the division sign as +. Fix it only where division alone makes the sum true."""
    def fix(m: re.Match) -> str:
        a, b, c = (Fraction(g.replace(" ", "")) for g in m.group(1, 2, 3))
        if b and a + b != c and a / b == c:
            return m.group(0).replace("+", "÷", 1) if not m.group(0).startswith(("+", "(+")) else re.sub(r"(?<=[\d)])(\s*)\+", r"\1÷", m.group(0), count=1)
        return m.group(0)
    n = r"(-?\s?\d+(?:\.\d+)?)"
    return re.sub(rf"(?<![\w.)+\-*/×x])\(?{n}\)?\s*\+\s*\(?{n}\)?\s*=\s*\(?\+?{n}\)?(?![\d(]|\.\d|\s*[-+*/×x])", fix, text)


def _garbled(line: str) -> bool:
    if re.search(r"[\u0900-\u0d7f]", line):
        return False
    words = re.findall(r"[A-Za-z]{3,}", line)
    if re.search(r"=\s*=|\*\*|=>?\s*=|\b[a-z]{1,2}\s*=\s*\d", line) and len(words) < 8 and not re.search(r"\b(if|let|then|is|hence|thus)\b", line, re.I):
        return True
    if len(words) < 3 and len(line.split()) <= 4 and not re.search(r"\d\s*[-+x×*/=]\s*[\d(a-z]|[a-z]\s*=\s*-?\d", line):
        return not re.match(r"(example|solution|hence|thus)", line, re.I)
    return False


def teaching_text(text: str, congruence: bool = False, scanned: bool = False) -> str:
    """Keep the explanatory part of a passage: no outcome lists or unanswered exercises."""
    text = fix_symbols(text, congruence)
    if scanned:
        text = _repair_division(text)
    lines = [l.strip() for l in text.splitlines() if l.strip()]
    out: list[str] = []
    i = 0
    while i < len(lines):
        line = lines[i]
        if _OUTCOME_START.search(line):
            j, misses = i + 1, 0
            while j < len(lines) and j - i < 25:
                nxt = lines[j]
                if _OUTCOME_START.search(nxt) or _OUTCOME_ITEM.match(nxt):
                    misses = 0
                elif misses < 1 and (nxt[0].islower() or len(nxt.split()) < 6) and not re.search(r"warm up", nxt, re.I):
                    misses += 1
                else:
                    break
                j += 1
            if j < len(lines) and re.search(r"warm up", lines[j], re.I):
                j += 1
                while j < len(lines) and (lines[j].endswith("?") or re.match(r"\d[.,]", lines[j])):
                    j += 1
            i = j
            continue
        if _EXERCISE.search(line):
            j = i + 1
            while j < len(lines) and not _RESUME.match(lines[j]):
                j += 1
            i = j
            continue
        if not (scanned and _garbled(line)):
            out.append(line)
        i += 1
    cleaned = "\n".join(out)
    return cleaned if len(cleaned.split()) >= 25 else text


def _is_heading(line: str) -> bool:
    words = line.split()
    if not 1 <= len(words) <= 12 or not re.fullmatch(r"[A-Z][A-Za-z’' \-()]+", line):
        return False
    big = [w for w in words if len(w) > 3]
    return bool(big) and all(w[0].isupper() or w[0] == "(" for w in big) and not re.match(r"(Solution|Examples?|Find|Solve)\b", line)


def skip_leftover_exercises(text: str) -> str:
    """Later parts of a section often open with the tail of an exercise. Start at the next heading."""
    lines = [l.strip() for l in text.splitlines() if l.strip()]
    for i, line in enumerate(lines):
        if re.search(r"\b(solution|hence|thus|therefore|we have|we get)\b|^\W*examp", line, re.I):
            return text
        if i and _is_heading(line) and i + 1 < len(lines) and len(lines[i + 1].split()) >= 8:
            head = "\n".join(lines[:i])
            asks = len(re.findall(r"\?|\b(find|solve|calculate|prove)\b|^\W{0,3}\d{1,2}[.,]\s|\((?:i|ii|iii|iv|v|a|b|c|d)\)", head, re.I | re.M))
            rest = "\n".join(lines[i:])
            return rest if asks >= 2 and len(rest.split()) >= 60 else text
    return text


def is_congruence(text: str) -> bool:
    return len(re.findall(r"congruen", text, re.I)) >= 5


# ---------- maths checks ----------

def _norm_math(s: str) -> str:
    s = s.replace("−", "-").replace("–", "-").replace("×", "*").replace("÷", "/").replace("·", "*")
    s = re.sub(r"(?<=[\d)])\s*[xX]\s*(?=[\d(])", "*", s)
    return s


def _eval_with(expr: str, var: str, value: Fraction) -> Fraction | None:
    e = _norm_math(expr).replace(" ", "")
    if not e or len(e) > 60:
        return None
    e = re.sub(r"(?<=[\d)])(?=[a-z(])", "*", e)
    e = re.sub(rf"(?<={var})(?=[\d(])", "*", e)
    e = e.replace(var, f"({value.numerator}/{value.denominator})")
    return safe_eval_arithmetic(e)


def solve_linear(equation: str) -> tuple[str, Fraction] | None:
    """Solve a one-variable linear equation such as 3x + 7 = x + 15."""
    eq = _norm_math(equation)
    if eq.count("=") != 1:
        return None
    left, right = eq.split("=")
    left = re.sub(r"(?<=\d)\s*\*\s*", "*", left)
    vars_ = set(re.findall(r"[a-z]", eq))
    if len(vars_) != 1:
        return None
    v = vars_.pop()

    def f(x: int) -> Fraction | None:
        a, b = _eval_with(left, v, Fraction(x)), _eval_with(right, v, Fraction(x))
        return None if a is None or b is None else a - b

    f0, f1, f3 = f(0), f(1), f(3)
    if f0 is None or f1 is None or f3 is None or f1 == f0 or f3 - f0 != 3 * (f1 - f0):
        return None
    return v, -f0 / (f1 - f0)


def fmt(x: Fraction) -> str:
    return str(x.numerator) if x.denominator == 1 else f"{x.numerator}/{x.denominator}"


_NUM = r"-?\d+(?:\.\d+)?"
_KINDS = r"hcf|lcm|mean|average|median|mode|range|highest common factor|lowest common multiple|least common multiple|arithmetic mean"
_LIST = r"\d+(?:\s*,\s*(?:and\s+)?\d+|\s+and\s+\d+)+"


def _kind(word: str) -> str:
    w = word.lower()
    return {"average": "mean", "arithmetic mean": "mean", "highest common factor": "hcf",
            "lowest common multiple": "lcm", "least common multiple": "lcm"}.get(w, w)


def _measure(kind: str, nums: list[int]) -> Fraction | None:
    kind = _kind(kind)
    if len(nums) < 2 or len(nums) > 30:
        return None
    if kind in ("hcf", "lcm"):
        if not all(0 < n < 100000 for n in nums):
            return None
        return Fraction(math.gcd(*nums) if kind == "hcf" else math.lcm(*nums))
    if kind == "mean":
        return Fraction(sum(nums), len(nums))
    if kind == "range":
        return Fraction(max(nums) - min(nums))
    if kind == "mode":
        top = max(nums.count(n) for n in nums)
        modes = {n for n in nums if nums.count(n) == top}
        return Fraction(modes.pop()) if top > 1 and len(modes) == 1 else None
    s, k = sorted(nums), len(nums)
    return Fraction(s[k // 2]) if k % 2 else Fraction(s[k // 2 - 1] + s[k // 2], 2)


def prime_factors(n: int) -> list[int]:
    out, d = [], 2
    while n > 1 and d * d <= n:
        while n % d == 0:
            out.append(d)
            n //= d
        d += 1
    return out + ([n] if n > 1 else [])


def factors_in(text: str) -> list[int] | None:
    """Prime factors written as '2 x 2 x 3' or '2, 2 and 3'."""
    t = text.split("=")[-1].lower().strip()
    t = re.sub(r"\bof \d+", " ", t)
    if re.search(r"\^|[²³]", t):
        return None
    t = re.sub(r"\b(times|into|multiplied by|and|x|by|the|prime|factors?|factorisation|factorization|are|is|it|of)\b", " ", t)
    t = re.sub(r"(?<=\d)\s*x\s*(?=\d)", " ", t)
    t = re.sub(r"[×*,.]", " ", t)
    return sorted(int(n) for n in t.split()) if re.fullmatch(r"\s*\d+(\s+\d+)+\s*", t) else None
_EXPR = rf"\(?{_NUM}\)?(?:\s*[-+*/×÷x]\s*\(?{_NUM}\)?)+"


def false_arithmetic(text: str) -> str | None:
    """Return the first plainly false numeric statement such as 3 + 4 = 8."""
    t = text.replace("−", "-").replace("–", "-")
    for words, op in (("divided by", "÷"), ("multiplied by", "×")):
        t = re.sub(rf"(?<=[\d)])\s+{words}\s+(?=[\d(\-])", f" {op} ", t, flags=re.I)
    t = re.sub(r"(?<=[\d)])\s+(?:equals|is equal to)\s+(?=-?\d)", " = ", t, flags=re.I)
    for m in re.finditer(rf"(?<![\w.)*/+\-×÷])({_EXPR})\s*=\s*({_NUM})(?![\w(]|\.\d|\s*[-+*/×÷x=^])", t):
        before = t[: m.start()].rstrip()
        if before and before[-1] in "+-*/×÷=(":
            continue
        val = safe_eval_arithmetic(_norm_math(m.group(1)))
        if val is None or val == Fraction(m.group(2)):
            continue
        if "." in m.group(2) and "/" in show(val):
            # Allow rounding of a recurring decimal.
            step = Fraction(1, 10 ** len(m.group(2).split(".")[1]))
            if abs(val - Fraction(m.group(2))) <= step:
                continue
        return m.group(0)
    for m in re.finditer(rf"(?<![\w.)*/+\-×÷])({_NUM})\s*=\s*({_EXPR})(?![\w(]|\.\d|\s*[-+*/×÷x=^])", t):
        before = t[: m.start()].rstrip()
        if before and before[-1] in "+-*/×÷=(" or re.search(r"\bx$", before):
            continue
        val = safe_eval_arithmetic(_norm_math(m.group(2)))
        if val is not None and val != Fraction(m.group(1)) and "." not in m.group(1):
            return m.group(0)
    for m in re.finditer(rf"\b({_KINDS})\s+of\s+(?:the\s+)?(?:(?:numbers|marks|data|observations|values|scores|set)\s+)?({_LIST})\s*(?:is|=|equals|will be)\s*({_NUM})(?![\d/]|\.\d|\s*[-+*/×÷])", t, re.I):
        nums = [int(n) for n in re.findall(r"\d+", m.group(2))]
        val = _measure(m.group(1), nums)
        if val is not None and abs(val - Fraction(m.group(3))) > Fraction(1, 10):
            return m.group(0)
    return _false_solution(t)


_EQ = r"(?:[\d.+\-*/×÷() ]|(?<![A-Za-z])[a-z](?![A-Za-z]))+=(?:[\d.+\-*/×÷() ]|(?<![A-Za-z])[a-z](?![A-Za-z]))+"


def _false_solution(t: str) -> str | None:
    """Catch 'solve x + 6 = 13, giving x = 8' and 'x = 4 is the solution of 4x + 6 = 18'."""
    for sentence in re.split(r"(?<=[.!?])\s+", t):
        if re.search(r"\b(not|isn't|whether|check|if)\b", sentence, re.I) and not re.search(r"giving|gives|we get", sentence, re.I):
            continue
        solved = []
        for m in re.finditer(rf"(?<![A-Za-z])({_EQ})", sentence):
            eq = m.group(1).strip().rstrip(".").strip()
            if re.fullmatch(r"[a-z]\s*=\s*-?[\d.]+", eq):
                continue
            sol = solve_linear(eq)
            if sol:
                solved.append((m.start(), eq, *sol))
        if not solved:
            continue
        pos, eq, v, val = solved[0]
        for m in re.finditer(rf"(?<![A-Za-z\d+\-*/]){v}\s*=\s*(-?\d+(?:\.\d+)?)(?![\d/a-z(]|\.\d|\s*[-+*/×÷])", sentence):
            before = sentence[: m.start()].rstrip()
            if before and before[-1] in "+-*/×÷":
                continue
            ok_context = (m.start() > pos and re.search(r"(giving|gives|get|getting|obtain|so|thus|hence|find that|solution is|result is)\s*(?:that\s*)?$", before, re.I)) or \
                (m.start() < pos and re.match(r"\s*is the (solution|root)", sentence[m.end():], re.I))
            if ok_context and Fraction(m.group(1)) != val:
                return f"{eq} gives {v} = {m.group(1)}"
    return None


def equation_in(question: str) -> tuple[str, str, Fraction] | None:
    if not re.search(r"solve|value of|value does|find|what is|solution|root|what value", question, re.I) or re.search(r"sign|left|right|side|coefficient|constant|type|kind|how many|first step|next step|what happens|what do you get|which", question, re.I):
        return None
    if re.search(r"transpos", question, re.I) and not re.search(r"\b(solve|value of|solution)\b", question, re.I):
        return None
    q = question.replace("−", "-").replace("–", "-")
    found = []
    for m in re.finditer(r"(?<![A-Za-z])((?:[\d.+\-*/×÷() ]|(?<![A-Za-z])[a-z](?![A-Za-z]))+=(?:[\d.+\-*/×÷() ]|(?<![A-Za-z])[a-z](?![A-Za-z]))+)", q):
        eq = m.group(1).strip().rstrip(".").strip()
        if eq.endswith(")") and eq.count(")") > eq.count("("):
            eq = eq[:-1]
        if eq.startswith("(") and eq.count("(") > eq.count(")"):
            eq = eq[1:]
        if re.fullmatch(r"[a-z]\s*=\s*-?[\d.]+", eq):
            continue
        sol = solve_linear(eq)
        if sol:
            found.append((eq, *sol))
    return found[0] if len(found) == 1 else None


def number_in(answer: str) -> Fraction | None:
    a = answer.replace("−", "-").strip()
    a = re.sub(r"^(?:so|the answer is|answer is|it is|it's|its|i think|maybe|is it)\s+", "", a, flags=re.I)
    a = re.sub(r"^[a-z]\s*(=|is|equals|is equal to)\s*", "", a, flags=re.I).strip(" .?!")
    n = parse_number(a)
    if n is not None:
        return n
    m = re.fullmatch(r"(-?\d+(?:\.\d+)?(?:/\d+)?)\s*(?:cm|m|km|kg|g|degrees?|°|units?|rupees|years)?", a, re.I)
    return parse_number(m.group(1)) if m else None


def canonical(question: str) -> str:
    q = question.strip().replace("−", "-").replace("–", "-")
    q = re.sub(r"\s+(equal to|equals?)\s*\?$", "?", q, flags=re.I)
    for words, op in (("divided by", "÷"), ("multiplied by", "×"), ("times", "×"), ("plus", "+"), ("minus", "-")):
        q = re.sub(rf"(?<=[\d)])\s+{words}\s+(?=[\d(\-])", f" {op} ", q, flags=re.I)
    m = re.fullmatch(rf"(?:what is|find|calculate)\s+the\s+(sum|product|difference|quotient)\s+of\s+\(?({_NUM})\)?\s+and\s+\(?({_NUM})\)?\s*[?.]?", q, re.I)
    if m:
        op = {"sum": "+", "product": "×", "difference": "-", "quotient": "÷"}[m.group(1).lower()]
        b = f"({m.group(3)})" if m.group(3).startswith("-") else m.group(3)
        return f"What is {m.group(2)} {op} {b}?"
    m = re.fullmatch(r"(?:what is|find|calculate)\s+the\s+difference\s+between\s+(\d+(?:\.\d+)?)(?:\s+[a-z]+)?\s+and\s+(\d+(?:\.\d+)?)(?:\s+[a-z]+)?\s*[?.]?", q, re.I)
    if m:
        hi, lo = sorted((m.group(1), m.group(2)), key=Fraction, reverse=True)
        return f"What is {hi} - {lo}?"
    m = re.fullmatch(rf"(?:what is|find|calculate|what do you get when you)\s+(multiply|divide|add|subtract)\s+\(?({_NUM})\)?\s+(by|to|from)\s+\(?({_NUM})\)?\s*[?.]?", q, re.I)
    if m:
        verb, a, b = m.group(1).lower(), m.group(2), m.group(4)
        if verb in ("add", "subtract"):
            a, b = b, a
        op = {"multiply": "×", "divide": "÷", "add": "+", "subtract": "-"}[verb]
        return f"What is {a} {op} {f'({b})' if b.startswith('-') else b}?"
    return q


def check_maths(question: str, answer: str) -> tuple[str, bool] | None:
    """Return (verified answer, whether the given answer was right) when it can be computed."""
    question = canonical(question)
    eq = equation_in(question)
    if eq:
        _, v, val = eq
        nums = [Fraction(n) for n in re.findall(r"-?\d+(?:\.\d+)?(?:/\d+)?", answer.replace("−", "-")) if not n.endswith("/0")]
        return f"{v} = {fmt(val)}", val in nums
    q = question.strip().replace("−", "-").replace("–", "-")
    m = re.fullmatch(rf"(?:what is|find|calculate|evaluate|compute|simplify):?\s*(?:the (?:value|product|sum|result|quotient|difference) of\s*)?({_EXPR})\s*[?.]?", q, re.I)
    if m:
        val = safe_eval_arithmetic(_norm_math(m.group(1)))
        if val is not None:
            return show(val), number_in(answer) == val
    m = re.fullmatch(rf"(?:what is|find|calculate|determine|compute):?\s+(?:the\s+)?({_KINDS})\s+of\s+(?:the\s+)?(?:(?:numbers|data|marks|observations|values|scores|following numbers|following data|data set|set of numbers|following)\s*:?\s*)?({_LIST})(?:\s*,?\s*(?:using|by|with|through|after|when|in)\b[^\d]*)?\s*[?.]?", q, re.I)
    if m:
        val = _measure(m.group(1), [int(n) for n in re.findall(r"\d+", m.group(2))])
        if val is not None:
            return show(val), number_in(answer) == val
    m = re.fullmatch(r"(?:what (?:is|are)|find|write|give)(?: the)? prime factor(?:s|i[sz]ation) of (\d{1,4})\s*[?.]?", q, re.I)
    if m and len(prime_factors(int(m.group(1)))) >= 2:
        f = prime_factors(int(m.group(1)))
        return " × ".join(map(str, f)), factors_in(answer) == f
    m = re.fullmatch(r"The HCF of two numbers is (\d+) and their LCM is (\d+)\. If one number is (\d+), what is the other number\?", q)
    if m and int(m.group(3)):
        val = Fraction(int(m.group(1)) * int(m.group(2)), int(m.group(3)))
        return show(val), number_in(answer) == val
    m = re.fullmatch(r"I think of a number\. When I multiply it by (\d+) and (add|subtract) (\d+), I get (\d+)\. What is the number\?", q)
    if m:
        a, b, c = int(m.group(1)), int(m.group(3)), int(m.group(4))
        val = Fraction(c - b if m.group(2) == "add" else c + b, a)
        return show(val), number_in(answer) == val
    return None


def show(x: Fraction) -> str:
    if x.denominator == 1:
        return str(x.numerator)
    d = x.denominator
    for p in (2, 5):
        while d % p == 0:
            d //= p
    if d != 1:
        return fmt(x)
    from decimal import Decimal, localcontext
    with localcontext() as ctx:
        ctx.prec = 40
        return format(Decimal(x.numerator) / Decimal(x.denominator), "f")


_DATA = {"mean": [[3, 5, 7, 9, 11], [4, 8, 6, 10], [12, 9, 15, 8], [6, 2, 7, 5, 10]],
         "median": [[9, 3, 7, 12, 5], [14, 8, 20, 11, 6], [4, 15, 10, 2, 8, 13, 7]],
         "range": [[14, 6, 20, 9, 11], [25, 18, 31, 22], [7, 19, 12, 4, 15]],
         "mode": [[4, 7, 7, 9, 3, 7], [5, 8, 5, 2, 6], [12, 9, 12, 15, 12, 10]]}


def _listing(nums: list[int]) -> str:
    return ", ".join(map(str, nums[:-1])) + f" and {nums[-1]}"


def stats_question(spoken: str) -> str | None:
    m = re.search(r"\b(mean|average|median|range|mode)\b", spoken, re.I)
    if not m:
        return None
    kind = _kind(m.group(1))
    return f"Find the {kind} of {_listing(random.Random(spoken).choice(_DATA[kind]))}."


_PAIRS = {"hcf": [[12, 18], [16, 24], [20, 30], [18, 27], [24, 40], [15, 25], [36, 48]],
          "lcm": [[4, 6], [6, 8], [12, 18], [8, 12], [10, 15], [9, 12], [6, 9, 12]]}


def drop_praise(text: str) -> str:
    """Remove an opening line that only praises the question."""
    out = re.sub(r"^(?:(?:that|this)(?:'s|’s| is| was)\s+)?(?:such\s+)?(?:an?\s+)?(?:very\s+|really\s+)?(?:great|good|excellent|wonderful|thoughtful|observant|interesting|smart|clever|fantastic|insightful|sharp)\s+(?:question|observation|catch|thinking)\s*[!.,]\s*", "", text.strip(), flags=re.I)
    return out[:1].upper() + out[1:] if out else text


def _measure_question(kind: str, rng: random.Random, avoid: str = "") -> str:
    pool = [p for p in _PAIRS[kind] if not all(re.search(rf"\b{n}\b", avoid) for n in p)] or _PAIRS[kind]
    return f"What is the {kind.upper()} of {_listing(rng.choice(pool))}?"


def practice(spoken: str, topic: str) -> tuple[str, str] | None:
    """A fresh question on the same skill whose answer is computed."""
    rng = random.Random(spoken + topic)
    text = f"{topic}. {spoken}".lower()
    q = None
    if re.search(r"\b(hcf|highest common factor)\b", text) and re.search(r"\b(lcm|lowest common multiple|least common multiple)\b", text) and re.search(r"relation|product", text):
        g, a, b = rng.choice([(4, 2, 3), (6, 2, 3), (5, 3, 4), (3, 4, 5)])
        q = f"The HCF of two numbers is {g} and their LCM is {g * a * b}. If one number is {g * a}, what is the other number?"
    else:
        m = re.search(r"\b(hcf|lcm|highest common factor|lowest common multiple|least common multiple)\b", text)
        if m:
            q = _measure_question(_kind(m.group(1)), rng, spoken)
        elif re.search(r"prime factor", text):
            q = f"What is the prime factorisation of {rng.choice([n for n in (18, 20, 28, 42, 45, 50) if str(n) not in spoken])}?"
        elif re.search(r"central|mean|median|range|mode|average", topic, re.I) or re.search(r"\b(arithmetic mean|median|the mean|the range|the mode|the average)\b", spoken, re.I):
            q = stats_question(spoken) or stats_question(topic)
        elif re.search(r"equation|transpos|unknown|variable", text):
            a, b, x = rng.randint(2, 6), rng.randint(1, 9), rng.randint(3, 9)
            add = rng.random() < 0.5
            c = a * x + b if add else a * x - b
            if re.search(r"application|word problem|real[- ]life|unknown number|statement", text):
                q = f"I think of a number. When I multiply it by {a} and {'add' if add else 'subtract'} {b}, I get {c}. What is the number?"
            else:
                q = f"Solve {a}x {'+' if add else '-'} {b} = {c}."
        else:
            q = _arithmetic_like(spoken, topic, rng)
    res = check_maths(q, "0") if q else None
    return (q, res[0]) if res else None


def _arithmetic_like(spoken: str, topic: str, rng: random.Random) -> str | None:
    text = f"{topic}. {spoken}".lower()
    m = re.search(rf"(?<![\w.])\(?({_NUM})\)?\s*([-+*/×÷x])\s*\(?({_NUM})\)?\s*=", spoken.replace("−", "-"))
    ops = {"+": "+", "-": "-", "*": "×", "×": "×", "x": "×", "/": "÷", "÷": "÷"}
    if m and not re.search(r"grid|tile", text):
        op = ops[m.group(2)]
    else:
        w = re.search(r"multipl|product|divi|quotient|subtract|addition|\badd", text)
        if not w:
            return None
        op = {"m": "×", "p": "×", "d": "÷", "q": "÷", "s": "-", "a": "+"}[w.group(0)[0]]
    if re.search(r"decimal", text) or (m and "." in m.group(0)):
        if op not in "×÷":
            return None
        if (m and m.group(3) in ("10", "100", "1000")) or (not m and re.search(r"\b(10|100|1000)\b", spoken)):
            return f"What is {rng.choice(['6.35', '4.8', '52.6', '3.47'])} {op} {rng.choice([10, 100])}?"
        if op == "×":
            return "What is " + rng.choice(["0.4 × 0.3", "1.5 × 4", "2.5 × 0.2", "0.6 × 5", "1.2 × 0.3"]) + "?"
        if (m and "." in m.group(3)) or re.search(r"divisor|decimal by (another |a )?decimal", text):
            return "What is " + rng.choice(["0.9 ÷ 0.3", "3.6 ÷ 0.6", "2.4 ÷ 0.4", "4.5 ÷ 0.5", "1.6 ÷ 0.2"]) + "?"
        return "What is " + rng.choice(["4.8 ÷ 4", "7.5 ÷ 5", "8.4 ÷ 2", "9.6 ÷ 3"]) + "?"
    if re.search(r"integer|negative|number line", text):
        a, b = rng.randint(3, 9), rng.randint(2, 8)
        if op == "÷":
            return f"What is -{a * b} ÷ {b}?" if rng.random() < 0.5 else f"What is -{a * b} ÷ (-{b})?"
        if op == "×":
            return f"What is {a} × (-{b})?" if rng.random() < 0.5 else f"What is -{a} × (-{b})?"
        if op == "-":
            return f"What is {b} - {a + b}?" if rng.random() < 0.5 else f"What is -{a} - (-{b})?"
        return f"What is -{a + b} + {b}?" if rng.random() < 0.5 else f"What is -{a} + (-{b})?"
    return None


def _squash(s: str) -> str:
    return re.sub(r"[\s()]", "", _norm_math(s).lower())


def repeats_example(spoken: str, question: str, answer: str) -> bool:
    """True when the explanation already solved the exact calculation being asked."""
    eq = equation_in(question)
    if eq:
        return _squash(eq[0]) in _squash(spoken)
    if re.search(r"result|what do (you|we) get|what (will|does) .* become|what happens to the equation", question, re.I):
        for m in re.finditer(rf"(?<![A-Za-z])({_EQ})", question):
            src = m.group(1).strip().rstrip(".").strip()
            if solve_linear(src) and _squash(src) in _squash(spoken):
                return True
    if "prime factor" in question.lower() and check_maths(question, answer):
        return bool(set(re.findall(r"\d+", question)) & set(re.findall(r"\d+", spoken)))
    if check_maths(question, answer) or number_in(answer) is not None:
        nums = re.findall(r"\d+(?:\.\d+)?", question)
        have = set(re.findall(r"\d+(?:\.\d+)?", spoken))
        ans = number_in(answer)
        return bool(nums) and all(n in have for n in nums) and ans is not None and show(abs(ans)) in have
    return False


def vary(question: str) -> tuple[str, str] | None:
    """Make a parallel question with different numbers and a computed answer."""
    eq = equation_in(question)
    if eq:
        src, v, val = eq
        rng = random.Random(src)
        a, b, x = rng.randint(2, 6), rng.randint(1, 9), rng.randint(2, 9)
        if x == val:
            x += 1
        b = min(b, a * x - 1)
        new = f"{a}{v} + {b} = {a * x + b}" if rng.random() < 0.5 else f"{a}{v} - {b} = {a * x - b}"
        return question.replace(src, new), f"{v} = {x}"
    if not check_maths(question, "0"):
        return None
    question = canonical(question)
    rng = random.Random(question)
    m = re.search(rf"({_KINDS})\s+of", question, re.I)
    if m and _kind(m.group(1)) in _PAIRS:
        new = _measure_question(_kind(m.group(1)), rng, question)
        return new, check_maths(new, "0")[0]
    if m and _kind(m.group(1)) in _DATA:
        new = f"Find the {_kind(m.group(1))} of {_listing(rng.choice(_DATA[_kind(m.group(1))]))}."
        return new, check_maths(new, "0")[0]
    if "prime factor" in question.lower() or question.startswith(("The HCF", "I think")):
        return practice(question, "prime factor" if "prime" in question.lower() else ("relationship of HCF and LCM product" if question.startswith("The HCF") else "application of equation"))
    for _ in range(8):
        def bump(m: re.Match) -> str:
            n = m.group(0)
            if "." in n:
                whole, frac = n.split(".")
                return f"{int(whole) + rng.randint(1, 4)}.{frac}"
            k = int(n)
            if k in (10, 100, 1000):
                return n
            return str(max(2, k + rng.choice([-3, -2, 2, 3, 4, 6])))
        new = re.sub(r"\d+(?:\.\d+)?", bump, question)
        res = check_maths(new, "0")
        if res and new != question and "/" not in res[0] and res[0] != "1":
            return new, res[0]
    return None


def leaks(hint: str, answer: str) -> bool:
    h, a = _squash(hint), _squash(answer).strip(".")
    if a and len(a) > 1 and a in h:
        return True
    n = number_in(answer)
    if n is not None and show(n) in re.findall(r"-?\d+(?:\.\d+)?", hint):
        return True
    aw = content_words(answer)
    return len(aw) >= 2 and len(aw & content_words(hint)) / len(aw) > 0.7


# ---------- question checks ----------

_VAGUE = re.compile(
    r"\b(the|this|that|these|above|given|following|said)\s+(given\s+|above\s+|following\s+)?(scenario|situation|example|figure|diagram|picture|statement|passage|excerpt|text|case|problem|options?)\b|"
    r"\b(given|mentioned|shown|described) (above|below|earlier|in the (text|excerpt|book|passage))\b|"
    r"\bwhich (one )?of (the|these|those) (following|options|equations|statements)\b|\bthe following\b|\baccording to the (example|text|excerpt|passage)\b|"
    r"\b(scenario|situation|equation|statement) (given|above|mentioned)\b", re.I)


def question_problem(question: str, answer: str) -> str | None:
    q = question.strip()
    if len(q.split()) < 4:
        return "The question is too short."
    if not answer.strip():
        return "The expected answer is missing."
    m = _VAGUE.search(q)
    if m and len(q.split()) < 22:
        return f"The question refers to '{m.group(0)}' without stating it. Put all needed facts inside the question."
    if re.search(r"\bexample\s*\d|\bfig\.?\s*\d|\bmentioned\s*\??$|\b(mentioned|discussed|described|explained) (in|above|earlier)\b|\baccording to the (example|lesson|explanation)\b", q, re.I):
        return "The question points to something the student cannot see. Put all needed facts inside the question."
    if re.search(r"\b(the|these|those) (given|above|following)\b|\bgiven (marks|data|numbers|values|observations)\b", q, re.I) and len(re.findall(r"\d+", q)) < 2:
        return "The question leaves out the numbers. Include them in the question."
    if re.search(r"\b(mean|median|mode|range|average) of\b", q, re.I) and not re.search(r"\d.*,\s*-?\d|\d+ and -?\d", q) and not re.search(r"formula|define|meaning|what does", q, re.I):
        return "The question leaves out the data. List the numbers in the question."
    if re.search(r"\b(figure|diagram|picture)\b", q, re.I) and re.search(r"\b(given|shown|above|below|this|the) (figure|diagram|picture)", q, re.I):
        return "The student cannot see figures. Ask a question that needs no figure."
    if re.match(r"which\b", q, re.I) and re.search(r"\b(correct|true|represents?)\b", q, re.I) and not re.search(r",| or ", q):
        return "The question asks to choose but gives no choices."
    if re.search(r"\bsymbol\b|≅", q, re.I) and re.search(r"mean|stand|represent|called|symbol", q, re.I) and "≅" in q + answer and not re.search(r"[A-Z]{2}", q):
        return "Do not ask about symbols."
    if re.search(r"\b(parallelogram|quadrilateral)\b", q, re.I) and re.search(r"\b[A-Z]{3,4}\b", q) or (
            re.search(r"triangles? [A-Z]{3}\b", q) and not re.search(r"\d|=", q)):
        return "That question needs a figure. Ask about the rule instead."
    if re.search(r"\b(graph|table|chart)\b", q, re.I) and re.search(r"how many|which|who|most|least|highest|lowest", q, re.I) and not re.search(r"\d", q) and not re.search(r"used|what is a|purpose|called", q, re.I):
        return "The student cannot see the graph. Ask what such a graph is used for."
    if len(answer) > 12 and answer.lower().strip(". ") in q.lower():
        return "The question contains its own answer."
    bad = false_arithmetic(answer)
    if bad:
        return f"The expected answer has wrong arithmetic: {bad}."
    return None


_EXAMPLE = re.compile(r"(?<=[.!?])\s+(?=(?:For )?[Ee]xamples?\b|E\.g|For instance|In [Ee]xample|Consider\b)")
_ACRONYMS = {"HCF", "LCM", "SSS", "SAS", "ASA", "AAS", "RHS", "LHS", "SSA", "AAA", "CPCT", "GCD", "II", "III", "IV", "VI", "OK"}


def _labels(text: str) -> set[str]:
    return set(re.findall(r"\b[A-Z]{2,4}\b", text)) - _ACRONYMS


def drop_example(spoken: str) -> str:
    parts = _EXAMPLE.split(spoken, maxsplit=1)
    return parts[0] if len(parts) == 2 and len(parts[0].split()) >= 6 else spoken


def tidy_explanation(spoken: str) -> str:
    """Drop an example that is left unsolved or leans on a figure or example number."""
    spoken = re.sub(r"\bPOR(S?)\b", r"PQR\1", spoken)
    sentences = re.split(r"(?<=[.!?])\s+", spoken.strip())
    # A question left hanging at the end of the explanation.
    if len(sentences) > 1 and sentences[-1].endswith("?"):
        sentences.pop()
        while len(sentences) > 1 and re.match(r"(start|take|suppose|consider|if|let|imagine|find)\b", sentences[-1], re.I):
            sentences.pop()
        spoken = " ".join(sentences)
    # Lettered geometry examples from scanned figures are easily garbled.
    if re.search(r"congruen", spoken, re.I):
        for i, sent in enumerate(sentences[1:], 1):
            if _labels(sent) and re.search(r"=|≅|congruent to", sent) and not _labels(" ".join(sentences[:i])):
                spoken = " ".join(sentences[:i])
                break
    parts = _EXAMPLE.split(spoken, maxsplit=1)
    if len(parts) < 2 or len(parts[0].split()) < 6:
        return spoken
    ex = parts[1]
    body = re.sub(r"^(?:for )?(?:examples?|for instance|e\.g\.?)\s*[:,]?\s*", "", ex, flags=re.I).strip()
    last = re.split(r"(?<=[.!?])\s+", body)[-1]
    dangling = (re.match(r"(find|solve|calculate|draw|construct|determine|prove|evaluate)\b", last, re.I)
                and not re.search(r"\b(by|giving|gives|get|we|is|so|to get)\b.*=|=.*\b(by|giving|gives|get)\b|\bby\b", last, re.I))
    dangling = dangling or re.search(r"\b(find|calculate|determine) the (mean|median|mode|range|average|hcf|lcm)\b[^.]*\.?$", body, re.I)
    hidden = re.search(r"\bexample\s*\d|^in example|\b(given|adjoining|following) (figure|diagram)|\bfigure (above|below|shows)|\bfig\.", ex, re.I)
    return parts[0] if dangling or hidden else spoken


def thin_explanation(spoken: str) -> str | None:
    if re.search(r"\b(specific|certain|some|these|following|special) rules\b(?!\s*(:|that|such|like|,))[^.]{0,50}\.(?:\s|$)", spoken, re.I) and \
            not re.search(r"rules?\s*:|\b(same|like|unlike|different|opposite) signs?\b|\bif\b", spoken, re.I):
        return "You mentioned rules without stating them. State the actual rule."
    if re.search(r"\b(thus|hence|therefore|so),? the required (number|distance|time|value|answer)\b", spoken, re.I) and not re.search(r"\b(find|to get|which|that|when|if)\b", spoken, re.I):
        return "The explanation is a fragment of a solution. State the rule first, then the full problem and its result."
    return None




def unknown_label(spoken: str, question: str, answer: str) -> str | None:
    """A point label such as CR in the answer that was never introduced."""
    known = set("".join(re.findall(r"\b[A-Z]{1,4}\b", f"{spoken} {question}")))
    for lab in re.findall(r"\b[A-Z]{2,4}\b", answer):
        if lab not in _ACRONYMS and not set(lab) <= known:
            return lab
    return None


def correspondence(question: str, answer: str) -> str | None:
    """'If triangle ABC ≅ triangle XYZ and AB = 5 cm, what is XY?'"""
    m = re.search(r"\b([A-Z]{3})\s*(?:≅|is congruent to)\s*(?:triangle\s+)?([A-Z]{3})\b", question)
    given = re.findall(r"([A-Z]{1,3})\s*(?:=|is|measures)\s*(\d+(?:\.\d+)?)\s*(cm|mm|m|°|degrees)?", question)
    if not m or len(given) != 1:
        return None
    one, two = m.group(1), m.group(2)
    src, val, unit = given[0]
    if not set(src) <= set(one):
        one, two = two, one
    if not set(src) <= set(one):
        return None
    want = {two[one.index(ch)] for ch in src}
    asked = [x for x in re.findall(r"[A-Z]{1,3}", question) if x not in (one, two) and set(x) <= set(two) and len(x) == len(src)]
    if len(asked) != 1 or set(asked[0]) != want or (len(src) == 3 and asked[0][1] != two[one.index(src[1])]):
        return None
    return f"{val}{'°' if unit in ('°', 'degrees') else (' ' + unit if unit else '')}"


def gives_away(spoken: str, question: str, answer: str) -> bool:
    """A wordy question whose numbers and answer were all just said."""
    nums = set(re.findall(r"\d+(?:\.\d+)?", question))
    said = set(re.findall(r"\d+(?:\.\d+)?", answer))
    have = set(re.findall(r"\d+(?:\.\d+)?", spoken))
    if not said or nums or not said <= have:
        return False
    return len(have) >= 2 or bool(re.search(r"\b(difference|total|sum|how many|how much|cost)\b", question, re.I))


def too_hard(question: str, answer: str) -> bool:
    """A plain sum that is awkward for a child to do in their head."""
    q = _norm_math(canonical(question))
    if not re.search(r"\d\)?\s*[-+*/]\s*\(?-?\d", q) or "=" in q:
        return False
    nums = re.findall(r"\d+(?:\.\d+)?", q)
    if len(nums) > 2 or sum(len(n.replace(".", "").strip("0")) for n in nums) > 6:
        return True
    return "/" in q and "." not in q and not re.fullmatch(r"-?\d+", answer)


def mentions_hidden_figure(spoken: str, question: str) -> bool:
    return bool(re.search(r"congruen", spoken, re.I) and _labels(question) and not correspondence(question, ""))


def unchecked_calculation(question: str, answer: str) -> bool:
    """A numeric answer to a numeric question that could not be computed."""
    if number_in(answer) is None and not re.fullmatch(r"(?:rs\.?|₹)\s*\d+(?:\.\d+)?\.?|-?\d+(?:\.\d+)?\s+[a-z]+(?: [a-z]+)?\.?", answer.strip(), re.I):
        return False
    return bool(re.search(r"\d", question)) or bool(re.search(r"\b(twice|thrice|half|double|times|sum|product)\b", question, re.I))


# ---------- student commands ----------

_FILLER = r"(?:(?:so|ok|okay|now|and|then|please|pls|teacher|sir|ma'?am|madam|can you|could you|can we|let'?s|lets|just|kindly|yes|yeah|alright|i want to|i want you to)[\s,]+)*"


def command(text: str) -> str | None:
    t = text.lower().replace("’", "'").strip()
    t = re.sub(r"[.!,]+$", "", t)
    n = len(t.split())
    if n <= 9:
        if re.fullmatch(_FILLER + r"(continue|go on|go ahead|move on|proceed|carry on|next|skip|move ahead|go to the next|go next)(\s+(please|it|this|that|on|now|with|to|the|this|chapter|lesson|class|topic|question|part|one|step|teaching|explaining|ahead|forward))*", t):
            return "next"
        if re.fullmatch(_FILLER + r"(repeat|again|once more|one more time|say (it|that) again|come again|pardon|sorry|what|repeat (it|that|the question|again|please)|say again|can you repeat)(\s+(please|again|it|that|the question|once more))*", t):
            return "repeat"
        if re.fullmatch(_FILLER + r"(give me |tell me |show me |need |i need )?(a |the |one )?(hint|clue)( please)?|help( me)?( please)?", t):
            return "hint"
        if re.fullmatch(_FILLER + r"(tell me|give me|show me|what is|what's|whats)( me)? the (correct |right )?answer\??|i give up|(tell|show) me\??", t):
            return "reveal"
    if re.fullmatch(_FILLER + r"(i )?(really )?(don'?t|do not|dont) (know|have any idea)( the answer| it| this| that)?|no idea|i have no idea|not sure|i'?m not sure|idk|i forgot", t):
        return "dontknow"
    if intent.wants_explanation(text) or re.search(r"\b(i )?(don'?t|do not|didn'?t|did not|can'?t|cannot|couldn'?t) (understand|get (it|this|that|what))\b", t):
        return "explain"
    if intent.wants_repeat(text):
        return "repeat"
    if intent.wants_hint(text):
        return "dontknow"
    if re.search(r"\b(i have|i've got|i got|have) (a|one|another) (doubt|question)\b|\bmy (doubt|question) is\b", t):
        return "doubt"
    if re.match(_FILLER + r"(why|where|how come|what do you mean|what does|what is meant|what'?s the meaning|who|when did|can you explain|explain|tell me (why|how|what|about))\b", t) and n >= 3:
        return "doubt"
    if n >= 5 and re.match(r"(is|are|does|do|can|should) (an?|the|every|all|we|you)\b", t) and not re.match(r"is the answer\b", t):
        return "doubt"
    if n >= 3 and re.match(_FILLER + r"(how (do|did|does|can|to|is|are|come)|what (is|are|was|does|happens|if|about)|which)\b", t) and not re.match(r"what (is|was) (left|common|given)\b", t):
        return "doubt"
    if t.endswith("?") and re.match(_FILLER + r"(what|which|how|is|are|does|do|can|isn'?t|aren'?t|doesn'?t|should)\b", t) and n >= 4:
        if not re.match(r"(is|are|does|can) (it|the answer)\b", t):
            return "doubt"
    return None


def is_ack(text: str) -> bool:
    t = re.sub(r"[^a-z' ]", "", text.lower()).strip()
    return bool(re.fullmatch(r"((yes|yeah|yep|ok|okay|sure|clear|it is clear|it's clear|its clear|i understand|i understood|understood|got it|i got it|fine|alright|thank you|thanks|now|very|all|right|correct)\s*)+", t))


# ---------- storage ----------

def save(session_id: str, kind: str, payload: dict[str, Any]) -> None:
    with db.tx() as conn:
        conn.execute("INSERT INTO events(id, session_id, kind, payload, created_at) VALUES (?, ?, ?, ?, ?)",
                     (str(uuid.uuid4()), session_id, kind, json.dumps(payload, ensure_ascii=False), db.utcnow()))


def current(session: dict[str, Any]) -> dict[str, Any] | None:
    with db.tx() as conn:
        row = conn.execute("SELECT payload FROM events WHERE session_id = ? AND kind = 'lesson' ORDER BY created_at DESC LIMIT 1",
                           (session["id"],)).fetchone()
    if not row:
        return None
    data = json.loads(row["payload"])
    return data if data.get("index") == session["objective_index"] else None


def recent(session_id: str, limit: int = 4) -> list[str]:
    with db.tx() as conn:
        rows = conn.execute("SELECT kind, payload FROM events WHERE session_id = ? AND kind IN ('student','said','lesson') ORDER BY created_at DESC LIMIT ?",
                            (session_id, limit + 2)).fetchall()
    out = []
    for r in rows:
        if r["kind"] == "lesson":
            break
        d = json.loads(r["payload"])
        out.append(("Student: " if r["kind"] == "student" else "Teacher: ") + str(d.get("text", ""))[:300])
    return out[::-1][-limit:]


def reteachings(session_id: str) -> list[str]:
    """Extra explanations given for the current lesson, oldest first."""
    with db.tx() as conn:
        rows = conn.execute("SELECT kind, payload FROM events WHERE session_id = ? AND kind IN ('reteach','lesson') ORDER BY created_at DESC LIMIT 6",
                            (session_id,)).fetchall()
    out = []
    for r in rows:
        if r["kind"] == "lesson":
            break
        out.append(str(json.loads(r["payload"]).get("text", "")))
    return out[::-1]


def cache_key(chapter_id: str, obj_id: str, lang: str, text: str) -> str:
    return "lesson:" + hashlib.sha256(f"{VERSION}|{LLM_MODEL}|{chapter_id}|{obj_id}|{lang}|{text}".encode()).hexdigest()[:32]


def cached(key: str) -> dict[str, Any] | None:
    raw = db.get_setting(key)
    return json.loads(raw) if raw else None


def cache(key: str, data: dict[str, Any]) -> None:
    db.set_setting(key, json.dumps(data, ensure_ascii=False))


# ---------- deciding whether the book covers a doubt ----------

_FILLER_WORDS = set("""use used using uses useful usage happen happens happened called call calling come comes came make makes made making
work works working difference different between same true false wrong right correct real life world important importance
reason purpose learn learning study studying need needed really actually exactly always never sometimes thing things way ways
kind type types part parts word words meaning definition define defined term terms topic chapter lesson concept idea step steps
rule rules method solve solving find finding found put take taking show shows showing become becomes became possible impossible
many much some any all every each other another only also even still now today then than into onto over under after before
because while such very too well good bad easy hard difficult simple simply slowly clear clearly detail details elaborate
describe tell told ask asking asked help helps see look looks looking think thought thought feel try trying done doing
his her him their theirs our ours mine yours someone something anything everything people person
instead rather without within through during both either neither whether though although however therefore
start begin end next last previous above below new old big small long short high low
example examples eg etc okay yes yeah hello thanks thank sorry""".split())


def _stem(w: str) -> str:
    w = w.replace("our", "or") if w.startswith(("colour", "favour", "behaviour")) else w
    return w[:5] if len(w) > 5 else w.rstrip("s") if len(w) > 3 else w


def topic_words(text: str) -> set[str]:
    """The words that say what a question is about."""
    return {_stem(w) for w in re.findall(r"[a-z]{3,}", text.lower()) if w not in STOP and w not in _FILLER_WORDS}


def stems(text: str) -> set[str]:
    return {_stem(w) for w in re.findall(r"[a-z]{3,}", text.lower())}


def outside_answers(session_id: str, limit: int = 4) -> list[dict[str, Any]]:
    """Doubts answered from outside the book in this session, newest first."""
    with db.tx() as conn:
        rows = conn.execute("SELECT payload FROM events WHERE session_id = ? AND kind = 'outside' ORDER BY created_at DESC LIMIT ?",
                            (session_id, limit)).fetchall()
    return [json.loads(r["payload"]) for r in rows]
