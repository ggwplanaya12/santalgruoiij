from __future__ import annotations

import zipfile
from pathlib import Path


BASE_DIR = Path(__file__).resolve().parent
OUTPUT_ZIP = BASE_DIR.parent / "secret-santa-bot-deploy.zip"

EXCLUDE_DIRS = {".venv", "__pycache__", ".pytest_cache", "data", ".git", "tests"}
EXCLUDE_FILES = {".env", "pack_zip.py"}
EXCLUDE_SUFFIXES = {".bat", ".zip", ".pyc", ".pyo", ".db", ".db-wal", ".db-shm"}


def build_zip(output_path: Path = OUTPUT_ZIP) -> Path:
    with zipfile.ZipFile(output_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for path in sorted(BASE_DIR.rglob("*")):
            if path.is_dir():
                continue
            rel = path.relative_to(BASE_DIR)
            if any(part in EXCLUDE_DIRS for part in rel.parts):
                continue
            if rel.name in EXCLUDE_FILES or path.suffix.lower() in EXCLUDE_SUFFIXES:
                continue
            # Всегда пишем прямые слэши '/' для корректной распаковки на Linux-серверах
            zf.write(path, arcname=rel.as_posix())
    return output_path


if __name__ == "__main__":
    result = build_zip()
    print(f"Готово! Архив для загрузки на сервер создан: {result}")
