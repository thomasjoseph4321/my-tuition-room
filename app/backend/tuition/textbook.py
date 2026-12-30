"""Clean up textbook pages and find their chapters and sections."""
from __future__ import annotations

import re
from difflib import SequenceMatcher
from typing import Any, Callable

SMALL = {"a", "an", "and", "as", "at", "by", "for", "from", "in", "of", "on", "or", "the", "to", "with", "into"}
ACRONYMS = {"HCF", "LCM", "SSS", "SAS", "ASA", "AAS", "RHS", "LHS", "DNA", "RNA", "UN", "UNO", "IT", "AI", "CPU", "HTML", "ATM", "GDP", "GST", "II", "III", "IV", "VI", "VII", "VIII"}

OPENER_RE = re.compile(
    r"learning (outcomes|objectives)|after (completing|studying|reading|going through) this (chapter|unit|lesson)|"
    r"in this (chapter|unit|lesson),? (you|we|students) (will|shall|are going)|chapter at a glance",
    re.I,
)
CHAPTER_RE = re.compile(r"^\W{0,3}(?:chapter|unit|lesson)\s*[-:.]?\s*(\d{1,2})\b[\s.:\-–—]*(.*)$", re.I)
NUMBERED_RE = re.compile(r"(?:^|(?<=[\s|)\]]))(\d{1,2})\s?\.\s?(\d{1,2})(?:\.\d{1,2})?\.?\s+([A-Z][^=+<>×÷]{2,90})$")
ANSWERS_RE = re.compile(r"^\W{0,3}(answers?( key)?( to (selected )?(questions|exercises))?|answer key|hints and solutions|solutions)\W{0,3}$", re.I)
PRACTICE_RE = re.compile(
    r"choose the correct|tick the correct|fill in the blanks|answer the following|review exercise|revision exercise|"
    r"mental maths|worksheet|^\W{0,3}(exercises?|let us (practise|practice)|figure it out|test yourself|check your progress)\b",
    re.I,
)
TEACH_RE = re.compile(r"^\W{0,3}(exa\w{0,2}[a-z.]{0,3}e|so[a-z.]{1,4}[io]{1,2}n)\s*\d{0,2}\s*[:.]", re.I)
REVIEW_RE = re.compile(r"review exercise|revision exercise|chapter (review|test|exercise)|mental maths|miscellaneous exercise|test yourself", re.I)
UNIT_RE = re.compile(r"^(cm|mm|km|m|kg|g|mg|ml|l|litres?|liters?|tonnes?|hours?|hrs?|minutes?|min|seconds?|sec|years?|times|x|by|is|and|or|to|of|in|per|rupees|rs|marks|units?|degrees?)\b", re.I)

LESSON_WORDS = 450
MAX_LESSONS = 16


def _words(text: str) -> int:
    return len(text.split())


def nice_title(text: str) -> str:
    text = re.sub(r"\s+", " ", text).strip(" |:;,.-–—_*'\"“”‘’")
    letters = [c for c in text if c.isalpha()]
    if letters and sum(c.isupper() for c in letters) / len(letters) > 0.8:
        out = []
        for i, w in enumerate(text.split()):
            core = re.sub(r"[^A-Z]", "", w)
            if core in ACRONYMS and core != "IT":
                out.append(w)
            elif i and w.lower() in SMALL:
                out.append(w.lower())
            else:
                out.append(re.sub(r"[A-Za-z]+", lambda m: m.group(0).capitalize(), w))
        text = " ".join(out)
    return text[:120]


def _is_noise(line: str) -> bool:
    compact = re.sub(r"\s", "", line)
    if not compact:
        return True
    if any("\u0900" <= c <= "\u0d7f" for c in compact):
        return False
    alnum = sum(c.isalnum() for c in compact)
    if alnum == 0:
        return True
    tokens = line.split()
    real = [t for t in tokens if re.fullmatch(r"\W*[A-Za-z]{3,}\W*", t) and re.search(r"[aeiouyAEIOUY]", t)]
    if len(tokens) >= 6 and len(real) / len(tokens) < 0.3 and sum(c.isdigit() for c in compact) < 3:
        return True
    if not real and not re.search(r"\d", compact) and len(compact) <= 8:
        # Keep short maths such as "AB = CD" or "x + y".
        return not re.search(r"[=+<>]", compact)
    return False


