"""Konfigurasi aplikasi dari file .env."""

from __future__ import annotations

import os
import re
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")


def normalisasi_nomor(nomor: str | None) -> str:
    """Samakan format nomor WA ke 62xxxxxxxx (tanpa +, spasi, strip).

    "0812-3456-789" -> "628123456789", "+62 812..." -> "62812...".
    Juga membuang akhiran WhatsApp seperti "@s.whatsapp.net".
    """
    if not nomor:
        return ""
    nomor = str(nomor).split("@")[0]
    angka = re.sub(r"\D", "", nomor)
    if angka.startswith("0"):
        angka = "62" + angka[1:]
    elif angka.startswith("8"):
        angka = "62" + angka
    return angka


def _bool(nama: str, default: bool) -> bool:
    nilai = os.getenv(nama)
    if nilai is None or nilai.strip() == "":
        return default
    return nilai.strip().lower() in ("1", "true", "ya", "yes", "on")


def _int(nama: str, default: int) -> int:
    try:
        return int(os.getenv(nama, "").strip() or default)
    except ValueError:
        return default


@dataclass(frozen=True)
class Settings:
    gemini_api_key: str
    gemini_model: str
    gemini_fallback_model: str
    gemini_timeout_detik: int
    fonnte_token: str
    fonnte_dry_run: bool
    owner_wa_number: str
    owner_name: str
    warung_name: str
    db_path: Path
    timezone: str
    interval_pengingat_menit: int
    jam_buka: int
    jam_tutup: int
    webhook_secret: str
    simulasi_aktif: bool


def load_settings() -> Settings:
    db = os.getenv("DB_PATH", "glukgalon.db").strip() or "glukgalon.db"
    db_path = Path(db)
    if not db_path.is_absolute():
        db_path = BASE_DIR / db_path
    return Settings(
        gemini_api_key=os.getenv("GEMINI_API_KEY", "").strip(),
        gemini_model=os.getenv("GEMINI_MODEL", "gemini-3.8-flash").strip(),
        gemini_fallback_model=os.getenv("GEMINI_FALLBACK_MODEL", "gemini-3.5-flash-lite").strip(),
        gemini_timeout_detik=_int("GEMINI_TIMEOUT_DETIK", 25),
        fonnte_token=os.getenv("FONNTE_TOKEN", "").strip(),
        fonnte_dry_run=_bool("FONNTE_DRY_RUN", False),
        owner_wa_number=normalisasi_nomor(os.getenv("OWNER_WA_NUMBER", "")),
        owner_name=os.getenv("OWNER_NAME", "Bu Laras").strip(),
        warung_name=os.getenv("WARUNG_NAME", "Warung Laras").strip(),
        db_path=db_path,
        timezone=os.getenv("TIMEZONE", "Asia/Jakarta").strip(),
        interval_pengingat_menit=min(60, max(1, _int("INTERVAL_PENGINGAT_MENIT", 60))),
        jam_buka=_int("JAM_BUKA", 7),
        jam_tutup=_int("JAM_TUTUP", 21),
        webhook_secret=os.getenv("WEBHOOK_SECRET", "").strip(),
        simulasi_aktif=_bool("SIMULASI_AKTIF", True),
    )


settings = load_settings()
