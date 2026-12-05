"""Tes alur lengkap 6 kondisi balasan dengan ekstraktor palsu (tanpa internet)."""

import pytest
from fastapi.testclient import TestClient

from app import database as db
from app.handler import GlukGalon
from app.llm import LayananAITidakTersedia
from app.scheduler import kirim_pengingat

OWNER = "6281234567890"
PANDUAN = "📌 *Panduan / Langkah Selanjutnya:*"


def _p(nama="", kos="", kamar="", items=(), ambigu=False, alasan="", jenis="pesanan"):
    return {"jenis": jenis, "nama_pembeli": nama, "nama_kos": kos, "no_kamar": kamar,
            "items": [{"merk": m, "jumlah": j} for m, j in items],
            "ambigu": ambigu, "alasan_ambigu": alasan}


# Jawaban yang meniru Gemini untuk tiap kalimat uji
JAWABAN = {
    "sherlly, 5, kos pb, le mineral, 2":
        _p("Sherlly", "PB", "5", [("Le Minerale", 2)]),
    "sherlly sudah bayar dua aqua kamar 5 kos melati":
        _p("Sherlly", "Melati", "lima", [("aqua", "dua")]),  # terbilang -> harus jadi angka
    "sudah dibayar sherlly 5, 3 kos pb le mineral":
        _p("Sherlly", "PB", "", [("Le Minerale", 0)]),       # Gemini lupa set ambigu
    "PESAN AWAL: sudah dibayar sherlly 5, 3 kos pb le mineral\nJAWABAN KLARIFIKASI: kamar lima jumlah tiga":
        _p("Sherlly", "PB", "5", [("Le Minerale", 3)]),
    "budi kos mawar 2 le minerale 1 aqua":
        _p("Budi", "Mawar", "", [("Le Minerale", 2), ("Aqua", 1)]),
    "halo bu apa kabar":
        _p(jenis="bukan_pesanan"),
    "dina kamar tujuh kos anggrek sepuluh cleo":
        _p("Dina", "Anggrek", "tujuh", [("cleo", 10)]),
}


class EkstraktorPalsu:
    def __init__(self):
        self.mati = False
        self.panggilan = 0

    def ekstrak_pesanan(self, teks, klarifikasi=False):
        self.panggilan += 1
        if self.mati:
            raise LayananAITidakTersedia("429 RESOURCE_EXHAUSTED")
        return JAWABAN[teks]

    def ekstrak_perubahan(self, lama, instruksi):
        self.panggilan += 1
        if self.mati:
            raise LayananAITidakTersedia("timeout")
        if instruksi == "jadi 1 aqua 4 le minerale":
            return {**_p(lama["nama_pembeli"], lama["nama_kos"], lama["no_kamar"],
                         [("Aqua", 1), ("Le Minerale", 4)])}
        raise AssertionError(instruksi)


@pytest.fixture()
def bot():
    if db.settings.db_path.exists():
        db.settings.db_path.unlink()
    db.init_db()
    return GlukGalon(ekstraktor=EkstraktorPalsu())


def test_seed_pemilik(bot):
    rows = db.semua_pemilik()
    assert len(rows) == 1 and rows[0]["no_wa"] == OWNER and rows[0]["nama_warung"] == "Warung Laras"


def test_nomor_asing_diabaikan(bot):
    assert bot.proses("6289999999999", "sherlly, 5, kos pb, le mineral, 2") is None
    assert bot.ekstraktor.panggilan == 0


def test_1_pesanan_dicatat(bot):
    r = bot.proses("0812-3456-7890", "sherlly, 5, kos pb, le mineral, 2")
    assert "✅ *PESANAN #1 DICATAT — GLUKGALON*" in r
    assert "ubah 1 kamar 8 jumlah 3" in r and "sudah 1 atau sudah satu" in r
    assert r.rstrip().count(PANDUAN) == 1
    p = db.ambil_pesanan(1)
    assert p["status"] == "belum dikirim" and p["items"] == [{"merk": "Le Minerale", "jumlah": 2}]


def test_jebakan_sudah_bayar_dan_terbilang(bot):
    r = bot.proses(OWNER, "sherlly sudah bayar dua aqua kamar 5 kos melati")
    assert "DICATAT" in r
    p = db.ambil_pesanan(1)
    assert p["no_kamar"] == "5" and p["items"] == [{"merk": "Aqua", "jumlah": 2}]
    assert p["status"] == "belum dikirim"


def test_2_klarifikasi_lalu_lengkap(bot):
    r = bot.proses(OWNER, "sudah dibayar sherlly 5, 3 kos pb le mineral")
    assert "PERLU KLARIFIKASI" in r and "Angka 5 dan 3" in r and PANDUAN in r
    assert db.antrean_belum_dikirim() == []          # belum disimpan
    r = bot.proses(OWNER, "kamar lima jumlah tiga")
    assert "DICATAT" in r
    p = db.ambil_pesanan(1)
    assert p["no_kamar"] == "5" and p["items"][0]["jumlah"] == 3


def test_klarifikasi_data_kurang_dan_batal(bot):
    r = bot.proses(OWNER, "budi kos mawar 2 le minerale 1 aqua")
    assert "Nomor kamar belum ada." in r
    assert "DIBATALKAN" in bot.proses(OWNER, "batal")
    assert db.antrean_belum_dikirim() == []


