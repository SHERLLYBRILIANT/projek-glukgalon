"""Otak GlukGalon: menerima teks dari pemilik -> balasan WhatsApp."""

from __future__ import annotations

import logging
import threading
import time
from dataclasses import dataclass

from . import database as db
from . import scheduler
from . import templates as tpl
from .angka import tokenize
from .config import normalisasi_nomor, settings
from .llm import Ekstraktor, GeminiEkstraktor, LayananAITidakTersedia
from .parser import (_KATA_MERK, kenali_perintah, parse_ubah_sederhana,
                     validasi_pesanan)

log = logging.getLogger("glukgalon.handler")

BATAS_KLARIFIKASI_DETIK = 30 * 60  # draf klarifikasi kedaluwarsa setelah 30 menit


@dataclass
class Draf:
    teks: str
    waktu: float


class GlukGalon:
    def __init__(self, ekstraktor: Ekstraktor | None = None):
        self.ekstraktor: Ekstraktor = ekstraktor or GeminiEkstraktor()
        self._draf: dict[int, Draf] = {}  # id_pemilik -> pesan yang menunggu klarifikasi
        self._lock = threading.Lock()

    # ------------------------------------------------------------ entry point
    def proses(self, pengirim: str, teks: str) -> str | None:
        """Kembalikan teks balasan, atau None jika pesan harus diabaikan."""
        pemilik = db.cari_pemilik(normalisasi_nomor(pengirim))
        if pemilik is None:
            log.info("Abaikan pesan dari nomor tidak terdaftar: %s", pengirim)
            return None
        teks = (teks or "").strip()
        if not teks:
            return None
        with self._lock:
            return self._proses(pemilik["id_pemilik"], teks)

    def _proses(self, id_pemilik: int, teks: str) -> str:
        cmd = kenali_perintah(teks)
        log.info("Perintah terdeteksi: %s | %r", cmd.jenis, teks)

        if cmd.jenis == "sudah":
            return self._sudah(id_pemilik, cmd.nomor)
        if cmd.jenis == "ubah":
            return self._ubah(id_pemilik, cmd.nomor[0], cmd.sisa)
        if cmd.jenis == "interval":
            return self._atur_interval(id_pemilik, cmd.nomor[0])
        if cmd.jenis == "interval_info":
            return tpl.info_interval(db.ambil_interval(id_pemilik), settings.jam_buka,
                                     settings.jam_tutup)
        if cmd.jenis == "antrean":
            return tpl.antrean(db.antrean_belum_dikirim(id_pemilik))
        if cmd.jenis == "bantuan":
            return tpl.bantuan(settings.warung_name)
        if cmd.jenis == "batal":
            self._draf.pop(id_pemilik, None)
            return tpl.dibatalkan()
        if cmd.jenis == "format_salah":
            return tpl.format_perintah_salah(cmd.perintah_asal)
        return self._pesanan(id_pemilik, teks)

    # ------------------------------------------------------------ pesanan
    def _ambil_draf(self, id_pemilik: int) -> Draf | None:
        draf = self._draf.get(id_pemilik)
        if draf and time.time() - draf.waktu > BATAS_KLARIFIKASI_DETIK:
            self._draf.pop(id_pemilik, None)
            return None
        return draf

    def _pesanan(self, id_pemilik: int, teks: str) -> str:
        draf = self._ambil_draf(id_pemilik)
        if draf and _tampak_pesanan_lengkap(teks):
            draf = None  # pemilik mengirim ulang pesanan lengkap -> proses sebagai pesan baru

        if draf:
            teks_llm = f"PESAN AWAL: {draf.teks}\nJAWABAN KLARIFIKASI: {teks}"
            pesan_asli = f"{draf.teks} | klarifikasi: {teks}"
        else:
            teks_llm = teks
            pesan_asli = teks

        try:
            data = self.ekstraktor.ekstrak_pesanan(teks_llm, klarifikasi=bool(draf))
        except LayananAITidakTersedia as e:
            log.warning("AI tidak tersedia: %s", e)
            return tpl.ai_tidak_tersedia(teks)

        if data.get("jenis") == "bukan_pesanan" and not draf:
            return tpl.bukan_pesanan(teks)

        hasil = validasi_pesanan(data, teks, cek_heuristik=not draf)
        if not hasil.lengkap:
            self._draf[id_pemilik] = Draf(teks=pesan_asli, waktu=time.time())
            return tpl.minta_klarifikasi(hasil.poin_kurang, pesan_asli)

        self._draf.pop(id_pemilik, None)
        d = hasil.data
        pesanan = db.simpan_pesanan(id_pemilik, d["nama_pembeli"], d["nama_kos"],
                                    d["no_kamar"], d["items"], pesan_asli)
        log.info("Pesanan #%s dicatat: %s", pesanan["id_pesanan"], d)
        return tpl.pesanan_dicatat(pesanan)

    # ------------------------------------------------------------ interval
    def _atur_interval(self, id_pemilik: int, menit: int) -> str:
        if not db.INTERVAL_MIN <= menit <= db.INTERVAL_MAKS:
            return tpl.interval_di_luar_rentang(menit, db.ambil_interval(id_pemilik))
        lama = db.ambil_interval(id_pemilik)
        db.simpan_interval(id_pemilik, menit)
        berikutnya = scheduler.atur_ulang_jadwal(id_pemilik, menit)
        log.info("Interval pengingat pemilik %s: %s -> %s menit", id_pemilik, lama, menit)
        jumlah_antrean = len(db.antrean_belum_dikirim(id_pemilik))
        return tpl.interval_diatur(menit, lama, berikutnya, jumlah_antrean,
                                   settings.jam_buka, settings.jam_tutup)

    # ------------------------------------------------------------ sudah
    def _sudah(self, id_pemilik: int, nomor: list[int]) -> str:
        hasil = db.tandai_sudah_dikirim(id_pemilik, nomor)
        sisa = db.antrean_belum_dikirim(id_pemilik)
        log.info("Konfirmasi sudah %s -> %s", nomor, hasil)
        return tpl.konfirmasi_sudah(hasil, sisa)

    # ------------------------------------------------------------ ubah
    def _ubah(self, id_pemilik: int, id_pesanan: int, instruksi: str) -> str:
        lama = db.ambil_pesanan(id_pesanan, id_pemilik)
        if lama is None:
            return tpl.nomor_tidak_ditemukan(id_pesanan)

        baru = _terapkan_ubah_sederhana(lama, instruksi)
        if baru is None:
            # kalimat bebas / multi-merk -> minta bantuan Gemini
            try:
                data = self.ekstraktor.ekstrak_perubahan(lama, instruksi)
            except LayananAITidakTersedia as e:
                log.warning("AI tidak tersedia saat ubah: %s", e)
                return tpl.ai_tidak_tersedia(f"ubah {id_pesanan} {instruksi}")
            hasil = validasi_pesanan(data, instruksi, cek_heuristik=False)
            if not hasil.lengkap:
                return tpl.klarifikasi_ubah(id_pesanan, hasil.poin_kurang)
            baru = hasil.data

        perubahan = _daftar_perubahan(lama, baru)
        pesanan = db.perbarui_pesanan(id_pesanan, baru["nama_pembeli"], baru["nama_kos"],
                                      baru["no_kamar"], baru["items"])
        log.info("Pesanan #%s diubah: %s", id_pesanan, perubahan)
        return tpl.pesanan_diubah(pesanan, perubahan)


