from pathlib import Path
from tuition.chunker import chunk_section
from tuition.parser import parse_file, split_sections

ROOT = Path(__file__).resolve().parents[2]


def test_integers_fixture_sections():
    pages = parse_file(ROOT / "fixtures" / "books" / "integers.md")
    sections = split_sections(pages, "Integers")
    assert len(sections) >= 3
    headings = " ".join(s["heading"] for s in sections).lower()
    assert "number" in headings or "adding" in headings


def test_chunk_ids_stable():
    section = {"id": "s1", "heading": "A", "body": "word " * 400, "page_start": 1, "page_end": 1}
    a = chunk_section(section, chapter_id="c1", book_version="1", subject="math", grade="7", language="en", start_ordinal=1)
    b = chunk_section(section, chapter_id="c1", book_version="1", subject="math", grade="7", language="en", start_ordinal=1)
    assert a[0]["id"] == b[0]["id"]
    assert a[0]["content_hash"] == b[0]["content_hash"]