def test_3_ubah(bot):
    bot.proses(OWNER, "sherlly, 5, kos pb, le mineral, 2")
    r = bot.proses(OWNER, "ubah satu kamar delapan jumlah tiga")
    assert "PESANAN #1 DIPERBARUI" in r and "Kamar: 5 → 8" in r and PANDUAN in r
    p = db.ambil_pesanan(1)
    assert p["no_kamar"] == "8" and p["items"] == [{"merk": "Le Minerale", "jumlah": 3}]
    r = bot.proses(OWNER, "ubah 1 merk aqua")
    assert db.ambil_pesanan(1)["items"] == [{"merk": "Aqua", "jumlah": 3}]
    r = bot.proses(OWNER, "ubah 1 jadi 1 aqua 4 le minerale")   # kalimat bebas -> Gemini
    assert db.ambil_pesanan(1)["items"] == [{"merk": "Aqua", "jumlah": 1},
                                           {"merk": "Le Minerale", "jumlah": 4}]
    assert "TIDAK DITEMUKAN" in bot.proses(OWNER, "ubah 99 kamar 1")


def test_4_pengingat(bot):
    assert kirim_pengingat(paksa=True) == []            # antrean kosong -> tidak kirim
    bot.proses(OWNER, "sherlly, 5, kos pb, le mineral, 2")
    bot.proses(OWNER, "dina kamar tujuh kos anggrek sepuluh cleo")
    pesan = kirim_pengingat(paksa=True)
    assert len(pesan) == 1                              # 1 pesan gabungan
    assert "2 pesanan" in pesan[0] and "#1" in pesan[0] and "#2" in pesan[0]
    assert "Cleo × 10" in pesan[0] and "sudah 1, 2" in pesan[0] and PANDUAN in pesan[0]


def test_5_sudah(bot):
    bot.proses(OWNER, "sherlly, 5, kos pb, le mineral, 2")
    bot.proses(OWNER, "dina kamar tujuh kos anggrek sepuluh cleo")
    r = bot.proses(OWNER, "sudah satu")
    assert "Status:* #1 → Sudah Dikirim" in r and "Sisa antrean:* 1 pesanan" in r and PANDUAN in r
    r = bot.proses(OWNER, "sudah 1, dua dan 9")
    assert "#2" in r and "Sudah ditandai terkirim sebelumnya: #1" in r
    assert "Nomor tidak ditemukan: #9" in r and "Antrean kosong" in r
    assert db.ambil_pesanan(2)["waktu_kirim"] is not None
    assert kirim_pengingat(paksa=True) == []


def test_6_ai_error(bot):
    bot.ekstraktor.mati = True
    r = bot.proses(OWNER, "sherlly, 5, kos pb, le mineral, 2")
    assert "LAYANAN AI GLUKGALON SEDANG SIBUK" in r and "1–2 menit" in r and "kertas" in r
    assert db.antrean_belum_dikirim() == []
    # perintah non-AI tetap jalan
    assert "ANTREAN" in bot.proses(OWNER, "antrean")


def test_bukan_pesanan_dan_bantuan(bot):
    assert "TIDAK DIKENALI" in bot.proses(OWNER, "halo bu apa kabar")
    assert "GLUKGALON — Asisten Galon" in bot.proses(OWNER, "bantuan")


def test_semua_balasan_ada_panduan(bot):
    pesan = ["bantuan", "antrean", "sudah", "ubah", "sherlly, 5, kos pb, le mineral, 2",
             "sudah 1", "ubah 5 kamar 1", "halo bu apa kabar", "batal"]
    for t in pesan:
        r = bot.proses(OWNER, t)
        assert r.count(PANDUAN) == 1, t
        sebelum, sesudah = r.split(PANDUAN)
        assert sebelum.endswith("\n\n") and "*PESANAN" not in sesudah, t
        if t != "bantuan":
            assert "*Lihat semua perintah:* bantuan" in sesudah, t


def test_webhook_dan_simulasi(monkeypatch):
    from app import main

    terkirim = []
    monkeypatch.setattr(main, "kirim_pesan", lambda t, p: terkirim.append((t, p)))
    monkeypatch.setattr(main, "bot", GlukGalon(ekstraktor=EkstraktorPalsu()))
    with TestClient(main.app) as c:
        # nomor asing diabaikan
        r = c.post("/webhook", json={"sender": "6289999", "message": "sudah 1"})
        assert r.json()["alasan"] == "bukan pemilik"
        # webhook pemilik -> balasan dikirim ke Fonnte
        r = c.post("/webhook", json={"device": "62811", "sender": OWNER,
                                     "message": "antrean", "inboxid": "abc"})
        assert r.json()["status"] == "ok"
        assert terkirim and terkirim[0][0] == OWNER and "ANTREAN" in terkirim[0][1]
        # duplikat (retry Fonnte) tidak diproses dua kali
        assert c.post("/webhook", json={"sender": OWNER, "message": "antrean",
                                        "inboxid": "abc"}).json()["status"] == "duplicate"
        # simulasi lokal
        r = c.post("/simulasi", json={"pesan": "bantuan"})
        assert "GLUKGALON" in r.json()["balasan"]
        # simulasi lewat ngrok ditolak
        r = c.post("/simulasi", json={"pesan": "bantuan"}, headers={"x-forwarded-for": "1.2.3.4"})
        assert r.status_code == 403
