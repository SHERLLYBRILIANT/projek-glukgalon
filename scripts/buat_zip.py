"""Kemas proyek menjadi glukgalon-bot.zip (tanpa .env, database, venv, cache).

    python scripts/buat_zip.py
Hasil: ../glukgalon-bot.zip (di luar folder proyek, agar tidak ikut ter-commit).
"""

import fnmatch
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
NAMA = "glukgalon-bot"
ABAIKAN_DIR = {".git", "venv", ".venv", "__pycache__", ".pytest_cache", ".idea", ".vscode", "logs"}
ABAIKAN_FILE = [".env", "*.db", "*.sqlite", "*.sqlite3", "*.db-journal", "*.zip", "*.log", "*.pyc", ".DS_Store"]


def dilewati(path: Path) -> bool:
    if any(p in ABAIKAN_DIR for p in path.relative_to(ROOT).parts[:-1]):
        return True
    return any(fnmatch.fnmatch(path.name, pola) for pola in ABAIKAN_FILE)


def main() -> None:
    tujuan = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT.parent / f"{NAMA}.zip"
    files = sorted(p for p in ROOT.rglob("*") if p.is_file() and not dilewati(p))
    with zipfile.ZipFile(tujuan, "w", zipfile.ZIP_DEFLATED) as z:
        for f in files:
            z.write(f, f"{NAMA}/{f.relative_to(ROOT).as_posix()}")
    print(f"✅ {tujuan} ({len(files)} file)")
    for f in files:
        print("  ", f.relative_to(ROOT).as_posix())


if __name__ == "__main__":
    main()
