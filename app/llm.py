"""Ekstraksi data pesanan dari teks bebas memakai Google Gemini (google-genai).

Gemini HANYA dipakai untuk memahami kalimat pesanan bebas & perubahan bebas.
Perintah "sudah", "antrean", "bantuan", dan "ubah" sederhana diproses tanpa AI
agar hemat kuota dan tetap jalan saat AI gangguan.
"""

from __future__ import annotations

import json
import logging
from typing import Protocol

from .config import settings

log = logging.getLogger("glukgalon.llm")


class LayananAITidakTersedia(Exception):
    """Gemini limit / timeout / error / jawaban tidak valid."""


# Skema JSON jawaban Gemini (structured output). Nilai kosong = "" atau 0
# supaya kompatibel di semua model.
SKEMA_PESANAN = {
    "type": "object",
    "properties": {
        "jenis": {"type": "string", "enum": ["pesanan", "bukan_pesanan"]},
        "nama_pembeli": {"type": "string"},
        "nama_kos": {"type": "string"},
        "no_kamar": {"type": "string"},
        "items": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "merk": {"type": "string"},
                    "jumlah": {"type": "integer"},
                },
                "required": ["merk", "jumlah"],
            },
        },
        "ambigu": {"type": "boolean"},
        "alasan_ambigu": {"type": "string"},
    },
    "required": ["jenis", "nama_pembeli", "nama_kos", "no_kamar", "items",
                 "ambigu", "alasan_ambigu"],
}

PROMPT_PESANAN = """Kamu adalah GlukGalon, asisten pencatat pesanan galon air minum untuk {warung}
(Dusun Trini, Yogyakarta). Pemilik warung mengetik pesanan pembeli dengan cepat,
singkat, sering salah ketik, tanpa format baku, dan bisa memakai bahasa daerah apa pun
(Jawa, Sunda, Madura, dll.) atau campuran dengan bahasa Indonesia. Pahami maknanya sendiri,
termasuk angka dalam bahasa daerah, lalu tulis angka dalam DIGIT. Tugasmu: ekstrak data ke JSON.

Field:
- jenis: "pesanan" jika teks berisi pesanan galon; "bukan_pesanan" jika sapaan/obrolan/pertanyaan.
- nama_pembeli: nama orang pembeli (kapitalisasi rapi, mis. "Sherlly").
- nama_kos: nama kos TANPA kata "kos" (mis. "kos pb" -> "PB", "kost melati" -> "Melati").
- no_kamar: nomor kamar dalam DIGIT (mis. "lima" -> "5", "dua belas" -> "12", "5a" -> "5A").
- items: daftar galon {{merk, jumlah}}. jumlah WAJIB integer digit ("dua" -> 2, "sepuluh" -> 10).
  Satu pesanan boleh berisi beberapa merk (mis. "2 le minerale 1 aqua").
  Rapikan merk: "le mineral"/"leminerale"/"lemin" -> "Le Minerale", "aqua" -> "Aqua", "cleo" -> "Cleo",
  "vit" -> "VIT", "club" -> "Club", "ades" -> "Ades", "isi ulang" -> "Isi Ulang".
- Field yang tidak disebut: isi "" (teks) atau 0 (jumlah). JANGAN menebak.

ATURAN PENTING:
1. Kata "sudah", "sudah bayar", "sudah dibayar", "lunas", "udah transfer" di dalam kalimat pesanan
   hanya menerangkan pembayaran. Tetap anggap jenis="pesanan".
2. Angka dianggap JUMLAH hanya jika menempel pada merk (mis. "2 aqua", "aqua 2", "aqua x2")
   atau diberi label (jumlah/jml/galon/biji/x). Angka dianggap KAMAR jika diberi label
   (kamar/kmr/no) atau jelas posisinya (mis. "sherlly, 5, kos pb, le mineral, 2": 5 kamar, 2 jumlah).
3. ambigu=true jika ada angka yang tidak bisa dipastikan apakah kamar atau jumlah, mis.
   "sherlly 5, 3 kos pb le mineral" (5 dan 3 sama-sama tanpa label & tidak menempel merk),
   atau jika ada informasi yang saling bertentangan. Isi alasan_ambigu dengan penjelasan singkat
   berbahasa Indonesia untuk pemilik warung (mis. "Angka 5 dan 3: mana nomor kamar, mana jumlah galon?").
   Jika ambigu, tetap isi field yang yakin saja dan kosongkan yang ragu.
4. Jika jumlah tidak disebut sama sekali, isi 0 (sistem akan bertanya ke pemilik).
5. Jika kamu RAGU arti sebuah kata atau angka (mis. kata bahasa daerah yang tidak umum),
   JANGAN menebak: set ambigu=true dan tulis alasan_ambigu sebagai pertanyaan konfirmasi singkat
   kepada pemilik, mis. "Apakah maksud Ibu 1 galon Aqua?" atau "Kata 'pitu' maksudnya kamar 7?".
"""

