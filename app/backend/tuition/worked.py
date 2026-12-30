"""Worked examples of the same kind as the pending question, with different numbers."""
from __future__ import annotations

import random
import re
from fractions import Fraction

from . import lesson

_EASY = {"mean": [[2, 4, 6], [5, 7, 9], [3, 6, 9, 2]], "median": [[8, 3, 5], [9, 2, 6, 4, 7], [6, 1, 4]],
         "range": [[4, 9, 6, 12], [10, 3, 8], [15, 7, 11]], "mode": [[3, 5, 5, 8], [6, 2, 6, 9], [4, 7, 4, 4, 1]]}
_SMALL = {"hcf": [[6, 9], [8, 12], [10, 15], [12, 16]], "lcm": [[3, 4], [4, 6], [2, 5], [6, 8], [3, 5], [2, 7]]}


def _b(n: int | Fraction | str) -> str:
    s = lesson.show(Fraction(n))
    return f"({s})" if s.startswith("-") else s


def _equation(src: str, v: str, avoid: Fraction, rng: random.Random) -> str:
    eq = src.replace(" ", "").replace("−", "-")
    x = rng.choice([k for k in range(2, 10) if k != avoid])
    a = rng.choice([2, 3, 4, 5])
    b = rng.randint(1, min(9, a * x - 1))
    if re.fullmatch(rf"{v}[+-]\d+", eq.split("=")[0]):
        if "+" in eq:
            return f"Take {v} + {b} = {x + b}. Subtract {b} from both sides: {x + b} - {b} = {x}. So {v} = {x}."
        if x + b == avoid:
            x += 1
        return f"Take {v} - {b} = {x}. Add {b} to both sides: {x} + {b} = {x + b}. So {v} = {x + b}."
    if re.fullmatch(rf"\d+\*?{v}", eq.split("=")[0]):
        return f"Take {a}{v} = {a * x}, which means {a} times {v} is {a * x}. Divide both sides by {a}: {a * x} ÷ {a} = {x}. So {v} = {x}."
    if re.fullmatch(rf"{v}[/÷]\d+", eq.split("=")[0]):
        if a * x == avoid:
            x += 1
        return f"Take {v} ÷ {a} = {x}. Multiply both sides by {a}: {x} × {a} = {a * x}. So {v} = {a * x}."
    if re.fullmatch(rf"\d+{v}-\d+", eq.split("=")[0]):
        c = a * x - b
        return (f"Take {a}{v} - {b} = {c}. First add {b} to both sides: {c} + {b} = {a * x}, so {a}{v} = {a * x}. "
                f"Then divide both sides by {a}: {a * x} ÷ {a} = {x}. So {v} = {x}.")
    c = a * x + b
    return (f"Take {a}{v} + {b} = {c}. First subtract {b} from both sides: {c} - {b} = {a * x}, so {a}{v} = {a * x}. "
            f"Then divide both sides by {a}: {a * x} ÷ {a} = {x}. So {v} = {x}.")


def _measure(kind: str, n: list[int]) -> str:
    val = lesson.show(lesson._measure(kind, n))
    lst = lesson._listing(n)
    if kind == "hcf":
        f = [", ".join(str(d) for d in range(1, k + 1) if k % d == 0) for k in n]
        return f"Find the HCF of {lst}. Factors of {n[0]} are {f[0]}. Factors of {n[1]} are {f[1]}. The biggest one in both lists is {val}, so the HCF of {lst} is {val}."
    if kind == "lcm":
        f = [", ".join(str(m) for m in range(k, int(val) + 1, k)) for k in n]
        return f"Find the LCM of {lst}. Multiples of {n[0]} are {f[0]}. Multiples of {n[1]} are {f[1]}. The first one in both lists is {val}, so the LCM of {lst} is {val}."
    if kind == "mean":
        return f"Find the mean of {lst}. First add them: {' + '.join(map(str, n))} = {sum(n)}. There are {len(n)} numbers, so {sum(n)} ÷ {len(n)} = {val}. The mean of {lst} is {val}."
    if kind == "median":
        return f"Find the median of {lst}. First arrange them in order: {', '.join(map(str, sorted(n)))}. The middle number is {val}, so the median of {lst} is {val}."
    if kind == "range":
        return f"Find the range of {lst}. The largest is {max(n)} and the smallest is {min(n)}. Subtract: {max(n)} - {min(n)} = {val}. So the range of {lst} is {val}."
    return f"Find the mode of {lst}. Count how often each number appears. {val} appears most often, so the mode of {lst} is {val}."


