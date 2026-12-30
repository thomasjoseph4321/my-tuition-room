"""Choose a board diagram for a lesson and fill it with the numbers the teacher used."""
from __future__ import annotations

import math
import re
from fractions import Fraction
from typing import Any

from . import lesson

Spec = dict[str, Any]


def _norm(text: str) -> str:
    t = text.replace("−", "-").replace("–", "-").replace("—", " ")
    t = re.sub(r"(?<=[\d)])\s+divided by\s+(?=[\d(\-])", " ÷ ", t, flags=re.I)
    t = re.sub(r"(?<=[\d)])\s+(?:multiplied by|times)\s+(?=[\d(\-])", " × ", t, flags=re.I)
    t = re.sub(r"(?<=[\d)])\s+plus\s+(?=[\d(\-])", " + ", t, flags=re.I)
    t = re.sub(r"(?<=[\d)])\s+minus\s+(?=[\d(\-])", " - ", t, flags=re.I)
    t = re.sub(r"(?<=[\d)])\s+(?:equals|is equal to|gives|makes)\s+(?=-?\d)", " = ", t, flags=re.I)
    t = re.sub(r"\b(?:negative|minus)\s+(?=\d)", "-", t, flags=re.I)
    t = re.sub(r"(?<=[\d)])\s*[xX*]\s*(?=[\d(\-])", " × ", t)
    return t


def _num(x: float | Fraction) -> str:
    return lesson.show(Fraction(x).limit_denominator(10000))


def _unique(items: list[float]) -> list[float]:
    out: list[float] = []
    for i in items:
        if i not in out:
            out.append(i)
    return out


def _lengths(t: str) -> tuple[list[float], str]:
    found = re.findall(r"(\d+(?:\.\d+)?)\s*-?\s*(cm|centimet(?:er|re)s?|mm|m|met(?:er|re)s?|units?)\b", t, re.I)
    unit = "cm"
    if found:
        u = found[0][1].lower()
        unit = "cm" if u.startswith("c") else "mm" if u == "mm" else "units" if u.startswith("u") else "m"
    return [float(v) for v, _ in found if float(v) > 0], unit


def _angles(t: str) -> list[float]:
    return [float(v) for v in re.findall(r"(\d+(?:\.\d+)?)\s*-?\s*(?:°|degrees?|deg\b)", t, re.I) if 0 < float(v) < 180]


def _example(t: str) -> str:
    parts = re.split(r"(?i)\b(?:for examples?|for instance|examples?|e\.g\.)\b", t, maxsplit=1)
    return parts[1] if len(parts) > 1 else t


# ---------- arithmetic found in an explanation ----------

_N = r"\(?\s*(-?\d+(?:\.\d+)?)\s*\)?"


def _sums(t: str) -> list[tuple[str, str, str, str]]:
    out = []
    for m in re.finditer(rf"(?<![\w.)+\-×÷/]){_N}\s*([+\-×÷/])\s*{_N}\s*=\s*{_N}(?![\w(]|\.\d|\s*[+\-×÷/])", t):
        before = t[: m.start()].rstrip()
        if before and before[-1] in "+-×÷/=(":
            continue
        a, op, b, c = m.groups()
        op = "÷" if op == "/" else op
        val = lesson.safe_eval_arithmetic(f"({a}){ {'×': '*', '÷': '/'}.get(op, op) }({b})")
        if val is not None and val == Fraction(c):
            out.append((a, op, b, c))
    for m in re.finditer(rf"(?:divide|dividing)\s+{_N}\s+by\s+{_N}[^.=]{{0,60}}?(?:get|is|=|result is|gives)\s+{_N}", t, re.I):
        a, b, c = m.groups()
        if Fraction(b) and Fraction(a) / Fraction(b) == Fraction(c):
            out.append((a, "÷", b, c))
    for m in re.finditer(rf"(?:multiply|multiplying)\s+{_N}\s+(?:by|with)\s+{_N}[^.=]{{0,60}}?(?:get|is|=|result is|gives)\s+{_N}", t, re.I):
        a, b, c = m.groups()
        if Fraction(a) * Fraction(b) == Fraction(c):
            out.append((a, "×", b, c))
    return out


