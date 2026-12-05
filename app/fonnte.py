"""Pengirim pesan WhatsApp lewat Fonnte (https://api.fonnte.com/send)."""

from __future__ import annotations

import logging

import httpx

from .config import settings

log = logging.getLogger("glukgalon.fonnte")

FONNTE_SEND_URL = "https://api.fonnte.com/send"


def kirim_pesan(target: str, pesan: str) -> bool:
    """Kirim teks ke nomor WA. Return True jika Fonnte menerima.

    Jika FONNTE_DRY_RUN=true atau token kosong, pesan hanya dicetak ke log
    (berguna untuk latihan/simulasi tanpa memakai kuota).
    """
    if settings.fonnte_dry_run or not settings.fonnte_token:
        log.info("[DRY RUN] -> %s\n%s", target, pesan)
        return True
    try:
        resp = httpx.post(
            FONNTE_SEND_URL,
            headers={"Authorization": settings.fonnte_token},
            data={"target": target, "message": pesan, "countryCode": "62"},
            timeout=20,
        )
        data = resp.json() if resp.headers.get("content-type", "").startswith("application/json") else {}
        if resp.status_code == 200 and data.get("status") is True:
            log.info("Pesan terkirim ke %s (id=%s)", target, data.get("id"))
            return True
        log.error("Fonnte menolak (%s): %s", resp.status_code, resp.text[:300])
    except Exception as e:  # jaringan putus, timeout, dsb.
        log.error("Gagal kirim ke Fonnte: %r", e)
    return False