def _sum(expr: str, rng: random.Random) -> str | None:
    m = re.fullmatch(rf"\(?({lesson._NUM})\)?\s*([-+*/×÷x])\s*\(?({lesson._NUM})\)?", expr.strip())
    if not m:
        return None
    a, op, b = m.group(1), {"*": "×", "x": "×", "/": "÷"}.get(m.group(2), m.group(2)), m.group(3)
    avoid = lesson.safe_eval_arithmetic(lesson._norm_math(expr))
    if "." in a or "." in b:
        if b in ("10", "100", "1000"):
            pool = [f"{p} {op} {b}" for p in ("2.5", "4.36", "31.7", "6.2")]
        elif op == "×":
            pool = ["0.2 × 0.3", "0.5 × 0.4", "1.5 × 0.2"] if "." in b else ["1.5 × 2", "0.3 × 3", "2.5 × 4"]
        elif op == "÷":
            pool = ["0.8 ÷ 0.2", "1.5 ÷ 0.5", "1.2 ÷ 0.3"] if "." in b else ["4.6 ÷ 2", "9.3 ÷ 3", "8.4 ÷ 4"]
        else:
            pool = [f"2.5 {op} 1.2", f"4.5 {op} 2.5"]
        for p in rng.sample(pool, len(pool)):
            val = lesson.safe_eval_arithmetic(lesson._norm_math(p))
            if val != avoid and p != expr.strip():
                return f"For example, {p} = {lesson.show(val)}."
        return None
    A, B = int(a), int(b)
    for _ in range(20):
        p, q = rng.randint(2, 9), rng.randint(2, 7)
        if op == "÷":
            p *= q
        p, q = (-p if A < 0 else p), (-q if B < 0 else q)
        val = lesson.safe_eval_arithmetic(lesson._norm_math(f"({p}){op}({q})"))
        if val != avoid and (p, q) != (A, B):
            return f"For example, {p} {op} {_b(q)} = {lesson.show(val)}."
    return None


def example(question: str, attempt: int = 0) -> str | None:
    """A correct, step-by-step example parallel to the question, or None."""
    q = lesson.canonical(question).strip().replace("−", "-").replace("–", "-")
    rng = random.Random(f"{q}|{attempt}")
    eq = lesson.equation_in(q)
    if eq:
        return _equation(eq[0], eq[1], eq[2], rng)
    if not lesson.check_maths(q, "0"):
        return None
    nums = [int(n) for n in re.findall(r"\d+", q)]
    m = re.search(rf"({lesson._KINDS})\s+of", q, re.I)
    if q.startswith("The HCF"):
        g, a, b = rng.choice([t for t in ((2, 2, 3), (3, 2, 3), (4, 3, 5), (5, 2, 3)) if t[0] != nums[0]])
        lcm, one = g * a * b, g * a
        return (f"Suppose the HCF is {g}, the LCM is {lcm} and one number is {one}. Multiply HCF and LCM: {g} × {lcm} = {g * lcm}. "
                f"Then divide by the known number: {g * lcm} ÷ {one} = {g * b}. So the other number is {g * b}.")
    if m:
        kind = lesson._kind(m.group(1))
        ans = lesson.check_maths(q, "0")[0]
        cands = [p for p in {**_EASY, **_SMALL}[kind] if sorted(p) != sorted(nums)]
        cands = [p for p in cands if lesson.show(lesson._measure(kind, p)) != ans] or cands
        pool = [_measure(kind, p) for p in cands]
        pool = [e for e in pool if not lesson.repeats_example(e, q, ans)] or pool
        return pool[(random.Random(q).randrange(len(pool)) + attempt) % len(pool)]
    if "prime factor" in q.lower():
        n = rng.choice([k for k in (12, 18, 20, 30) if k != nums[0]])
        steps, rest = [], n
        fs = lesson.prime_factors(n)
        for f in fs[:-1]:
            steps.append(f"{rest} ÷ {f} = {rest // f}")
            rest //= f
        return f"Take {n}. Keep dividing by prime numbers: {', then '.join(steps)}. So {n} = {' × '.join(map(str, fs))}."
    if q.startswith("I think"):
        return _equation("2x+1=5", "x", Fraction(lesson.check_maths(q, "0")[0]), rng)
    m = re.search(rf"({lesson._EXPR})\s*[?.]?$", q)
    return _sum(m.group(1), rng) if m else None


def wrong_solution(text: str) -> str | None:
    """Catch an equation followed within a few sentences by a wrong value."""
    t = text.replace("−", "-")
    found = None
    for m in re.finditer(rf"(?<![A-Za-z])({lesson._EQ})", t):
        eq = m.group(1).strip().rstrip(".").strip()
        s = re.fullmatch(r"([a-z])\s*=\s*(-?\d+(?:\.\d+)?)", eq)
        if not s:
            sol = lesson.solve_linear(eq)
            if sol:
                found = (eq, *sol)
            continue
        if found and s.group(1) == found[1] and Fraction(s.group(2)) != found[2]:
            if not re.search(r"\b(not|wrong|check if|whether)\b", t[max(0, m.start() - 30): m.end() + 20], re.I):
                return f"{found[0]} gives {found[1]} = {lesson.fmt(found[2])}"
    return None