def _asked_sum(q: str) -> tuple[str, str, str] | None:
    c = _norm(lesson.canonical(q))
    m = re.search(rf"{_N}\s*([+\-×÷/])\s*{_N}", c)
    return (m.group(1), "÷" if m.group(2) == "/" else m.group(2), m.group(3)) if m else None


def _pick(options: list[Any], clash) -> Any:
    return next((o for o in options if not clash(o)), options[0])


# ---------- geometry ----------

_RULES = [
    ("RHS", r"\bRHS\b|hypotenuse"),
    ("AAS", r"\bAAS\b|angle[- ]angle[- ]side"),
    ("ASA", r"\bASA\b|angle[- ]side[- ]angle|two angles and (?:the |an )?included side"),
    ("SAS", r"\bSAS\b|side[- ]angle[- ]side|two sides and (?:the |an )?included angle"),
    ("SSS", r"\bSSS\b|side[- ]side[- ]side|(?:all )?three (?:corresponding )?sides"),
]


def _rule(t: str) -> str | None:
    hits = []
    for name, pat in _RULES:
        m = re.search(pat, t, re.I)
        if m:
            hits.append((m.start(), name))
    return min(hits)[1] if hits else None


def _triangle_points(a: float, b: float, c: float) -> list[list[float]] | None:
    """Vertices for a triangle with base c, left side a and right side b."""
    if min(a, b, c) <= 0 or a + b <= c or a + c <= b or b + c <= a:
        return None
    x = (a * a + c * c - b * b) / (2 * c)
    y = math.sqrt(max(a * a - x * x, 0))
    if y < 0.25 * max(a, b, c):
        return None
    return [[0, 0], [c, 0], [round(x, 4), round(y, 4)]]


def _from_sas(base: float, left: float, deg: float) -> list[list[float]]:
    r = math.radians(deg)
    return [[0, 0], [base, 0], [round(left * math.cos(r), 4), round(left * math.sin(r), 4)]]


def _from_asa(base: float, d1: float, d2: float) -> list[list[float]]:
    r1, r2 = math.radians(d1), math.radians(d2)
    left = base * math.sin(r2) / math.sin(math.pi - r1 - r2)
    return _from_sas(base, left, d1)


def _triangles(rule: str | None, t: str, q: str) -> Spec:
    ex = _example(t)
    lens, unit = _lengths(ex)
    angs = _angles(ex)
    L = lambda v: f"{_num(v)} {unit}"
    D = lambda v: f"{_num(v)}°"
    # sides: 0 base, 1 right, 2 left. angles: 0 left vertex, 1 right vertex, 2 top.
    sides: dict[str, str] = {}
    angles: dict[str, str] = {}
    pts = _from_asa(5, 60, 50)
    names: list[str] = []
    if rule == "SSS":
        u = sorted(lens[:3], reverse=True) if len(lens) >= 3 else []
        got = _triangle_points(u[1], u[2], u[0]) if u else None
        pts = got or _triangle_points(4, 5, 6)
        sides = {"0": L(u[0]), "2": L(u[1]), "1": L(u[2])} if got else {"0": "", "2": "", "1": ""}
    elif rule == "SAS":
        u = _unique(lens)[:2] if len(_unique(lens)) >= 2 else lens[:2]
        if len(u) == 2 and angs and 35 <= angs[0] <= 120 and max(u) / min(u) <= 2.5:
            pts = _from_sas(u[0], u[1], angs[0])
            sides, angles = {"0": L(u[0]), "2": L(u[1])}, {"0": D(angs[0])}
        else:
            pts = _from_sas(5, 4, 60)
            sides, angles = {"0": "", "2": ""}, {"0": ""}
    elif rule in ("ASA", "AAS"):
        u = _unique(angs)[:2] if len(_unique(angs)) >= 2 else angs[:2]
        ok = len(u) == 2 and min(u) >= 35 and sum(u) <= 145 and lens
        if ok:
            pts = _from_asa(lens[0], u[0], u[1])
            angles = {"0": D(u[0]), "1": D(u[1])}
            sides = {"0" if rule == "ASA" else "1": L(lens[0])}
        else:
            angles = {"0": "", "1": ""}
            sides = {"0" if rule == "ASA" else "1": ""}
    elif rule == "RHS":
        u = sorted(_unique(lens))
        if len(u) >= 2 and u[0] / u[-1] > 0.3 and u[0] / u[-1] < 0.95:
            side, hyp = u[0], u[-1]
            pts = [[0, 0], [side, 0], [0, round(math.sqrt(hyp * hyp - side * side), 4)]]
            sides = {"0": L(side), "1": L(hyp)}
        else:
            pts = [[0, 0], [4, 0], [0, 3]]
            sides = {"0": "", "1": ""}
        angles = {"0": "90°"}
    else:
        sides, angles = {"0": "", "2": "", "1": ""}, {"0": "", "1": "", "2": ""}
        m = re.search(r"\b([A-Z]{3})\s*(?:≅|is congruent to)\s*(?:triangle\s+)?([A-Z]{3})\b", q)
        given = re.findall(r"([A-Z]{2})\s*(?:=|is|measures)\s*(\d+(?:\.\d+)?)\s*(cm|mm|m)?", q)
        if m and len(given) == 1 and lesson.correspondence(q, ""):
            one, two = m.group(1), m.group(2)
            src, val, un = given[0]
            if not set(src) <= set(one):
                one, two = two, one
            names = [one, two]
            idx = frozenset(one.index(ch) for ch in src)
            key = {frozenset((0, 1)): "0", frozenset((1, 2)): "1", frozenset((0, 2)): "2"}[idx]
            sides = {"0": "", "2": "", "1": "", key: f"{val} {un}".strip()}
    return {"kind": "triangles", "rule": rule or "", "points": pts, "sides": sides, "angles": angles, "names": names}


