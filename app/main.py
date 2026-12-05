"""Server FastAPI GlukGalon.

Endpoint:
  POST /webhook          <- dipanggil Fonnte saat ada pesan WA masuk
  POST /simulasi         <- uji lokal tanpa WhatsApp (hanya dari localhost)
  POST /simulasi/pengingat <- picu pengingat sekarang (hanya dari localhost)
  GET  /antrean          <- lihat antrean (JSON, hanya dari localhost)
  GET  /                 <- health check
"""

from __future__ import annotations

import json
import logging
import time
from urllib.parse import parse_qs
from collections import OrderedDict
from contextlib import asynccontextmanager

from fastapi import BackgroundTasks, FastAPI, HTTPException, Request
from pydantic import BaseModel

from . import __version__
from . import database as db
from .config import normalisasi_nomor, settings
from .fonnte import kirim_pesan
from .handler import GlukGalon
from .scheduler import buat_scheduler, dalam_jam_buka, kirim_pengingat

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)-7s %(name)s: %(message)s",
)
log = logging.getLogger("glukgalon")

bot = GlukGalon()


@asynccontextmanager
async def lifespan(app: FastAPI):
    db.init_db()
    sched = buat_scheduler()
    # simpan permanen data yang jeda 1 menit 30 detiknya sudah habis (cek tiap 10 detik)
    sched.add_job(bot.simpan_yang_jatuh_tempo, "interval", seconds=10, id="simpan_tertunda",
                  replace_existing=True, coalesce=True, max_instances=1)
    sched.start()
    log.info("GlukGalon v%s siap | model=%s | pengingat jam %02d-%02d %s | dry_run=%s",
             __version__, settings.gemini_model,
             settings.jam_buka, settings.jam_tutup, settings.timezone,
             settings.fonnte_dry_run or not settings.fonnte_token)
    if not settings.gemini_api_key:
        log.warning("GEMINI_API_KEY kosong: pencatatan pesanan akan membalas 'layanan AI sibuk'.")
    yield
    sched.shutdown(wait=False)
    # server dimatikan: jangan sampai pesanan yang masih ditahan hilang
    jumlah = bot.simpan_semua_sekarang()
    if jumlah:
        log.info("Server berhenti: %s data yang masih ditahan langsung disimpan.", jumlah)


app = FastAPI(title="GlukGalon", version=__version__, lifespan=lifespan)

# ---------------------------------------------------------------- anti-duplikat
_sudah_diproses: OrderedDict[str, float] = OrderedDict()


def _duplikat(kunci: str) -> bool:
    sekarang = time.time()
    while _sudah_diproses and sekarang - next(iter(_sudah_diproses.values())) > 600:
        _sudah_diproses.popitem(last=False)
    if kunci in _sudah_diproses:
        return True
    _sudah_diproses[kunci] = sekarang
    return False


# ---------------------------------------------------------------- helper
async def _baca_payload(request: Request) -> dict:
    ctype = request.headers.get("content-type", "")
    try:
        body = await request.body()
        if "application/json" in ctype or body.lstrip().startswith(b"{"):
            data = json.loads(body or b"{}")
        else:  # application/x-www-form-urlencoded
            data = {k: v[0] for k, v in parse_qs(body.decode("utf-8", "replace")).items()}
    except Exception:
        data = {}
    return data if isinstance(data, dict) else {}


def _hanya_lokal(request: Request) -> None:
    """Endpoint simulasi tidak boleh diakses lewat ngrok/internet."""
    host = request.client.host if request.client else ""
    lewat_proxy = "x-forwarded-for" in request.headers or "ngrok" in request.headers.get("host", "")
    if not settings.simulasi_aktif or host not in ("127.0.0.1", "::1", "localhost", "testclient") or lewat_proxy:
        raise HTTPException(status_code=403, detail="Endpoint simulasi hanya untuk localhost")


def _proses_dan_balas(pengirim: str, pesan: str) -> None:
    try:
        balasan = bot.proses(pengirim, pesan)
    except Exception:
        log.exception("Error tak terduga saat memproses pesan")
        from . import templates as tpl
        balasan = tpl.ai_tidak_tersedia(pesan)
    if balasan:
        kirim_pesan(normalisasi_nomor(pengirim), balasan)


# ---------------------------------------------------------------- routes
@app.get("/")
def health():
    return {"app": "GlukGalon", "versi": __version__, "status": "ok",
            "jam_buka_sekarang": dalam_jam_buka()}


@app.post("/webhook")
async def webhook(request: Request, background: BackgroundTasks):
    """Webhook Fonnte. Selalu balas 200 cepat; proses di background."""
    if settings.webhook_secret and request.query_params.get("secret") != settings.webhook_secret:
        log.warning("Webhook ditolak: secret salah")
        return {"status": "ignored"}

    data = await _baca_payload(request)
    pengirim = str(data.get("sender") or "")
    pesan = str(data.get("message") or data.get("text") or "")
    member = str(data.get("member") or "")
    log.info("Webhook masuk dari %s: %r", pengirim, pesan[:200])

    if not pengirim or not pesan.strip():
        return {"status": "ignored", "alasan": "bukan pesan teks"}
    if member or pengirim.endswith("@g.us"):
        return {"status": "ignored", "alasan": "pesan grup"}
    if db.cari_pemilik(pengirim) is None:
        log.info("Diabaikan: %s bukan nomor pemilik terdaftar", pengirim)
        return {"status": "ignored", "alasan": "bukan pemilik"}

    kunci = str(data.get("inboxid") or "") or f"{pengirim}|{data.get('timestamp')}|{pesan}"
    if _duplikat(kunci):
        return {"status": "duplicate"}

    background.add_task(_proses_dan_balas, pengirim, pesan)
    return {"status": "ok"}


class Simulasi(BaseModel):
    pesan: str
    pengirim: str | None = None  # default: nomor pemilik dari .env


@app.post("/simulasi")
def simulasi(body: Simulasi, request: Request):
    """Uji alur tanpa WhatsApp: balasan dikembalikan sebagai JSON, tidak dikirim."""
    _hanya_lokal(request)
    pengirim = body.pengirim or settings.owner_wa_number
    balasan = bot.proses(pengirim, body.pesan)
    return {"pengirim": normalisasi_nomor(pengirim), "pesan": body.pesan,
            "diabaikan": balasan is None, "balasan": balasan}


@app.post("/simulasi/pengingat")
def simulasi_pengingat(request: Request, kirim_wa: bool = False):
    """Picu pengingat sekarang (abaikan jam buka). kirim_wa=true untuk benar-benar kirim."""
    _hanya_lokal(request)
    if kirim_wa:
        teks = kirim_pengingat(paksa=True)
    else:
        from . import templates as tpl
        from datetime import datetime
        from zoneinfo import ZoneInfo
        antrean = db.antrean_belum_dikirim()
        jam = datetime.now(ZoneInfo(settings.timezone)).strftime("%H:%M")
        teks = [tpl.pengingat(antrean, jam)] if antrean else []
    return {"jumlah_pesan": len(teks), "pengingat": teks}


@app.get("/antrean")
def lihat_antrean(request: Request):
    _hanya_lokal(request)
    return {"antrean": db.antrean_belum_dikirim()}
