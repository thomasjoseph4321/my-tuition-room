"""Show the original pages of an imported PDF book."""
from __future__ import annotations

import re
import subprocess
import threading
import uuid
from pathlib import Path
from typing import Any

from . import db
from .config import BOOKS_DIR, PAGES_DIR

_render_lock = threading.Lock()
_known: dict[str, tuple[Path, list[int]] | None] = {}


def _source(chapter_id: str) -> tuple[Path, list[int]] | None:
    if chapter_id in _known:
        return _known[chapter_id]
    with db.tx() as conn:
        row = conn.execute("SELECT b.source_path FROM chapters c JOIN books b ON b.id = c.book_id WHERE c.id = ?", (chapter_id,)).fetchone()
        pages = [r[0] for r in conn.execute("SELECT DISTINCT page_number FROM pages WHERE chapter_id = ? ORDER BY page_number", (chapter_id,))]
    found = None
    if row and row[0] and pages and str(row[0]).lower().endswith(".pdf"):
        # Look only inside the books folder, whatever path was recorded.
        path = BOOKS_DIR / Path(row[0]).name
        if path.is_file():
            found = (path, pages)
            _known[chapter_id] = found
    return found


def page_list(chapter_id: str) -> list[int]:
    src = _source(chapter_id)
    return src[1] if src else []


def best_page(chapter_id: str, start: int | None, end: int | None, words: set[str]) -> int | None:
    """The page of this lesson that best matches what the teacher said."""
    pages = page_list(chapter_id)
    if not pages:
        return None
    if start is None:
        return pages[0]
    span = [p for p in pages if start <= p <= (end or start)] or [min(pages, key=lambda p: abs(p - start))]
    if len(span) == 1 or not words:
        return span[0]
    with db.tx() as conn:
        rows = conn.execute("SELECT page_number, text FROM pages WHERE chapter_id = ? AND page_number BETWEEN ? AND ? ORDER BY page_number",
                            (chapter_id, span[0], span[-1])).fetchall()
    best, top = span[0], -1.0
    for number, text in rows:
        low = (text or "").lower()
        have = set(re.findall(r"[a-z]{3,}", low))
        score = sum(1 for w in words if w in have or (len(w) > 4 and w in low))
        if score > top + 1:  # Prefer the opening page unless a later one clearly fits better.
            best, top = number, score
    return best


def render(chapter_id: str, number: int) -> Path:
    src = _source(chapter_id)
    if not src or number not in src[1]:
        raise KeyError(number)
    folder = PAGES_DIR / Path(chapter_id).name
    out = folder / f"{number}.jpg"
    if out.is_file():
        return out
    with _render_lock:
        if out.is_file():
            return out
        folder.mkdir(parents=True, exist_ok=True)
        tmp = folder / f"tmp-{uuid.uuid4().hex}"
        try:
            subprocess.run(["pdftoppm", "-r", "130", "-jpeg", "-jpegopt", "quality=80", "-singlefile",
                            "-f", str(number), "-l", str(number), str(src[0]), str(tmp)],
                           capture_output=True, timeout=60, check=True)
            Path(f"{tmp}.jpg").replace(out)
        finally:
            Path(f"{tmp}.jpg").unlink(missing_ok=True)
    return out


def info(chapter_id: str, start: int | None, end: int | None, words: set[str]) -> dict[str, Any] | None:
    pages = page_list(chapter_id)
    if not pages:
        return None
    return {"chapterId": chapter_id, "page": best_page(chapter_id, start, end, words), "pages": pages}