# ---------------------------------------------------------------- util
def _tampak_pesanan_lengkap(teks: str) -> bool:
    tokens = set(tokenize(teks))
    ada_kos = bool(tokens & {"kos", "kost", "kosan"})
    ada_merk = bool(tokens & _KATA_MERK)
    ada_angka = any(t.isdigit() for t in tokens)
    return ada_kos and ada_merk and ada_angka and len(tokens) >= 5


def _terapkan_ubah_sederhana(lama: dict, instruksi: str) -> dict | None:
    kv = parse_ubah_sederhana(instruksi)
    if kv is None:
        return None
    baru = {
        "nama_pembeli": kv.get("nama_pembeli", lama["nama_pembeli"]),
        "nama_kos": kv.get("nama_kos", lama["nama_kos"]),
        "no_kamar": kv.get("no_kamar", lama["no_kamar"]) or lama["no_kamar"],
        "items": [dict(it) for it in lama["items"]],
    }
    if "merk" in kv or "jumlah" in kv:
        if len(baru["items"]) != 1:
            return None  # beberapa merk: biar Gemini yang menentukan / minta klarifikasi
        if "merk" in kv:
            baru["items"][0]["merk"] = kv["merk"]
        if "jumlah" in kv:
            baru["items"][0]["jumlah"] = kv["jumlah"]
    return baru


def _daftar_perubahan(lama: dict, baru: dict) -> list[str]:
    out = []
    label = {"nama_pembeli": "Nama", "nama_kos": "Kos", "no_kamar": "Kamar"}
    for k, nama in label.items():
        if str(lama[k]) != str(baru[k]):
            out.append(f"{nama}: {lama[k]} → {baru[k]}")
    fmt = lambda items: ", ".join(f"{i['merk']} ×{i['jumlah']}" for i in items)  # noqa: E731
    if fmt(lama["items"]) != fmt(baru["items"]):
        out.append(f"Galon: {fmt(lama['items'])} → {fmt(baru['items'])}")
    return out
