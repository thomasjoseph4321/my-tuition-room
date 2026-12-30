"""Read text from scanned PDF pages with the local Tesseract engine."""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any, Callable

from .config import DATA_DIR

LANGS = {"en": "eng", "hi": "hin+eng", "sa": "hin+eng", "ml": "mal+eng"}
WORKERS = int(os.environ.get("TUITION_OCR_WORKERS", "3"))
DPI = 250


def available() -> bool:
    return bool(shutil.which("tesseract") and shutil.which("pdftoppm"))


def _cache_path(digest: str, lang: str) -> Path:
    return DATA_DIR / "ocr-cache" / f"{digest}-{lang.replace('+', '_')}.json"


def load_cache(digest: str, language: str) -> dict[str, str]:
    path = _cache_path(digest, LANGS.get(language, "eng"))
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _save_cache(digest: str, lang: str, cache: dict[str, str]) -> None:
    path = _cache_path(digest, lang)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(cache, ensure_ascii=False), encoding="utf-8")
    tmp.replace(path)


def read_page(pdf: Path, number: int, lang: str) -> str:
    image = subprocess.run(
        ["pdftoppm", "-r", str(DPI), "-gray", "-f", str(number), "-l", str(number), str(pdf)],
        capture_output=True, timeout=120, check=True,
    ).stdout
    env = {**os.environ, "OMP_THREAD_LIMIT": "1"}
    out = subprocess.run(
        ["tesseract", "stdin", "stdout", "-l", lang],
        input=image, capture_output=True, timeout=180, check=True, env=env,
    ).stdout
    return out.decode("utf-8", errors="replace")


def fill_pages(
    pdf: Path,
    pages: list[dict[str, Any]],
    digest: str,
    language: str,
    progress: Callable[[int, int], None] | None = None,
) -> int:
    """Fill in text for scanned pages. Returns how many pages were read."""
    lang = LANGS.get(language, "eng")
    todo = [p for p in pages if "scan" in p.get("flags", [])]
    if not todo:
        return 0
    cache = load_cache(digest, language)
    lock = threading.Lock()
    done = 0

    def work(page: dict[str, Any]) -> None:
        nonlocal done
        key = str(page["page_number"])
        text = cache.get(key)
        if text is None:
            try:
                text = read_page(pdf, page["page_number"], lang)
            except (subprocess.SubprocessError, OSError):
                text = None
        with lock:
            if text is not None:
                cache[key] = text
                page["text"] = text
                page["flags"] = ["ocr"]
            done += 1
            if done % 10 == 0:
                _save_cache(digest, lang, cache)
            if progress:
                progress(done, len(todo))

    with ThreadPoolExecutor(max_workers=max(1, WORKERS)) as pool:
        list(pool.map(work, todo))
    _save_cache(digest, lang, cache)
    return sum(1 for p in todo if "ocr" in p["flags"])
