"""On-demand CPU OCR worker. Parent must opt in. Never run during class."""
from __future__ import annotations

import json
import os
from pathlib import Path

import pytesseract
from PIL import Image

DATA = Path(os.environ.get("OCR_DATA_DIR", "/data"))
INBOX = DATA / "ocr-inbox"
OUTBOX = DATA / "ocr-outbox"


def main() -> None:
    INBOX.mkdir(parents=True, exist_ok=True)
    OUTBOX.mkdir(parents=True, exist_ok=True)
    jobs = sorted(INBOX.glob("*.json"))
    if not jobs:
        print("No OCR jobs.")
        return
    for job_path in jobs:
        job = json.loads(job_path.read_text(encoding="utf-8"))
        image_path = Path(job["image"])
        lang = job.get("lang", "eng+hin+mal")
        text = pytesseract.image_to_string(Image.open(image_path), lang=lang)
        out = {"jobId": job.get("jobId"), "text": text, "engine": "tesseract-cpu"}
        (OUTBOX / f"{job_path.stem}.json").write_text(json.dumps(out, ensure_ascii=False), encoding="utf-8")
        job_path.unlink(missing_ok=True)
        print(f"OCR complete {job_path.name}")


if __name__ == "__main__":
    main()