def _congruence(topic: str, t: str, q: str) -> Spec:
    ex = _example(t)
    lens, unit = _lengths(ex)
    angs = _angles(ex)
    lab = f"{_num(lens[0])} {unit}" if lens else ""
    if re.search(r"triangle", topic, re.I) or _rule(topic):
        # Later parts of one section can move on to another rule.
        return _triangles(_rule(t) or _rule(topic), t, q)
    for text in (topic, t):
        if text is t and (_rule(t) or re.search(r"triangle", t, re.I)):
            return _triangles(_rule(t), t, q)
        if re.search(r"line segment", text, re.I):
            return {"kind": "segments", "label": lab}
        if re.search(r"rectangle", text, re.I):
            u = _unique(lens)
            if len(u) >= 2:
                w, h = max(u[:2]), min(u[:2])
                return {"kind": "rectangles", "ratio": w / h, "w": f"{_num(w)} {unit}", "h": f"{_num(h)} {unit}"}
            return {"kind": "rectangles", "ratio": 1.7, "w": "", "h": ""}
        if re.search(r"\bsquares?\b", text, re.I) and text is topic:
            return {"kind": "rectangles", "ratio": 1, "w": lab, "h": lab}
        if re.search(r"circle", text, re.I):
            return {"kind": "circles", "label": lab}
        if re.search(r"angles?\b", text, re.I):
            a = angs[0] if angs and 15 <= angs[0] <= 160 else None
            return {"kind": "angles", "angle": a or 50, "label": f"{_num(a)}°" if a else ""}
    return {"kind": "shapes", "shape": "coin" if re.search(r"coin", t, re.I) else "shape"}