PROMPT_KLARIFIKASI = """
Teks di bawah terdiri dari PESAN AWAL pemilik, PERTANYAAN BOT, dan JAWABAN KLARIFIKASI pemilik.
Gabungkan keduanya; jika bertentangan, JAWABAN KLARIFIKASI yang benar.
Jika JAWABAN KLARIFIKASI TIDAK menjawab PERTANYAAN BOT (mis. berupa pertanyaan balik, obrolan,
atau tidak menyinggung hal yang ditanyakan), JANGAN anggap pesanan sudah jelas:
set ambigu=true dan ulangi pertanyaan itu di alasan_ambigu.
"""

PROMPT_UBAH = """Kamu adalah GlukGalon, asisten pencatat pesanan galon untuk {warung}.
Pemilik ingin MENGUBAH pesanan yang sudah tercatat. Data lama (JSON):
{lama}

Instruksi perubahan dari pemilik: "{instruksi}"

Kembalikan DATA PESANAN LENGKAP SETELAH DIUBAH dalam JSON (field sama seperti data lama).
- Field yang tidak disinggung: salin dari data lama.
- Semua angka (kamar & jumlah) tulis dalam DIGIT ("tiga" -> 3).
- jenis selalu "pesanan".
- Jika instruksi tidak jelas bagian mana yang diubah (mis. "jumlah 3" padahal ada 2 merk),
  set ambigu=true dan jelaskan di alasan_ambigu (bahasa Indonesia singkat).
- Rapikan merk seperti: "Le Minerale", "Aqua", "Cleo", "VIT", "Club", "Ades".
"""


SKEMA_PERINTAH = {
    "type": "object",
    "properties": {
        "jenis": {"type": "string", "enum": ["sudah", "sudah_semua", "ubah", "ingatkan",
                                              "pesanan", "lainnya"]},
        "nomor": {"type": "array", "items": {"type": "integer"}},
        "menit": {"type": "integer"},
        "data_baru": {"type": "string"},
    },
    "required": ["jenis", "nomor", "menit", "data_baru"],
}

PROMPT_PERINTAH = """Kamu adalah GlukGalon, asisten pencatat pesanan galon untuk {warung}.
Pemilik mengirim perintah singkat yang tidak terbaca aturan kode, mungkin memakai bahasa daerah
(Jawa, Sunda, Madura, dll.) atau salah ketik. Tentukan maksudnya:
- "sudah": menandai pesanan SUDAH DIANTAR. Isi nomor dengan nomor pesanan dalam DIGIT
  (mis. "sudah loro karo telu" -> [2, 3]).
- "sudah_semua": semua antrean sudah diantar.
- "ubah": mengubah pesanan. nomor = [nomor pesanan], data_baru = data yang diubah dalam
  bahasa Indonesia dengan angka DIGIT (mis. "ubah siji kamar wolu" -> nomor [1], data_baru "kamar 8").
- "ingatkan": mengatur durasi pengingat; menit = durasi dalam menit (mis. "ingatkan limo menit" -> 5).
- "pesanan": ternyata pesanan galon baru (mis. "sudah bayar ... kos ... aqua").
- "lainnya": maksud tidak jelas. JANGAN menebak nomor.
Field yang tidak dipakai: nomor [], menit 0, data_baru "".
"""


