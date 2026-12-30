from __future__ import annotations

import hashlib
import re
from pathlib import Path
from typing import Any

from pypdf import PdfReader

HEADING_RE = re.compile(
    r"^(?:#{1,6}\s+.+|chapter\s+\d+[:.\s-]+.+|\d+(?:\.\d+)*\s+\S.{2,80}|[A-Z][A-Za-z0-9 ,'-]{3,60})$"
)


def file_hash(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for block in iter(lambda: fh.read(1024 * 64), b""):
            h.update(block)
    return h.hexdigest()


def _flags_for_text(text: str) -> list[str]:
    flags: list[str] = []
    if len(text.strip()) < 40:
        flags.append("unreadable")
    if re.search(r"[=+\-×÷/]\s*\d|\d\s*/\s*\d", text):
        flags.append("equations")
    if "|" in text and text.count("|") >= 4:
        flags.append("tables")
    if re.search(r"figure|diagram|see the picture", text, re.I):
        flags.append("diagrams")
    return flags


def parse_txt(path: Path) -> list[dict[str, Any]]:
    text = path.read_text(encoding="utf-8", errors="replace")
    return [{"page_number": 1, "text": text, "flags": _flags_for_text(text)}]


def parse_markdown(path: Path) -> list[dict[str, Any]]:
    return parse_txt(path)


def parse_docx(path: Path) -> list[dict[str, Any]]:
    from docx import Document

    doc = Document(str(path))
    text = "\n".join(p.text for p in doc.paragraphs)
    return [{"page_number": 1, "text": text, "flags": _flags_for_text(text)}]


def parse_pdf(path: Path) -> list[dict[str, Any]]:
    reader = PdfReader(str(path))
    pages: list[dict[str, Any]] = []
    for i, page in enumerate(reader.pages, start=1):
        text = page.extract_text() or ""
        flags = _flags_for_text(text)
        if len(text.strip()) < 40:
            flags.append("scan")
        pages.append({"page_number": i, "text": text, "flags": flags})
        if i >= 400:
            break
    return pages


def parse_file(path: Path) -> list[dict[str, Any]]:
    suffix = path.suffix.lower()
    if suffix == ".pdf":
        return parse_pdf(path)
    if suffix == ".docx":
        return parse_docx(path)
    if suffix in {".md", ".markdown"}:
        return parse_markdown(path)
    if suffix in {".txt", ".text"}:
        return parse_txt(path)
    raise ValueError(f"Unsupported file type: {suffix}")


def split_sections(pages: list[dict[str, Any]], chapter_title: str) -> list[dict[str, Any]]:
    sections: list[dict[str, Any]] = []
    current = {
        "heading": chapter_title,
        "lines": [],
        "page_start": pages[0]["page_number"] if pages else 1,
        "page_end": pages[0]["page_number"] if pages else 1,
    }
    for page in pages:
        for raw in page["text"].splitlines():
            line = raw.strip()
            if not line:
                continue
            heading = HEADING_RE.match(line)
            if heading:
                clean = re.sub(r"^#{1,6}\s+", "", line)[:120]
                if current["lines"]:
                    sections.append(
                        {
                            "heading": current["heading"],
                            "body": "\n".join(current["lines"]).strip(),
                            "page_start": current["page_start"],
                            "page_end": current["page_end"],
                        }
                    )
                    current = {
                        "heading": clean,
                        "lines": [],
                        "page_start": page["page_number"],
                        "page_end": page["page_number"],
                    }
                else:
                    current["heading"] = clean
                    current["page_start"] = page["page_number"]
            else:
                current["lines"].append(line)
                current["page_end"] = page["page_number"]
    if current["lines"] or not sections:
        sections.append(
            {
                "heading": current["heading"],
                "body": "\n".join(current["lines"]).strip(),
                "page_start": current["page_start"],
                "page_end": current["page_end"],
            }
        )
    return [s for s in sections if s["body"]]