def _construction(topic: str, t: str, q: str) -> Spec | None:
    both = f"{topic} {t}"
    lens, unit = _lengths(t)
    lab = f"{_num(lens[0])} {unit}" if lens else ""
    if re.search(r"tiling|tessellat|tangram", both, re.I) and not re.search(r"construct|perpendicular|parallel", topic, re.I):
        m = re.search(r"(\d{1,2})\s*(?:×|by)\s*(\d{1,2})\s*(?:grid|rectangle|board)|grid of (\d{1,2})\s*(?:×|by)\s*(\d{1,2})", t, re.I)
        rows, cols = (4, 6)
        if m:
            g = [int(v) for v in m.groups() if v]
            if 2 <= g[0] <= 8 and 2 <= g[1] <= 10 and (g[0] * g[1]) % 2 == 0:
                rows, cols = g
        elif not m and re.search(r"hexagon", t, re.I):
            return {"kind": "hexagons"}
        asked = re.search(r"(\d+)\s*(?:×|by)\s*(\d+)", _norm(q))
        if asked and {int(asked.group(1)), int(asked.group(2))} == {rows, cols} and not m:
            rows, cols = 4, 4
        return {"kind": "tiles", "rows": rows, "cols": cols}
    if re.search(r"parallel", topic, re.I) or (re.search(r"parallel lines?|line parallel", t, re.I) and not re.search(r"perpendicular", topic, re.I)):
        if re.search(r"distance", topic, re.I):
            return {"kind": "parallel", "mode": "distance", "label": lab}
        return {"kind": "parallel", "mode": "point", "label": ""}
    if re.search(r"sulba|perpendicular bisector", topic, re.I) or (re.search(r"perpendicular bisector", t, re.I) and re.search(r"construct|perpendicular", topic, re.I)):
        return {"kind": "bisector"}
    if re.search(r"perpendicular", topic, re.I):
        return {"kind": "perpendicular", "outside": bool(re.search(r"outside|above the line|from a point (?:not|lying)", t, re.I))}
    if re.search(r"angle", topic, re.I) and re.search(r"construct|bisect", both, re.I):
        angs = [a for a in _angles(t) if a in (30, 45, 60, 90, 120, 135, 150)]
        if re.search(r"special|measure", topic, re.I) or (angs and not re.search(r"copy|equal to (?:a|the) given", t, re.I)):
            return {"kind": "construct_angle", "angle": angs[0] if angs else 60}
        if re.search(r"bisect", t, re.I) and not re.search(r"copy|equal to (?:a|the) given", t, re.I):
            return {"kind": "angle_bisector"}
        return {"kind": "copy_angle"}
    return None


# ---------- numbers ----------

def _integers(topic: str, t: str, q: str) -> Spec:
    asked = _asked_sum(q)
    same = lambda s: bool(asked) and (float(s[0]), s[1], float(s[2])) == (float(asked[0]), asked[1], float(asked[2]))
    sums = [s for s in _sums(t) if all(re.fullmatch(r"-?\d+", v) for v in (s[0], s[2], s[3])) and not same(s)]
    sums = [(int(a), op, int(b), int(c)) for a, op, b, c in sums]
    sums.sort(key=lambda s: min(s[0], s[2], s[3]) >= 0)  # Prefer an example with a negative number.

    def line(a: int, op: str, b: int) -> Spec:
        step = b if op == "+" else -b
        return {"kind": "numberline", "start": a, "step": step, "jumps": 1, "text": f"{a} {'+' if op == '+' else '−'} {f'({b})' if b < 0 else b} = {a + step}"}

    def jumps(a: int, b: int) -> Spec | None:
        n, k = (a, b) if a > 0 else (b, a)
        if 2 <= n <= 5 and k != 0 and abs(n * k) <= 20:
            return {"kind": "numberline", "start": 0, "step": k, "jumps": n, "text": f"{a} × {f'({b})' if b < 0 else b} = {a * b}"}
        return None

    for a, op, b, c in sums:
        if op in "+-" and b != 0 and max(abs(a), abs(c)) <= 15:
            return line(a, op, b)
        if op == "×" and jumps(a, b):
            return jumps(a, b)  # type: ignore[return-value]
        if op in "×÷":
            return {"kind": "signs", "sign": op, "text": f"{a} {op} {f'({b})' if b < 0 else b} = {c}"}
    both = f"{topic} {t}"
    op = asked[1] if asked else None
    if not op:
        m = re.search(r"multipl|product|divi|quotient|subtract|addition|\badd", both, re.I)
        op = {"m": "×", "p": "×", "d": "÷", "q": "÷", "s": "-", "a": "+"}.get(m.group(0)[0].lower()) if m else None
    clash = lambda o: same(o)
    if op == "+":
        return line(*_pick([(-5, "+", 3), (-2, "+", 6), (2, "+", -6)], clash))
    if op == "-":
        return line(*_pick([(2, "-", 5), (-1, "-", 4), (3, "-", -2)], clash))
    if op == "×":
        return jumps(*_pick([(3, -2), (4, -2), (2, -3)], lambda o: same((o[0], "×", o[1]))))  # type: ignore[return-value]
    if op == "÷":
        return {"kind": "signs", "sign": "÷", "text": ""}
    return {"kind": "numberline", "start": 0, "step": 0, "jumps": 0, "text": ""}


def _lists(t: str, kinds: str) -> list[tuple[str, list[int]]]:
    out = []
    for m in re.finditer(rf"\b({kinds})\s+(?:of|for)\s+(?:the\s+)?(?:(?:two |three )?(?:numbers|marks|data|observations|values|scores|set|data set|following numbers)\s*:?\s*)?({lesson._LIST})", t, re.I):
        out.append((lesson._kind(m.group(1)), [int(n) for n in re.findall(r"\d+", m.group(2))]))
    return out


