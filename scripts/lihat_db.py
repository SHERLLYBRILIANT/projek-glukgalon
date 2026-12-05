"""Cetak isi 3 tabel glukgalon.db di terminal (alternatif SQLite Viewer).

    python scripts/lihat_db.py
"""

import sqlite3
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from app.config import settings  # noqa: E402

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

if not settings.db_path.exists():
    sys.exit(f"Database belum ada: {settings.db_path}. Jalankan server sekali dulu.")

conn = sqlite3.connect(settings.db_path)
conn.row_factory = sqlite3.Row
for tabel in ("pemilik", "pesanan", "detail_pesanan"):
    rows = conn.execute(f"SELECT * FROM {tabel}").fetchall()
    print(f"\n=== {tabel} ({len(rows)} baris) ===")
    if not rows:
        continue
    kolom = rows[0].keys()
    lebar = {k: max(len(k), *(min(len(str(r[k])), 40) for r in rows)) for k in kolom}
    print(" | ".join(k.ljust(lebar[k]) for k in kolom))
    print("-+-".join("-" * lebar[k] for k in kolom))
    for r in rows:
        print(" | ".join(str(r[k])[:40].ljust(lebar[k]) for k in kolom))
