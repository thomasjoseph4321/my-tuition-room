import time
import uuid

from fastapi.testclient import TestClient
from PIL import Image, ImageDraw, ImageFont

from tuition import db, ocr, qdrant_store, textbook
from tuition.chunker import chunk_section
from tuition.main import app
from tuition.security import hash_pin


def _wait(client, job, headers):
    for _ in range(300):
        job = client.get(f"/api/parent/import/{job['job_id']}", headers=headers).json()
        if job["state"] != "running":
            return job
        time.sleep(0.2)
    raise AssertionError("import timed out")


def _headers():
    db.migrate()
    db.set_setting("parent_pin_hash", hash_pin("4321"))
    return {"X-Parent-Pin": "4321"}


def test_import_errors_and_notes():
    h = _headers()
    with TestClient(app) as client:
        form = {"subject_id": "1001", "book_title": "B", "chapter_title": "C", "pasted_text": f"Plants make food {uuid.uuid4()}."}
        res = client.post("/api/parent/import", data=form, headers=h)
        assert res.status_code == 400 and "subject" in res.json()["detail"]
        form["subject_id"] = "Mathematics"
        job = _wait(client, client.post("/api/parent/import", data=form, headers=h).json(), h)
        assert job["state"] == "done", job
        assert job["result"]["chapters"][0]["sections"]
        bad = client.post("/api/parent/import", data={"subject_id": "math", "book_title": "B"},
                          files={"file": ("x.pdf", b"not a pdf")}, headers=h).json()
        assert _wait(client, bad, h)["state"] == "error"


def test_scanned_pdf_is_read(tmp_path):
    if not ocr.available():
        return
    img = Image.new("RGB", (1240, 900), "white")
    draw = ImageDraw.Draw(img)
    font = ImageFont.load_default(size=40)
    for i in range(6):
        draw.text((80, 80 + i * 80), f"Two figures are congruent line {i} {uuid.uuid4().hex[:6]}", fill="black", font=font)
    pdf = tmp_path / "scan.pdf"
    img.save(pdf, "PDF", resolution=150)
    h = _headers()
    with TestClient(app) as client:
        form = {"subject_id": "math", "book_title": "B", "chapter_title": "Shapes"}
        job = client.post("/api/parent/import", data=form, files={"file": ("scan.pdf", pdf.read_bytes())}, headers=h).json()
        job = _wait(client, job, h)
        assert job["state"] == "done", job
        assert job["result"]["ocr_pages"] == 1
        assert "congruent" in job["result"]["chapters"][0]["sections"][0]["sample"]


def _book():
    titles = ["Geometric Twins", "Operations with Integers", "Finding Common Ground"]
    pages = ["CONTENTS\n1. Geometric Twins 2-8\n2. Operations with Integers 9-15\n3. Finding Common Ground 16-22"]
    for n, t in enumerate(titles, 1):
        pages.append(f"{t}\nAfter completing this chapter, you will be able to learn.")
        for k in range(6):
            body = "\n".join(f"the idea {n} {k} {j} explains how numbers behave in daily life." for j in range(12))
            pages.append((f"{n}.{k + 1} {['FIRST', 'SECOND'][k]} TOPIC HERE\n" if k < 2 else "") + body)
    pages.append("ANSWERS\n1. yes")
    return [{"page_number": i, "text": t, "flags": []} for i, t in enumerate(pages, 1)]


def test_detect_chapters_and_lessons():
    pages = _book()
    found = textbook.detect_chapters(pages)
    assert [(c["title"], c["page_start"], c["page_end"]) for c in found] == [
        ("Geometric Twins", 2, 8), ("Operations with Integers", 9, 15), ("Finding Common Ground", 16, 22)]
    assert textbook.split_lessons(pages[1:8], "Geometric Twins")[0]["heading"] == "First Topic Here"


def test_long_text_is_chunked_and_ids_are_uuids():
    section = {"id": "s", "heading": "H", "body": "\n".join(["word " * 10] * 300)}
    chunks = chunk_section(section, chapter_id="c", book_version="1", subject="math", grade="7", language="en", start_ordinal=1)
    assert len(chunks) > 3 and all(c["token_estimate"] <= 1000 for c in chunks)
    uuid.UUID(qdrant_store._point_id(chunks[0]["id"]))


def test_real_book_replaces_sample_chapters():
    from tuition import library, seed
    db.migrate()
    seed.seed_fixtures()
    with db.tx() as conn:
        conn.execute("INSERT INTO books(id, subject_id, title, edition, grade, language, created_at) VALUES ('b-real','science','Real','1','7','en','now')")
        conn.execute("INSERT INTO chapters(id, book_id, number, title, status) VALUES ('c-real','b-real',1,'Real','preview')")

    def titles(sid):
        return [c["book_title"] for s in library.list_subjects() if s["id"] == sid for c in s["chapters"]]

    try:
        assert "Fixture Science" in titles("science")
        with db.tx() as conn:
            conn.execute("UPDATE chapters SET status='ready' WHERE id='c-real'")
        assert titles("science") == ["Real"]
        assert "Fixture English" in titles("english")
    finally:
        with db.tx() as conn:
            conn.execute("DELETE FROM chapters WHERE id='c-real'")
            conn.execute("DELETE FROM books WHERE id='b-real'")