def clean_ocr(text: str) -> str:
    lines = []
    for raw in text.splitlines():
        line = re.sub(r"(?:[\s]*[—–\-~_=]{1,}){4,}", " ", raw)
        line = re.sub(r"^[\s|\\_]+|[\s|\\_]+$", "", line)
        line = re.sub(r"\s+", " ", line)
        line = re.sub(r"^(?:[\[(][J1I]?|[fC]J|oO)\s+(?=[a-z])", "", line)
        line = re.sub(r"\b[Ee][xX][aA][mM][a-zA-Z.]{1,3}[eE]\b(?=\s*[\d:])", "Example", line)
        line = re.sub(r"\b[Ss][oO][a-zA-Z.]{1,5}[oO][nN]\b(?=\s*:)", "Solution", line)
        line = re.sub(r"\bSotion\b(?=\s*:)", "Solution", line)
        if line and not _is_noise(line):
            lines.append(line)
    return "\n".join(lines)


def fix_geometry(text: str) -> str:
    """Tesseract reads the angle and triangle signs as Z and A."""
    low = text.lower()
    if low.count("angle") < 8:
        return text
    if len(re.findall(r"\bZ[A-Z]{1,3}\b", text)) >= 5:
        text = re.sub(r"\bZ([A-Y][A-Z]{0,2})\b", r"angle \1", text)
        text = re.sub(r"\b(angles?)\s+angle\s", r"\1 ", text, flags=re.I)
    if low.count("triangle") >= 8 and len(re.findall(r"\bA[A-Z]{3}\b", text)) >= 5:
        text = re.sub(r"(?<!square )(?<!rectangle )(?<!quadrilateral )(?<!parallelogram )(?<!rhombus )(?<!trapezium )\bA([A-Z]{3})\b", r"triangle \1", text)
        text = re.sub(r"\b(triangles?)\s+triangle\s", r"\1 ", text, flags=re.I)
    return text


def _fingerprint(text: str) -> set[str]:
    words = re.findall(r"\w+", text.lower())
    return {" ".join(words[i:i + 4]) for i in range(len(words) - 3)}