def _factors(topic: str, t: str, q: str) -> Spec:
    kinds = r"hcf|lcm|highest common factor|lowest common multiple|least common multiple"
    asked = _lists(q, kinds)
    asked_sets = [sorted(n) for _, n in asked]
    qnums = {int(n) for n in re.findall(r"\d+", q)}
    found = [(k, n) for k, n in _lists(t, kinds) if sorted(n) not in asked_sets and all(2 <= v <= 500 for v in n)]
    both = f"{topic} {t}"
    has_h = bool(re.search(r"\bhcf\b|highest common factor", both, re.I))
    has_l = bool(re.search(r"\blcm\b|lowest common multiple|least common multiple", both, re.I))

    if has_h and has_l and re.search(r"relation|product of (?:the |their |two )", both, re.I):
        pairs = [n for _, n in found if len(n) == 2 and 1 < math.gcd(*n) < min(n)]
        a, b = pairs[0] if pairs else _pick([[12, 18], [8, 12], [10, 15]], lambda p: set(p) & qnums)
        return {"kind": "relation", "a": a, "b": b, "hcf": math.gcd(a, b), "lcm": math.lcm(a, b)}
    kind = asked[0][0] if asked else found[0][0] if found else None
    if not kind:
        m = re.search(kinds, both, re.I)
        kind = lesson._kind(m.group(0)) if m else None
    if not kind:
        n = None
        for m in re.finditer(r"(\d{1,3})\s*=\s*((?:\d+\s*×\s*)+\d+)", t):
            v, fs = int(m.group(1)), sorted(int(x) for x in re.findall(r"\d+", m.group(2)))
            if 4 <= v <= 200 and fs == lesson.prime_factors(v) and v not in qnums:
                n = v
                break
        n = n or _pick([36, 24, 60, 30], lambda v: v in qnums)
        fs = lesson.prime_factors(n)
        return {"kind": "tree", "n": n, "factors": fs} if len(fs) <= 6 else {"kind": "ladder", "mode": "prime", "nums": [n], "rows": _ladder([n], "lcm"), "result": " × ".join(map(str, fs))}
    nums = next((n for k, n in found if k == kind and len(n) <= 4 and (kind == "lcm" or math.gcd(*n) > 1)), None)
    if nums and kind == "lcm" and len(_ladder(nums, "lcm")) > 8:
        nums = None
    pool = [[12, 18], [16, 24], [20, 30]] if kind == "hcf" else [[6, 8], [12, 18], [4, 10]]
    nums = nums or _pick(pool, lambda p: sorted(p) in asked_sets)
    res = math.gcd(*nums) if kind == "hcf" else math.lcm(*nums)
    if re.search(r"division|ladder", both, re.I) or len(nums) > 2 or (kind == "lcm" and res > 12 * max(nums)):
        return {"kind": "ladder", "mode": kind, "nums": nums, "rows": _ladder(nums, kind), "result": str(res)}
    if kind == "hcf":
        fac = [[d for d in range(1, n + 1) if n % d == 0] for n in nums]
        if max(map(len, fac)) > 12:
            return {"kind": "ladder", "mode": kind, "nums": nums, "rows": _ladder(nums, kind), "result": str(res)}
        return {"kind": "common", "mode": "hcf", "nums": nums, "lists": fac, "result": res}
    return {"kind": "common", "mode": "lcm", "nums": nums, "lists": [list(range(n, res + 1, n)) for n in nums], "result": res}