class Ekstraktor(Protocol):
    def ekstrak_pesanan(self, teks: str, klarifikasi: bool = False) -> dict: ...
    def ekstrak_perubahan(self, lama: dict, instruksi: str) -> dict: ...
    def pahami_perintah(self, teks: str) -> dict: ...


class GeminiEkstraktor:
    def __init__(self, api_key: str | None = None, model: str | None = None,
                 fallback_model: str | None = None, timeout_detik: int | None = None):
        self.api_key = api_key if api_key is not None else settings.gemini_api_key
        self.model = model or settings.gemini_model
        self.fallback_model = fallback_model if fallback_model is not None else settings.gemini_fallback_model
        self.timeout_ms = (timeout_detik or settings.gemini_timeout_detik) * 1000
        self._client = None

    # lazy init supaya aplikasi tetap bisa start walau key belum diisi
    def _get_client(self):
        if self._client is None:
            if not self.api_key:
                raise LayananAITidakTersedia("GEMINI_API_KEY belum diisi di .env")
            from google import genai
            from google.genai import types

            self._client = genai.Client(
                api_key=self.api_key,
                http_options=types.HttpOptions(timeout=self.timeout_ms),
            )
        return self._client

    def _panggil(self, prompt: str, skema: dict | None = None) -> dict:
        from google.genai import errors, types

        client = self._get_client()
        config = types.GenerateContentConfig(
            response_mime_type="application/json",
            response_json_schema=skema or SKEMA_PESANAN,
            temperature=0,
        )
        models = [m for m in (self.model, self.fallback_model) if m]
        terakhir: Exception | None = None
        for model in models:
            try:
                resp = client.models.generate_content(model=model, contents=prompt, config=config)
                teks = (resp.text or "").strip()
                if not teks:
                    raise LayananAITidakTersedia("Jawaban Gemini kosong")
                data = json.loads(teks)
                if not isinstance(data, dict):
                    raise LayananAITidakTersedia("Jawaban Gemini bukan objek JSON")
                log.info("Gemini (%s) -> %s", model, data)
                return data
            except errors.APIError as e:  # 4xx/5xx: limit 429, 503 overload, 404 model
                log.warning("Gemini %s error %s: %s", model, getattr(e, "code", "?"), e)
                if "API key" in str(e):
                    log.error("Periksa GEMINI_API_KEY di file .env (key salah/diblokir).")
                terakhir = e
                continue  # coba model cadangan
            except LayananAITidakTersedia as e:
                terakhir = e
                continue
            except json.JSONDecodeError as e:
                log.warning("Gemini %s JSON tidak valid: %s", model, e)
                terakhir = e
                continue
            except Exception as e:  # timeout jaringan, dsb.
                log.warning("Gemini %s gagal: %r", model, e)
                terakhir = e
                continue
        raise LayananAITidakTersedia(str(terakhir) if terakhir else "Gemini tidak merespons")

    def ekstrak_pesanan(self, teks: str, klarifikasi: bool = False) -> dict:
        prompt = PROMPT_PESANAN.format(warung=settings.warung_name)
        if klarifikasi:
            prompt += PROMPT_KLARIFIKASI
        prompt += f'\nTEKS DARI PEMILIK:\n"""\n{teks}\n"""'
        return self._panggil(prompt)

    def ekstrak_perubahan(self, lama: dict, instruksi: str) -> dict:
        data_lama = {
            "nama_pembeli": lama["nama_pembeli"],
            "nama_kos": lama["nama_kos"],
            "no_kamar": lama["no_kamar"],
            "items": lama["items"],
        }
        prompt = PROMPT_UBAH.format(
            warung=settings.warung_name,
            lama=json.dumps(data_lama, ensure_ascii=False),
            instruksi=instruksi.replace('"', "'"),
        )
        return self._panggil(prompt)

    def pahami_perintah(self, teks: str) -> dict:
        prompt = PROMPT_PERINTAH.format(warung=settings.warung_name)
        prompt += f'\nPESAN DARI PEMILIK:\n"""\n{teks}\n"""'
        return self._panggil(prompt, SKEMA_PERINTAH)