def prepare(pages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Clean OCR text and drop pages that were scanned twice."""
    out: list[dict[str, Any]] = []
    prev: set[str] = set()
    for page in pages:
        page = dict(page)
        if "ocr" in page.get("flags", []):
            page["text"] = clean_ocr(page["text"])
        fp = _fingerprint(page["text"])
        if len(fp) > 40 and prev and len(fp & prev) / min(len(fp), len(prev)) > 0.6:
            continue
        if fp:
            prev = fp
        out.append(page)
    return out


def numbered_heading(line: str) -> tuple[int, int, str] | None:
    m = NUMBERED_RE.search(line)
    if not m:
        return None
    major, minor, title = int(m.group(1)), int(m.group(2)), m.group(3).strip()
    prefix = line[: m.start()].strip()
    letters = [c for c in title if c.isalpha()]
    if major == 0 or minor == 0 or len(letters) < 4:
        return None
    upper = sum(c.isupper() for c in letters) / len(letters)
    if prefix and (len(prefix) > 25 or upper < 0.8):
        return None
    if UNIT_RE.match(title) and not title.lower().startswith(("in ", "to ", "of ")):
        # "1.2 Units and Measurement" is a heading; "4.5 cm" is not.
        if upper < 0.8 and len(title.split()) < 3 or len(title.split()) < 2:
            return None
    if re.search(r"\d{2,}|\d\.\d", title) or title.endswith((",", ";")):
        return None
    words = title.split()
    if upper < 0.8:
        if len(words) > 10 or title.endswith("."):
            return None
        big = [w for w in words if w.lower() not in SMALL and w[0].isalpha()]
        if not big or sum(w[0].isupper() for w in big) / len(big) < 0.6:
            return None
    else:
        title = re.sub(r"(\s+[^A-Z\s()]{1,3})+$", "", title)
    return major, minor, title


def _is_contents(text: str) -> bool:
    head = "\n".join(text.splitlines()[:6])
    if re.search(r"^\W*(table of )?contents\W*$", head, re.I | re.M):
        return True
    ranges = re.findall(r"\b\d{1,3}\s*[-–—]\s*\d{1,3}\s*$", text, re.M)
    return len(ranges) >= 2 and _words(text) < 400


def _contents_titles(text: str) -> list[str]:
    titles = []
    for line in text.splitlines():
        line = re.sub(r"[\s.…]*\d{1,3}(\s*[-–—to]+\s*\d{1,3})?\s*$", "", line).strip()
        line = re.sub(r"^\W*(?:(?:chapter|unit|lesson)\s*)?\d{1,2}[.):\s-]*", "", line, flags=re.I).strip(" .|")
        if len(line) < 4 or not line[0].isupper() or len(line.split()) > 12:
            continue
        if re.search(r"contents|page|s\.? ?no|preface|foreword|answers?|index|glossary|syllabus|acknowledg|^lesson$|^chapter$|^unit$", line, re.I):
            continue
        titles.append(nice_title(line))
    return titles


def _norm(text: str) -> str:
    return " ".join(re.findall(r"[a-z]+", text.lower()))


def _similar(a: str, b: str) -> float:
    return SequenceMatcher(None, _norm(a), _norm(b)).ratio()


def _opener_title(text: str) -> str:
    """Guess a title from the lines above the opening marker."""
    m = OPENER_RE.search(text)
    head = text[: m.start()] if m else "\n".join(text.splitlines()[:3])
    lines = [l.strip() for l in head.splitlines() if l.strip()]
    picked: list[str] = []
    for line in reversed(lines):
        line = re.sub(r"^\W*(?:(?:chapter|unit|lesson)\s*)?\d{0,2}[.):\s-]*", "", line, flags=re.I).strip(" |\"“”")
        words = line.split()
        big = [w for w in words if w.lower() not in SMALL]
        if len(line) < 4 or len(words) > 10 or not big or not all(w[0].isupper() for w in big) or re.search(r"[\d=]", line):
            if picked:
                break
            continue
        picked.insert(0, line)
        if len(picked) == 2:
            break
    return nice_title(" ".join(picked))


def _is_opener(text: str) -> bool:
    return bool(OPENER_RE.search(text[:900]))


def detect_chapters(
    pages: list[dict[str, Any]],
    name_chapters: Callable[[list[str], list[dict[str, Any]]], list[str]] | None = None,
) -> list[dict[str, Any]]:
    """Find chapter boundaries in a whole book. Returns [] when unsure."""
    if len(pages) < 12:
        return []
    toc: list[str] = []
    start_idx = 0
    for i, page in enumerate(pages[:15]):
        if _is_contents(page["text"]):
            toc += _contents_titles(page["text"])
            start_idx = i + 1

    end_idx = len(pages)
    named: dict[int, str] = {}
    for i in range(len(pages) // 2, len(pages)):
        if any(ANSWERS_RE.match(l.strip()) for l in pages[i]["text"].splitlines()[:4]):
            end_idx = i
            for page in pages[i:]:
                for line in page["text"].splitlines():
                    m = CHAPTER_RE.match(line.strip())
                    if m and len(m.group(2).strip()) > 3:
                        named.setdefault(int(m.group(1)), nice_title(m.group(2)))
            break

    body = pages[start_idx:end_idx]
    starts = _starts_from_numbering(body) or _starts_from_markers(body)
    if len(starts) < 2:
        return []

    chapters = []
    for k, (idx, number) in enumerate(starts):
        stop = starts[k + 1][0] if k + 1 < len(starts) else len(body)
        chunk = body[idx:stop]
        heads = [h[2] for p in chunk for l in p["text"].splitlines() if (h := numbered_heading(l.strip())) and h[0] == number]
        guess = named.get(number) or _opener_title(chunk[0]["text"])
        chapters.append({
            "number": number,
            "title": guess,
            "page_start": chunk[0]["page_number"],
            "page_end": chunk[-1]["page_number"],
            "_heads": [nice_title(h) for h in heads[:5]],
            "_text": " ".join(p["text"] for p in chunk[:2])[:700],
            "_known": number in named,
        })

    _apply_toc(chapters, toc)
    missing = [c for c in chapters if not c["title"]]
    if missing and name_chapters:
        try:
            names = name_chapters(toc, [{"number": c["number"], "title": c["title"], "headings": c["_heads"], "text": c["_text"]} for c in chapters])
            if len(names) == len(chapters):
                for c, n in zip(chapters, names):
                    if not c["title"] and n.strip():
                        c["title"] = nice_title(n)
        except Exception:
            pass
    for c in chapters:
        if not c["title"]:
            c["title"] = c["_heads"][0] if c["_heads"] else f"Chapter {c['number']}"
        for key in ("_heads", "_text", "_known"):
            c.pop(key)
    return chapters


def _apply_toc(chapters: list[dict[str, Any]], toc: list[str]) -> None:
    if not toc:
        return
    # Align by the titles already known, then fill the gaps in order.
    offsets: dict[int, int] = {}
    for k, c in enumerate(chapters):
        if not c["title"]:
            continue
        score, j = max((_similar(c["title"], t), j) for j, t in enumerate(toc))
        if score > 0.75:
            offsets[j - k] = offsets.get(j - k, 0) + 1
    if offsets:
        off = max(offsets, key=lambda o: offsets[o])
    elif len(toc) == len(chapters):
        off = 0
    else:
        return
    for k, c in enumerate(chapters):
        j = k + off
        if 0 <= j < len(toc) and not c["_known"]:
            if not c["title"] or _similar(c["title"], toc[j]) > 0.6 or offsets.get(off, 0) >= 2:
                c["title"] = toc[j]


def _starts_from_numbering(body: list[dict[str, Any]]) -> list[tuple[int, int]]:
    hits: list[tuple[int, int, int]] = []
    for i, page in enumerate(body):
        for line in page["text"].splitlines():
            h = numbered_heading(line.strip())
            if h:
                hits.append((i, h[0], h[1]))
    if len(hits) < 4:
        return []
    first: dict[int, int] = {}
    count: dict[int, int] = {}
    for i, major, _ in hits:
        first.setdefault(major, i)
        count[major] = count.get(major, 0) + 1
    # Longest chain of consecutive chapter numbers in page order.
    best: list[int] = []
    for s in sorted(first):
        chain = [s]
        while chain[-1] + 1 in first and first[chain[-1] + 1] > first[chain[-1]]:
            chain.append(chain[-1] + 1)
        if sum(count[c] for c in chain) > sum(count[c] for c in best):
            best = chain
    if len(best) < 2 or sum(count[c] for c in best) < 0.7 * len(hits):
        return []
    starts: list[tuple[int, int]] = []
    for n, major in enumerate(best):
        idx = first[major]
        floor = starts[-1][0] + 1 if starts else 0
        for back in range(0, 3):
            j = idx - back
            if j < floor:
                break
            if _is_opener(body[j]["text"]) or any(
                (m := CHAPTER_RE.match(l.strip())) and int(m.group(1)) == major for l in body[j]["text"].splitlines()[:8]
            ):
                idx = j
                break
        else:
            if n == 0 and idx <= 3:
                idx = 0
        starts.append((idx, major))
    return starts


def _starts_from_markers(body: list[dict[str, Any]]) -> list[tuple[int, int]]:
    starts: list[tuple[int, int]] = []
    for i, page in enumerate(body):
        for line in page["text"].splitlines()[:8]:
            m = CHAPTER_RE.match(line.strip())
            if m:
                num = int(m.group(1))
                if not starts or (num == starts[-1][1] + 1 and i - starts[-1][0] >= 3):
                    starts.append((i, num))
                break
    if len(starts) >= 2:
        return starts
    starts = []
    for i, page in enumerate(body):
        if _is_opener(page["text"]) and (not starts or i - starts[-1][0] >= 4):
            starts.append((i, len(starts) + 1))
    return starts if len(starts) >= 2 else []


def _subheading(line: str, following: str) -> bool:
    words = line.split()
    if not 2 <= len(words) <= 9 or not line[0].isupper() or re.search(r"[\d=?:,;.!|]", line):
        return False
    if PRACTICE_RE.search(line) or re.search(r"example|solution|think and answer|guidelines|figure|thinking|assertion|activity|connect|summary|concept map|let us|warm up|do you know|remember", line, re.I):
        return False
    if len(words[-1]) <= 2 and words[-1].isupper() or (words[0].isupper() and len(words[0]) <= 3 and not line.isupper()):
        return False
    big = [w for w in words if w.lower() not in SMALL]
    if len(big) < 2 or not all(re.fullmatch(r"\(?[A-Z][a-zA-Z'’()-]*\)?", w) for w in big):
        return False
    return len(following.split()) >= 8


def _practice_heavy(text: str) -> bool:
    if TEACH_RE.search(text) or re.search(r"\b(example|solution)\s*\d*\s*:", text, re.I):
        return False
    options = len(re.findall(r"\([a-d]\)", text))
    questions = text.count("?") + len(re.findall(r"^\W{0,3}\d{1,2}[.,)]\s", text, re.M))
    return bool(PRACTICE_RE.search(text[:300])) or options >= 6 or questions >= 8


def split_lessons(pages: list[dict[str, Any]], title: str, number: int | None = None) -> list[dict[str, Any]]:
    """Split a textbook chapter into lesson-sized sections."""
    lines: list[tuple[int, str]] = [(p["page_number"], l.strip()) for p in pages for l in p["text"].splitlines() if l.strip()]
    if not lines:
        return []
    majors: dict[int, int] = {}
    for _, l in lines:
        if h := numbered_heading(l):
            majors[h[0]] = majors.get(h[0], 0) + 1
    major = max(majors, key=lambda m: majors[m]) if majors else None
    use_numbers = major is not None and majors[major] >= 2

    groups: list[dict[str, Any]] = [{"heading": title, "lines": [], "intro": True}]
    seen: set[str] = set()
    i = 0
    while i < len(lines):
        pg, l = lines[i]
        nxt = lines[i + 1][1] if i + 1 < len(lines) else ""
        heading = None
        h = numbered_heading(l) if use_numbers else None
        if h and h[0] == major:
            heading = h[2]
            if heading.isupper() and nxt.isupper() and 1 <= len(nxt.split()) <= 6 and not numbered_heading(nxt) and len(nxt) > 3:
                heading += " " + nxt
                i += 1
        elif use_numbers and REVIEW_RE.search(l[:60]):
            groups.append({"heading": f"{title} review", "lines": [(pg, l)], "intro": False, "review": True})
            i += 1
            continue
        elif groups[-1].get("review"):
            pass
        elif _subheading(l, nxt) and (not use_numbers or _words(" ".join(x for _, x in groups[-1]["lines"])) > LESSON_WORDS):
            heading = l
        if heading and _norm(heading) not in seen:
            seen.add(_norm(heading))
            groups.append({"heading": nice_title(heading), "lines": [], "intro": False})
        else:
            groups[-1]["lines"].append((pg, l))
        i += 1

    # Fold a short opening page into the first real section.
    if len(groups) > 1 and _words(" ".join(x for _, x in groups[0]["lines"])) < 250:
        intro = groups.pop(0)
        groups[0]["lines"] = intro["lines"] + groups[0]["lines"]

    merged: list[dict[str, Any]] = []
    for g in groups:
        if not g["lines"]:
            continue
        size = sum(_words(x) for _, x in g["lines"])
        if merged and g.get("review") and merged[-1].get("review"):
            merged[-1]["lines"] += g["lines"]
        elif merged and (size < 60 or sum(_words(x) for _, x in merged[-1]["lines"]) < 60):
            if sum(_words(x) for _, x in merged[-1]["lines"]) < 60 and not use_numbers:
                merged[-1]["heading"] = g["heading"]
            merged[-1]["lines"] += g["lines"]
        else:
            merged.append(g)

    total = sum(_words(x) for _, x in lines)
    target = max(LESSON_WORDS, total // (MAX_LESSONS * 2))
    lessons: list[dict[str, Any]] = []
    for g in merged:
        size = sum(_words(x) for _, x in g["lines"])
        parts = max(1, round(size / target))
        per = size / parts
        buckets: list[list[tuple[int, str]]] = [[]]
        acc = 0
        for pg, l in g["lines"]:
            if acc >= per and len(buckets) < parts and (re.search(r"[.:?!)]$", buckets[-1][-1][1]) or acc > per * 1.2):
                buckets.append([])
                acc = 0
            buckets[-1].append((pg, l))
            acc += _words(l)
        texts = ["\n".join(x for _, x in b) for b in buckets]
        teach = [not _practice_heavy(t) for t in texts]
        if g.get("review"):
            teach = [False] * len(texts)
        elif not any(teach):
            teach[0] = True
        n_teach = sum(teach)
        k = 0
        for b, t, keep in zip(buckets, texts, teach):
            if keep:
                k += 1
                head = g["heading"] if n_teach == 1 else f"{g['heading']} (part {k})"
            else:
                head = g["heading"] if g.get("review") else f"{g['heading']}: practice"
            lessons.append({"heading": head, "body": t, "page_start": b[0][0], "page_end": b[-1][0], "practice": not keep})

    if lessons and all(s["practice"] for s in lessons):
        lessons[0]["practice"] = False
    # Keep the plan to a sensible length by merging neighbours.
    while sum(not s["practice"] for s in lessons) > MAX_LESSONS:
        idx = [j for j, s in enumerate(lessons) if not s["practice"]]
        j = min(range(len(idx) - 1), key=lambda q: _words(lessons[idx[q]]["body"]) + _words(lessons[idx[q + 1]]["body"]))
        a, b = lessons[idx[j]], lessons[idx[j + 1]]
        a["body"] += "\n" + b["body"]
        a["page_end"] = b["page_end"]
        lessons.pop(idx[j + 1])
    return lessons
