"""Tes format balasan v4.

Aturan:
1. Cetak tebal (*...*) hanya sebagai judul/label di AWAL baris (boleh didahului satu emoji/penanda).
   Isi baris dan perintah yang harus diketik TIDAK boleh tebal.
2. Setiap balasan punya "📌 Panduan / Langkah Selanjutnya:" di akhir dan
   "Lihat semua perintah: bantuan" sebagai langkah terakhir (kecuali balasan bantuan itu sendiri).
3. Emoji hanya di judul (baris pertama), di bagian antrean (🏠 💧 📋), 📌 pada judul Panduan,
   dan ⏳ pada blok Info jeda (v8).
   Langkah di Panduan bernomor (1. 2. 3.), contoh/keterangan berpoin "- ". Rincian memakai "- ".
"""

import re

import pytest

from app import templates as t

PANDUAN = "📌 *Panduan / Langkah Selanjutnya:*"
SEMUA_PERINTAH = "*Lihat semua perintah:* bantuan"
AWAL_TEBAL = re.compile(r"^\s*(?:\S+\s)?\*[^*\n]+\*")

P = {"id_pesanan": 7, "nama_pembeli": "Sherlly", "nama_kos": "PB", "no_kamar": "5",
     "status": "belum dikirim", "items": [{"merk": "Le Minerale", "jumlah": 2}, {"merk": "Aqua", "jumlah": 1}]}
P2 = {**P, "id_pesanan": 8, "nama_pembeli": "Dina"}

SEMUA = {
    "dicatat": t.pesanan_dicatat(P),
    "ditahan": t.pesanan_ditahan(21, {k: v for k, v in P.items() if k not in ("id_pesanan", "status")}, 90),
    "ditahan_koreksi": t.pesanan_ditahan(21, P, 90, ["Kamar: 5 → 8"]),
    "diubah_jeda": t.pesanan_diubah(P, ["Kamar: 5 → 8"], jeda_detik=90),
    "sudah_jeda": t.konfirmasi_sudah({"berhasil": [7], "sudah_sebelumnya": [], "tidak_ada": []}, [P2], jeda_detik=90),
    "klarifikasi": t.minta_klarifikasi(["Angka 5 dan 3 tidak berlabel: mana nomor kamar, mana jumlah galon?"], "dina 5, 3 kos pb"),
    "klarifikasi_ubah": t.klarifikasi_ubah(7, ["Jumlah galon Aqua belum disebut."]),
    "diubah": t.pesanan_diubah(P, ["Kamar: 5 → 8"]),
    "pengingat_1": t.pengingat([P], "10:00"),
    "pengingat_2": t.pengingat([P, P2], "10:00"),
    "sudah_sisa": t.konfirmasi_sudah({"berhasil": [7], "sudah_sebelumnya": [3], "tidak_ada": [9]}, [P2]),
    "sudah_kosong": t.konfirmasi_sudah({"berhasil": [7], "sudah_sebelumnya": [], "tidak_ada": []}, []),
    "sudah_gagal": t.konfirmasi_sudah({"berhasil": [], "sudah_sebelumnya": [], "tidak_ada": [9]}, []),
    "ai_error": t.ai_tidak_tersedia("sherlly 5 kos pb"),
    "antrean": t.antrean([P, P2]),
    "antrean_kosong": t.antrean([]),
    "bukan_pesanan": t.bukan_pesanan("halo"),
    "tidak_ditemukan": t.nomor_tidak_ditemukan(99),
    "format_sudah": t.format_perintah_salah("sudah"),
    "format_ubah": t.format_perintah_salah("ubah"),
    "format_ingatkan": t.format_perintah_salah("interval"),
    "interval_diatur": t.interval_diatur(3),
    "interval_luar": t.interval_di_luar_rentang(90, 20),
    "info_interval": t.info_interval(30, 7, 21),
    "dibatalkan": t.dibatalkan(),
    "bantuan": t.bantuan("Warung Laras"),
}


@pytest.mark.parametrize("nama", SEMUA)
def test_tebal_hanya_di_awal_baris(nama):
    for baris in SEMUA[nama].split("\n"):
        if "*" not in baris:
            continue
        m = AWAL_TEBAL.match(baris)
        assert m, f"{nama}: tebal tidak di awal baris -> {baris!r}"
        assert "*" not in baris[m.end():], f"{nama}: tebal di tengah kalimat -> {baris!r}"


@pytest.mark.parametrize("nama", SEMUA)
def test_ada_panduan_dan_semua_perintah(nama):
    r = SEMUA[nama]
    assert r.count(PANDUAN) == 1
    sesudah = r.split(PANDUAN)[1]
    if nama == "bantuan":
        assert SEMUA_PERINTAH not in r
    else:
        assert sesudah.rstrip().endswith(SEMUA_PERINTAH)