def _ladder(nums: list[int], mode: str) -> list[dict[str, Any]]:
    rows, cur, d = [], list(nums), 2
    while True:
        if mode == "hcf":
            g = math.gcd(*cur)
            if g == 1:
                break
            d = lesson.prime_factors(g)[0]
        else:
            left = [v for v in cur if v > 1]
            if not left:
                break
            d = min(lesson.prime_factors(v)[0] for v in left)
        rows.append({"d": d, "vals": cur})
        cur = [v // d if v % d == 0 else v for v in cur]
    rows.append({"d": 0, "vals": cur})
    return rows


def _decimals(topic: str, t: str, q: str) -> Spec:
    asked = _asked_sum(q)
    same = lambda s: bool(asked) and (Fraction(s[0]), s[1], Fraction(s[2])) == (Fraction(asked[0]), asked[1], Fraction(asked[2]))
    places = lambda s: len(s.split(".")[1]) if "." in s else 0
    sums = [s for s in _sums(t) if s[1] in "×÷" and not same(s) and ("." in s[0] or "." in s[2])]
    both = f"{topic} {t}"
    if sums:
        a, op, b, c = sums[0]
    else:
        op = asked[1] if asked and asked[1] in "×÷" else "÷" if re.search(r"divi", topic, re.I) or (re.search(r"divi", t, re.I) and not re.search(r"multipl", topic, re.I)) else "×"
        if (asked and asked[2] in ("10", "100", "1000")) or (not asked and re.search(r"\b(?:10|100|1000)\b", t)):
            pool = [("3.45", "×", "10"), ("2.75", "×", "100")] if op == "×" else [("45.6", "÷", "10"), ("72.5", "÷", "100")]
        elif op == "×":
            pool = [("0.3", "×", "0.2"), ("1.2", "×", "0.4")] if re.search(r"by (?:a |another )?decimal", both, re.I) or (asked and "." in asked[2]) else [("1.5", "×", "3"), ("2.4", "×", "3")]
        else:
            pool = [("1.2", "÷", "0.4"), ("2.5", "÷", "0.5")] if re.search(r"divisor|another decimal|by a decimal", both, re.I) or (asked and "." in asked[2]) else [("6.4", "÷", "4"), ("9.6", "÷", "3")]
        a, op, b = _pick(pool, same)
        c = lesson.show(Fraction(a) * Fraction(b) if op == "×" else Fraction(a) / Fraction(b))
    if b in ("10", "100", "1000"):
        return {"kind": "shift", "a": a, "sign": op, "b": b, "c": c, "places": len(b) - 1}
    if op == "×":
        da, db_ = a.replace(".", "").lstrip("0") or "0", b.replace(".", "").lstrip("0") or "0"
        prod = str(int(da) * int(db_))
        total = places(a) + places(b)
        exact = lesson.show(Fraction(a) * Fraction(b))
        full = exact + ("0" * (total - places(exact)) if "." in exact else "." + "0" * total)
        return {"kind": "decimal_mul", "a": a, "b": b, "c": full, "pa": places(a), "pb": places(b), "whole": f"{da} × {db_} = {prod}"}
    k = places(b)
    scale = 10 ** k
    return {"kind": "decimal_div", "a": a, "b": b, "c": c, "scale": scale,
            "a2": lesson.show(Fraction(a) * scale), "b2": lesson.show(Fraction(b) * scale)}


def _stats(topic: str, t: str, q: str) -> Spec:
    kinds = r"arithmetic mean|mean|average|median|mode|range"
    asked = _lists(q, kinds)
    found = [(k, n) for k, n in _lists(t, kinds) if 3 <= len(n) <= 10]
    if not found:
        m = re.search(r"(\d+(?:\s*,\s*(?:and\s+)?\d+){2,}(?:\s*,?\s*and\s+\d+)?)", t)
        k = re.search(rf"\b({kinds})\b", t, re.I)
        if m and k:
            n = [int(x) for x in re.findall(r"\d+", m.group(1))]
            if len(n) <= 10:
                found = [(lesson._kind(k.group(1)), n)]
    m = re.search(rf"\b({kinds})\b", f"{q} {t} {topic}", re.I)
    kind = asked[0][0] if asked else lesson._kind(m.group(1)) if m else "mean"
    clash = lambda n: any(sorted(n) == sorted(a) for _, a in asked)
    nums = next((n for k, n in found if k == kind and not clash(n)), None)
    if nums and (max(nums) > 1000 or lesson._measure(kind, nums) is None or "/" in lesson.show(lesson._measure(kind, nums)) or max(nums) == 0):
        nums = None
    pools = {"mean": [[2, 8, 4, 6], [3, 9, 6, 10, 7]], "median": [[7, 2, 9, 4, 5], [8, 3, 11, 6, 1]],
             "range": [[6, 14, 9, 4, 11], [5, 12, 8, 15]], "mode": [[3, 5, 5, 2, 5, 7], [4, 6, 4, 8, 4]]}
    nums = nums or _pick(pools[kind], clash)
    val = lesson._measure(kind, nums)
    return {"kind": "stats", "mode": kind, "nums": nums, "value": float(val), "label": lesson.show(val)}


def _transposed(left: str, right: str) -> str:
    """The next step for a simple equation such as 3x - 6 = 9."""
    m = re.fullmatch(r"(\d*\.?\d*\s*[a-z])\s*([+-])\s*(\d+(?:\.\d+)?)", left)
    if not m or not re.fullmatch(r"-?\d+(?:\.\d+)?", right):
        return ""
    term, sign, k = m.groups()
    return f"{term} = {right} {'-' if sign == '+' else '+'} {k}"


def _equation(topic: str, t: str, q: str) -> Spec:
    asked = lesson.equation_in(q)
    squash = lambda s: re.sub(r"\s", "", s)
    move = bool(re.search(r"transpos", f"{topic} {t}", re.I))

    def spec(left: str, right: str, result: str) -> Spec:
        out = {"kind": "balance", "left": left, "right": right, "result": result, "move": move}
        step = _transposed(left, right) if move else ""
        if step and squash(f"{left}={right}") not in squash(q):
            out["step"] = step
        return out

    for m in re.finditer(rf"(?<![A-Za-z])({lesson._EQ})", t):
        eq = m.group(1).strip().rstrip(".").strip()
        if eq.endswith(")") and eq.count(")") > eq.count("("):
            eq = eq[:-1].strip()
        if eq.startswith("(") and eq.count("(") > eq.count(")"):
            eq = eq[1:].strip()
        if re.fullmatch(r"[a-z]\s*=\s*-?[\d.]+", eq) or eq.count("(") != eq.count(")") or t[m.end():].startswith("="):
            continue
        sol = lesson.solve_linear(eq)
        if sol and not (asked and squash(asked[0]) == squash(eq)):
            left, right = (x.strip() for x in eq.split("="))
            if max(len(left), len(right)) > 22:
                continue
            shown = sol[1].denominator == 1
            return spec(left, right, f"{sol[0]} = {lesson.fmt(sol[1])}" if shown else "")
    if asked:
        left, right = (x.strip() for x in asked[0].split("="))
        if max(len(left), len(right)) <= 22:
            return {"kind": "balance", "left": left, "right": right, "result": "", "move": False}
    return spec("x + 3", "8", "x = 5")


def choose(chapter: str, topic: str, spoken: str, question: str = "", excerpt: str = "") -> Spec | None:
    """Return a diagram for this lesson, or None when no drawing fits."""
    t = _norm(spoken)
    both = f"{topic} {t}"
    ctx = f"{chapter} {topic}"
    spec: Spec | None = None
    try:
        if re.search(r"congruen", f"{both} {chapter}", re.I) or (re.search(r"geometric twins", chapter, re.I)):
            spec = _congruence(topic, t, question)
        elif (c := _construction(topic, t, question)) is not None:
            spec = c
        elif re.search(r"bar graph|bar chart", both, re.I):
            spec = {"kind": "bars", "double": bool(re.search(r"double|two sets", both, re.I))}
        elif re.search(r"\b(hcf|lcm)\b|common factor|common multiple|prime factor", both, re.I):
            spec = _factors(topic, t, question)
        elif re.search(r"central|statistic|data handling|\b(median|arithmetic mean)\b", both, re.I) or (
                re.search(r"\b(mean|average|mode|range)\b", t, re.I) and re.search(r"data|observation|numbers|values", t, re.I) and not re.search(r"integer|equation", ctx, re.I)):
            spec = _stats(topic, t, question)
        elif re.search(r"decimal", f"{ctx} {t}", re.I) or re.search(r"beyond the point", chapter, re.I):
            spec = _decimals(topic, t, question)
        elif re.search(r"equation|transpos|unknown|variable", f"{ctx} {t}", re.I):
            spec = _equation(topic, spoken.replace("−", "-").replace("–", "-"), question.replace("−", "-").replace("–", "-"))
        elif re.search(r"integer|number line", f"{ctx} {t}", re.I):
            spec = _integers(topic, t, question)
    except (ValueError, ZeroDivisionError, KeyError, IndexError, TypeError, StopIteration):
        return None
    return {**spec, "op": "diagram"} if spec else None
