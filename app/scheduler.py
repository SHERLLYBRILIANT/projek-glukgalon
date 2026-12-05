"""Pengingat otomatis (APScheduler): 1 pesan gabungan per interval."""

from __future__ import annotations

import logging
import threading
from datetime import datetime
from zoneinfo import ZoneInfo

from apscheduler.schedulers.background import BackgroundScheduler

from . import database as db
from . import templates as tpl
from .config import settings
from .fonnte import kirim_pesan

log = logging.getLogger("glukgalon.scheduler")


def dalam_jam_buka(waktu: datetime | None = None) -> bool:
    """True jika sekarang di antara JAM_BUKA (inklusif) dan JAM_TUTUP (eksklusif).

    Mendukung jam lewat tengah malam, mis. JAM_BUKA=18 JAM_TUTUP=2.
    JAM_BUKA == JAM_TUTUP berarti aktif 24 jam.
    """
    waktu = waktu or datetime.now(ZoneInfo(settings.timezone))
    buka, tutup = settings.jam_buka, settings.jam_tutup
    if buka == tutup:
        return True
    if buka < tutup:
        return buka <= waktu.hour < tutup
    return waktu.hour >= buka or waktu.hour < tutup


def kirim_pengingat(paksa: bool = False, id_pemilik: int | None = None) -> list[str]:
    """Cek antrean pemilik (semua, atau satu jika id_pemilik diisi); kirim 1 pesan gabungan jika ada.

    Mengembalikan daftar teks pengingat yang dikirim (untuk simulasi/tes).
    """
    sekarang = datetime.now(ZoneInfo(settings.timezone))
    if not paksa and not dalam_jam_buka(sekarang):
        log.info("Di luar jam buka (%02d-%02d); pengingat dilewati.",
                 settings.jam_buka, settings.jam_tutup)
        return []
    terkirim = []
    for pemilik in db.semua_pemilik():
        if id_pemilik is not None and pemilik["id_pemilik"] != id_pemilik:
            continue
        antrean = db.antrean_belum_dikirim(pemilik["id_pemilik"])
        if not antrean:
            log.info("Antrean %s kosong; tidak kirim pengingat.", pemilik["nama_warung"])
            continue
        teks = tpl.pengingat(antrean, sekarang.strftime("%H:%M"))
        kirim_pesan(pemilik["no_wa"], teks)
        terkirim.append(teks)
    return terkirim


_sched: BackgroundScheduler | None = None
_lock = threading.Lock()


def _job_id(id_pemilik: int) -> str:
    return f"pengingat_pemilik_{id_pemilik}"


def _pasang_job(sched: BackgroundScheduler, id_pemilik: int, menit: int) -> None:
    sched.add_job(
        kirim_pengingat,
        "interval",
        minutes=menit,
        kwargs={"id_pemilik": id_pemilik},
        id=_job_id(id_pemilik),
        replace_existing=True,
        coalesce=True,          # kalau server sempat tidur, cukup kirim sekali
        max_instances=1,
        misfire_grace_time=300,
    )


def buat_scheduler() -> BackgroundScheduler:
    """Satu job pengingat per pemilik, interval dibaca dari database."""
    global _sched
    sched = BackgroundScheduler(timezone=settings.timezone)
    for pemilik in db.semua_pemilik():
        menit = db.ambil_interval(pemilik["id_pemilik"])
        _pasang_job(sched, pemilik["id_pemilik"], menit)
        log.info("Pengingat %s: tiap %s menit", pemilik["nama_warung"], menit)
    _sched = sched
    return sched


def atur_ulang_jadwal(id_pemilik: int, menit: int) -> datetime | None:
    """Terapkan interval baru SEKETIKA (tanpa restart server).

    Hitungan mundur dimulai ulang dari sekarang. Mengembalikan waktu
    pengingat berikutnya, atau None jika scheduler tidak berjalan (mis. saat tes).
    """
    with _lock:
        if _sched is None or not _sched.running:
            return None
        _pasang_job(_sched, id_pemilik, menit)
        job = _sched.get_job(_job_id(id_pemilik))
        return job.next_run_time if job else None