def test_perintah_tidak_dibold():
    r = SEMUA["dicatat"]
    assert "Jika masih ada yang keliru, ketik:* ubah 7 [data yang benar]" in r
    assert "*ubah 7" not in r and "*sudah 7" not in r
    assert "Jika galon sudah diantar, ketik:* sudah 7 atau sudah tujuh" in r
    assert "Lihat semua perintah:* bantuan" in r


EMOJI = re.compile("[\U0001F300-\U0001FAFF\u2600-\u27BF\u2B50\u2B55\uFE0F\u20E3\u23F0-\u23FF]")


def _bagi(r: str):
    atas, panduan = r.split(PANDUAN)
    baris = atas.strip("\n").split("\n")
    return baris[0], baris[1:], panduan.strip("\n").split("\n")


@pytest.mark.parametrize("nama", SEMUA)
def test_emoji_hanya_di_judul_antrean_dan_panduan(nama):
    judul, isi, panduan = _bagi(SEMUA[nama])
    assert len(EMOJI.findall(judul.replace("\uFE0F", ""))) == 1, f"{nama}: judul harus punya satu emoji"
    for baris in isi:
        if any(x in baris for x in ("🏠", "💧", "📋")):   # bagian antrean dibiarkan
            continue
        if baris.startswith("⏳ *Info:*"):                 # blok info jeda
            continue
        assert not EMOJI.search(baris), f"{nama}: emoji di isi -> {baris!r}"
    for baris in panduan:
        assert baris != "", f"{nama}: baris kosong di dalam panduan"
        assert re.match(r"^(\d+\. |  - )", baris), f"{nama}: baris panduan harus bernomor/berpoin -> {baris!r}"
        assert not EMOJI.search(baris), f"{nama}: emoji di panduan -> {baris!r}"
    nomor = [int(b.split(".")[0]) for b in panduan if re.match(r"^\d+\. ", b)]
    assert nomor == list(range(1, len(nomor) + 1)), f"{nama}: nomor tidak berurutan {nomor}"


def test_rincian_pakai_poin():
    r = SEMUA["dicatat"]
    assert "- *Nama Pembeli:* Sherlly" in r and "- *Status:* Belum Dikirim" in r
    assert "  - Le Minerale × 2" in r and "──" not in r
    assert "- *Contoh:* ubah 7 kamar 8 jumlah 3" in r


def test_panduan_bernomor_dengan_contoh_berpoin():
    r = SEMUA["dicatat"].split(PANDUAN)[1].strip("\n")
    assert r.split("\n") == [
        "1. *Jika masih ada yang keliru, ketik:* ubah 7 [data yang benar]",
        "  - *Contoh:* ubah 7 kamar 8 jumlah 3",
        "2. *Jika galon sudah diantar, ketik:* sudah 7 atau sudah tujuh",
        "  - *Lebih dari satu:* sudah 7, 8",
        "3. *Lihat semua perintah:* bantuan",
    ]


def test_pesanan_ditahan_sesuai_draft():
    d = {"nama_pembeli": "Dina", "nama_kos": "Anggrek", "no_kamar": "7", "items": [{"merk": "Aqua", "jumlah": 2}]}
    assert t.pesanan_ditahan(21, d, 90) == """✅ *PESANAN #21 DICATAT — GLUKGALON*

- *Nama Pembeli:* Dina
- *Nama Kos:* Anggrek
- *No. Kamar:* 7
- *Daftar Galon:*
  - Aqua × 2
- *Total:* 2 galon
- *Status:* Belum Dikirim

⏳ *Info:* pesanan disimpan otomatis dalam 1 menit 30 detik.
- *Sudah benar:* biarkan saja, atau ketik ya
- *Ada yang salah:* ketik ubah, contoh: ubah kamar 8 jumlah 3
- *Tidak jadi:* ketik batal

📌 *Panduan / Langkah Selanjutnya:*
1. *Jika masih ada yang keliru, ketik:* ubah 21 [data yang benar]
  - *Contoh:* ubah 21 kamar 8 jumlah 3
2. *Jika galon sudah diantar, ketik:* sudah 21 atau sudah dua puluh satu
  - *Lebih dari satu:* sudah 21, 22
3. *Lihat semua perintah:* bantuan"""


def test_info_jeda_ubah_dan_sudah():
    r = SEMUA["diubah_jeda"]
    assert "⏳ *Info:* perubahan disimpan otomatis dalam 1 menit 30 detik." in r
    assert "- *Masih salah:* ketik ubah 7 [data yang benar]" in r and "- *Tidak jadi diubah:* ketik batal" in r
    r = SEMUA["sudah_jeda"]
    assert "⏳ *Info:* #7 akan ditandai sudah diantar dalam 1 menit 30 detik." in r
    assert "- *Salah nomor:* ketik batal" in r


def test_tanpa_jeda_tidak_ada_info():
    for nama in ("dicatat", "diubah", "sudah_sisa", "sudah_kosong"):
        assert "⏳" not in SEMUA[nama] and "Sudah benar" not in SEMUA[nama]
