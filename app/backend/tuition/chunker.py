from __future__ import annotations

import hashlib
import re
from typing import Any

CHUNKER_VERSION = "chunker-1"
TARGET_MIN = 350
TARGET_MAX = 600
OVERLAP = 70


def estimate_tokens(text: str) -> int:
    return max(1, len(re.findall(r"\S+", text)))


def _split_paragraphs(text: str) -> list[str]:
    parts: list[str] = []
    for part in (p.strip() for p in re.split(r"\n\s*\n", text)):
        if not part:
            continue
        if estimate_tokens(part) <= TARGET_MAX:
            parts.append(part)
            continue
        # Long runs of lines without blank lines between them.
        buf: list[str] = []
        size = 0
        for line in part.splitlines():
            words = line.split()
            for i in range(0, max(1, len(words)), TARGET_MIN):
                piece = words[i:i + TARGET_MIN]
                if buf and size + len(piece) > TARGET_MIN:
                    parts.append("\n".join(buf))
                    buf, size = [], 0
                buf.append(line if len(words) <= TARGET_MIN else " ".join(piece))
                size += len(piece)
        if buf:
            parts.append("\n".join(buf))
    return parts or [text.strip()]


def chunk_section(
    section: dict[str, Any],
    *,
    chapter_id: str,
    book_version: str,
    subject: str,
    grade: str,
    language: str,
    start_ordinal: int,
) -> list[dict[str, Any]]:
    paragraphs = _split_paragraphs(section["body"])
    chunks: list[dict[str, Any]] = []
    buf: list[str] = []
    tokens = 0
    ordinal = start_ordinal

    def flush(keep_overlap: bool) -> None:
        nonlocal buf, tokens, ordinal
        if not buf:
            return
        text = "\n\n".join(buf).strip()
        digest = hashlib.sha256(text.encode("utf-8")).hexdigest()
        chunk_id = hashlib.sha256(f"{chapter_id}:{ordinal}:{digest}".encode()).hexdigest()[:24]
        chunks.append(
            {
                "id": chunk_id,
                "chapter_id": chapter_id,
                "section_id": section["id"],
                "ordinal": ordinal,
                "text": text,
                "page_start": section.get("page_start"),
                "page_end": section.get("page_end"),
                "heading": section.get("heading"),
                "language": language,
                "book_version": book_version,
                "subject": subject,
                "grade": grade,
                "access_scope": "student",
                "content_hash": digest,
                "token_estimate": estimate_tokens(text),
            }
        )
        ordinal += 1
        if keep_overlap and buf:
            overlap_words = text.split()[-OVERLAP:]
            buf = [" ".join(overlap_words)] if overlap_words else []
            tokens = estimate_tokens(buf[0]) if buf else 0
        else:
            buf = []
            tokens = 0

    for para in paragraphs:
        ptoks = estimate_tokens(para)
        if tokens + ptoks > TARGET_MAX and tokens >= TARGET_MIN:
            flush(True)
        buf.append(para)
        tokens += ptoks
        if tokens >= TARGET_MAX:
            flush(True)
    flush(False)
    return chunks
