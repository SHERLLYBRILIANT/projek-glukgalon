"""Tes fitur v2: durasi pengingat bisa diatur pemilik lewat chat (1-60 menit)."""

import sqlite3

import pytest

from app import database as db
from app import scheduler
from app.handler import GlukGalon
from app.parser import kenali_perintah

OWNER = "6281234567890"
PANDUAN = "📌 *Panduan / Langkah Selanjutnya:*"


@pytest.mark.parametrize("teks,menit", [
    ("ingatkan 15 menit", 15), ("ingatkan lima", 5),
    ("ingatkan setiap sepuluh menit", 10), ("pengingat tiap 2 mnt", 2),
    ("atur pengingat 30", 30), ("Ingatkan 1 jam", 60), ("ingatkan satu", 1),
    ("ubah pengingat jadi dua puluh menit", 20), ("ingatkan 90 menit", 90), ("ingatkan 0", 0),
])
def test_parse_interval(teks, menit):
    cmd = kenali_perintah(teks)
    assert cmd.jenis == "interval" and cmd.nomor == [menit]


def test_kata_interval_bukan_perintah():
    assert kenali_perintah("interval 5").jenis == "pesanan"


def test_parse_interval_lain():
    assert kenali_perintah("pengingat").jenis == "interval_info"
    assert kenali_perintah("ingatkan").jenis == "interval_info"
    assert kenali_perintah("ingatkan sherlly kamar 5").perintah_asal == "interval"
    # perintah lain tidak terganggu
    assert kenali_perintah("ubah 7 kamar 8").jenis == "ubah"
    assert kenali_perintah("sudah 5").jenis == "sudah"


class TanpaAI:
    def ekstrak_pesanan(self, *a, **k):
        raise AssertionError("perintah interval tidak boleh memakai AI")

    ekstrak_perubahan = ekstrak_pesanan


@pytest.fixture()
def bot():
    if db.settings.db_path.exists():
        db.settings.db_path.unlink()
    db.init_db()
    return GlukGalon(ekstraktor=TanpaAI())


def test_default_60(bot):
    assert db.ambil_interval(1) == 60
    r = bot.proses(OWNER, "pengingat")
    assert "setiap 60 menit" in r and PANDUAN in r


@pytest.mark.parametrize("teks,menit", [("ingatkan 1 menit", 1), ("ingatkan dua", 2),
                                        ("ingatkan 3 menit", 3), ("ingatkan 60 menit", 60)])
def test_atur_interval_valid(bot, teks, menit):
    r = bot.proses(OWNER, teks)
    assert "DURASI PENGINGAT BERHASIL DIUBAH" in r and f"setiap {menit} menit" in r
    assert r.count(PANDUAN) == 1 and "antrean" in r and "ingatkan [1–60] menit" in r
    assert "interval lima" not in r and "kuota" not in r
    assert db.ambil_interval(1) == menit


@pytest.mark.parametrize("teks", ["ingatkan 0 menit", "ingatkan 61", "ingatkan 2 jam", "ingatkan seratus"])
def test_atur_interval_di_luar_rentang(bot, teks):
    bot.proses(OWNER, "ingatkan 20 menit")
    r = bot.proses(OWNER, teks)
    assert "TIDAK DIUBAH" in r and "1 sampai 60 menit" in r and "setiap 20 menit" in r
    assert db.ambil_interval(1) == 20


def test_interval_tersimpan_di_db_setelah_restart(bot):
    bot.proses(OWNER, "ingatkan 7 menit")
    db.init_db()  # seperti server restart
    assert db.ambil_interval(1) == 7


def test_jadwal_berubah_seketika(bot):
    sched = scheduler.buat_scheduler()
    sched.start(paused=True)
    try:
        job = sched.get_job("pengingat_pemilik_1")
        assert job.trigger.interval.total_seconds() == 60 * 60
        r = bot.proses(OWNER, "ingatkan 5 menit")
        job = sched.get_job("pengingat_pemilik_1")
        assert job.trigger.interval.total_seconds() == 5 * 60
        # scheduler baru (restart) membaca interval dari DB
        sched2 = scheduler.buat_scheduler()
        assert sched2.get_job("pengingat_pemilik_1").trigger.interval.total_seconds() == 5 * 60
    finally:
        sched.shutdown(wait=False)
        scheduler._sched = None


def test_migrasi_db_v1(bot):
    """Database dari versi 1 (tanpa kolom interval) di-upgrade otomatis tanpa kehilangan data."""
    path = db.settings.db_path
    path.unlink()
    conn = sqlite3.connect(path)
    conn.executescript("""
        CREATE TABLE pemilik (id_pemilik INTEGER PRIMARY KEY AUTOINCREMENT, nama VARCHAR(50) NOT NULL,
            nama_warung VARCHAR(100) NOT NULL, no_wa VARCHAR(20) NOT NULL UNIQUE);
        CREATE TABLE pesanan (id_pesanan INTEGER PRIMARY KEY AUTOINCREMENT, id_pemilik INTEGER NOT NULL,
            nama_pembeli VARCHAR(50) NOT NULL, nama_kos VARCHAR(100) NOT NULL, no_kamar VARCHAR(10) NOT NULL,
            pesan_asli TEXT, status VARCHAR(15) NOT NULL DEFAULT 'belum dikirim', waktu_catat DATETIME NOT NULL,
            waktu_kirim DATETIME NULL);
        CREATE TABLE detail_pesanan (id_detail INTEGER PRIMARY KEY AUTOINCREMENT, id_pesanan INTEGER NOT NULL,
            merk VARCHAR(50) NOT NULL, jumlah INTEGER NOT NULL);
        INSERT INTO pemilik (nama, nama_warung, no_wa) VALUES ('Bu Laras', 'Warung Laras', '6281234567890');
        INSERT INTO pesanan (id_pemilik, nama_pembeli, nama_kos, no_kamar, status, waktu_catat)
            VALUES (1, 'Sherlly', 'PB', '5', 'belum dikirim', '2026-12-05 09:00:00');
        INSERT INTO detail_pesanan (id_pesanan, merk, jumlah) VALUES (1, 'Aqua', 2);
    """)
    conn.commit()
    conn.close()

    db.init_db()
    assert db.ambil_interval(1) == 60
    assert db.antrean_belum_dikirim()[0]["nama_pembeli"] == "Sherlly"
    r = bot.proses(OWNER, "ingatkan 10 menit")
    assert "BERHASIL DIUBAH" in r and db.ambil_interval(1) == 10


def test_pengingat_satu_pesanan_tanpa_contoh_sekaligus(bot):
    db.simpan_pesanan(1, "Sherlly", "PB", "5", [{"merk": "Le Minerale", "jumlah": 2}], "uji")
    r = scheduler.kirim_pengingat(paksa=True)[0]
    assert "sudah 1" in r and "Beberapa sekaligus" not in r
    db.simpan_pesanan(1, "Dina", "Anggrek", "7", [{"merk": "Aqua", "jumlah": 1}], "uji")
    assert "Beberapa sekaligus:* sudah 1, 2" in scheduler.kirim_pengingat(paksa=True)[0]
