"""Konfigurasi pytest: pakai database sementara & nomor pemilik contoh.

Tes ini TIDAK memanggil Gemini maupun Fonnte (pakai ekstraktor palsu),
jadi bisa dijalankan offline tanpa API key.
"""

import os
import sys
import tempfile
from pathlib import Path

_TMP = Path(tempfile.mkdtemp(prefix="glukgalon-test-"))
os.environ["DB_PATH"] = str(_TMP / "test.db")
os.environ["OWNER_WA_NUMBER"] = "081234567890"
os.environ["OWNER_NAME"] = "Bu Laras"
os.environ["WARUNG_NAME"] = "Warung Laras"
os.environ["FONNTE_DRY_RUN"] = "true"
os.environ["GEMINI_API_KEY"] = ""

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
