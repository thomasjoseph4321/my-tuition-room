from __future__ import annotations

import shutil
import zipfile
from pathlib import Path

from .config import DATA_DIR
from .db import utcnow


def export_backup(dest_dir: Path) -> Path:
    dest_dir.mkdir(parents=True, exist_ok=True)
    stamp = utcnow().replace(":", "").replace("-", "")[:15]
    archive = dest_dir / f"tuition-backup-{stamp}.zip"
    with zipfile.ZipFile(archive, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for path in DATA_DIR.rglob("*"):
            if path.is_file() and path.relative_to(DATA_DIR).parts[0] != "secrets" and "ocr-" not in str(path) and not (path.suffix == ".jpg" and "pages" in path.parts):
                zf.write(path, path.relative_to(DATA_DIR))
    return archive


def restore_backup(archive: Path, confirm: str) -> None:
    if confirm != "RESTORE":
        raise ValueError("Restore requires confirm=RESTORE")
    tmp = DATA_DIR / "_restore_tmp"
    if tmp.exists():
        shutil.rmtree(tmp)
    tmp.mkdir(parents=True)
    with zipfile.ZipFile(archive) as zf:
        zf.extractall(tmp)
    for item in tmp.iterdir():
        if item.name == "secrets":
            continue
        target = DATA_DIR / item.name
        if target.exists():
            if target.is_dir():
                shutil.rmtree(target)
            else:
                target.unlink()
        shutil.move(str(item), str(target))
    shutil.rmtree(tmp, ignore_errors=True)
