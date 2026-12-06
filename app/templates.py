"""Template balasan WhatsApp GlukGalon.

Aturan tampilan (v5):
- Emoji hanya di judul paling atas, kecuali (a) bagian antrean (baris pesanan 🏠 💧 dan "📋 Antrean")
  (b) 📌 pada judul bagian Panduan, dan (c) ⏳ pada blok Info jeda (v8).
- Rincian/daftar memakai poin "- ".
- *Tebal* HANYA untuk judul/label di AWAL baris; isi dan perintah yang diketik ditulis biasa.
- SETIAP balasan diakhiri "📌 Panduan / Langkah Selanjutnya:" berisi baris "📌 Lihat semua perintah: bantuan"
  (kecuali balasan bantuan itu sendiri). Di dalam Panduan: hanya judulnya yang ber-📌; langkahnya
  bernomor (1. 2. 3.) dan keterangan/contoh di bawah tiap langkah berpoin "- " (menjorok).
- Balasan yang ditahan dulu (pesanan baru, ubah, sudah) memuat blok "⏳ *Info:*" sebelum Panduan:
  kapan disimpan otomatis, lalu pilihan "Sudah benar" / ubah / batal. Tidak tampil jika jeda 0.
"""

from __future__ import annotations

JUDUL_PANDUAN = "📌 *Panduan / Langkah Selanjutnya:*"
BARIS_SEMUA_PERINTAH = "*Lihat semua perintah:* bantuan"


def _panduan(*baris: str, semua_perintah: bool = True) -> str:
    """Bagian panduan: judul ber-📌, langkah bernomor (1. 2. 3.), keterangan/contoh berpoin.

    Baris yang diawali "- " menjadi poin menjorok di bawah langkah sebelumnya
    (spasi di depan tidak selalu ditampilkan WhatsApp, tidak masalah).
    """
    isi = [b for b in baris if b != ""]
    if semua_perintah:
        isi.append(BARIS_SEMUA_PERINTAH)
    hasil, nomor = [], 0
    for b in isi:
        if b.startswith("- "):
            hasil.append("  " + b)
        else:
            nomor += 1
            hasil.append(f"{nomor}. {b}")
    return JUDUL_PANDUAN + "\n" + "\n".join(hasil)


def _gabung(*bagian: str) -> str:
    return "\n\n".join(b.strip("\n") for b in bagian if b)


def _daftar(poin: list[str]) -> str:
    return "\n".join(f"- {x}" for x in poin)


def _daftar_galon(items: list[dict], indent: str = "  ") -> str:
    return "\n".join(f"{indent}- {it['merk']} × {it['jumlah']}" for it in items)


def _total_galon(items: list[dict]) -> int:
    return sum(int(it["jumlah"]) for it in items)


def _status_label(status: str) -> str:
    return "Sudah Dikirim" if status == "sudah dikirim" else "Belum Dikirim"


def _rincian(p: dict) -> str:
    return "\n".join([
        f"- *Nama Pembeli:* {p['nama_pembeli']}",
        f"- *Nama Kos:* {p['nama_kos']}",
        f"- *No. Kamar:* {p['no_kamar']}",
        "- *Daftar Galon:*",
        _daftar_galon(p["items"]),
        f"- *Total:* {_total_galon(p['items'])} galon",
        f"- *Status:* {_status_label(p['status'])}",
    ])


def _ringkas_satu_baris(p: dict) -> str:
    """Satu pesanan di daftar antrean (bagian antrean: format & emoji dibiarkan)."""
    galon = ", ".join(f"{it['merk']} × {it['jumlah']}" for it in p["items"])
    return (f"*#{p['id_pesanan']} · {p['nama_pembeli']}*\n"
            f"🏠 {p['nama_kos']} – Kamar {p['no_kamar']}\n"
            f"💧 {galon}")


# ------------------------------------------------------------- 1. dicatat
def teks_jeda(detik: int) -> str:
    menit, sisa = divmod(int(detik), 60)
    if menit and sisa:
        return f"{menit} menit {sisa} detik"
    return f"{menit} menit" if menit else f"{sisa} detik"


def _info_jeda(kalimat: str, *pilihan: str) -> str:
    """Blok info untuk balasan yang ditahan dulu sebelum disimpan permanen."""
    return "\n".join([f"⏳ *Info:* {kalimat}", "- *Sudah benar:* biarkan saja, atau ketik ya",
                      *(f"- {x}" for x in pilihan)])


def pesanan_dicatat(p: dict, jeda_detik: int = 0, perubahan: list[str] | None = None) -> str:
    n = p["id_pesanan"]
    bagian = [f"✅ *PESANAN #{n} DICATAT — GLUKGALON*"]
    if perubahan:
        bagian.append("*Sudah dikoreksi:*\n" + _daftar(perubahan))
    bagian.append(_rincian(p))
    if jeda_detik:
        bagian.append(_info_jeda(
            f"pesanan disimpan otomatis dalam {teks_jeda(jeda_detik)}.",
            "*Ada yang salah:* ketik ubah, contoh: ubah kamar 8 jumlah 3",
            "*Tidak jadi:* ketik batal",
        ))
    bagian.append(_panduan(
        f"*Jika masih ada yang keliru, ketik:* ubah {n} [data yang benar]",
        f"- *Contoh:* ubah {n} kamar 8 jumlah 3",
        f"*Jika galon sudah diantar, ketik:* sudah {n} atau sudah {_terbilang_kecil(n)}",
        f"- *Lebih dari satu:* sudah {n}, {n + 1}",
    ))
    return _gabung(*bagian)


# ------------------------------------------------ 1a. ditahan sebelum disimpan
def pesanan_ditahan(n: int, d: dict, jeda_detik: int, perubahan: list[str] | None = None) -> str:
    """Human-in-the-loop tanpa balasan tambahan: hasil bacaan AI tampil, disimpan setelah jeda."""
    p = {**d, "id_pesanan": n, "status": "belum dikirim"}
    return pesanan_dicatat(p, jeda_detik, perubahan)


def koreksi_pakai_ubah(n: int, teks: str) -> str:
    """v8.2: potongan koreksi tanpa "ubah" tidak lagi menimpa data yang sedang ditahan."""
    return _gabung(
        "ℹ️ *KOREKSI PERLU DIAWALI \"UBAH\"*",
        f"Pesanan #{n} belum diubah. Pesan ini tidak dibaca sebagai pesanan baru karena datanya belum lengkap.",
        _panduan(
            f"*Untuk mengoreksi pesanan #{n}, ketik:* ubah {_potong(teks, 60)}",
            f"- *Atau dengan nomor:* ubah {n} {_potong(teks, 60)}",
            "*Untuk pesanan baru, sebutkan nama, kos, kamar, merk & jumlah, contoh:*",
            "- sherlly kamar 5 kos pb 2 aqua",
        ),
    )


def ubah_tanpa_nomor() -> str:
    """"ubah kamar 8" saat tidak ada data yang ditahan -> nomor pesanan wajib disebut."""
    return _gabung(
        "ℹ️ *TIDAK ADA PESANAN YANG MENUNGGU DISIMPAN*",
        _panduan(
            "*Untuk mengubah pesanan yang sudah tersimpan, ketik:* ubah [nomor pesanan] [data yang benar]",
            "- *Contoh:* ubah 7 kamar 8 jumlah 3",
            "*Lihat nomor pesanan yang aktif, ketik:* antrean",
        ),
    )


def tidak_ada_yang_ditahan() -> str:
    return _gabung(
        "ℹ️ *TIDAK ADA DATA YANG MENUNGGU DISIMPAN*",
        _panduan("*Untuk mencatat pesanan, kirim chat pesanannya, contoh:* sherlly kamar 5 kos pb 2 aqua"),
    )


def disimpan_sekarang() -> str:
    return _gabung(
        "✅ *DATA DISIMPAN — GLUKGALON*",
        _panduan("*Lihat antrean, ketik:* antrean"),
    )


# --------------------------------------------------------- 2. klarifikasi
def minta_klarifikasi(poin: list[str], pesan_asli: str, contoh: str | None = None) -> str:
    daftar = _daftar(poin) or "- Data pesanan belum lengkap."
    contoh = contoh or "sherlly kamar 5 kos pb 3 le minerale"
    return _gabung(
        "❓ *PERLU KLARIFIKASI — GLUKGALON*",
        f"*Pesan Ibu:*\n_\"{_potong(pesan_asli, 160)}\"_",
        "*Pesanan belum dicatat karena:*\n" + daftar,
        _panduan(
            "*Balas dengan data yang kurang, contoh:* kamar 5, jumlah 3",
            f"*Atau kirim ulang pesanan lengkap, contoh:* {contoh}",
            "*Untuk membatalkan pesanan ini, ketik:* batal",
        ),
    )


def klarifikasi_masih_menunggu(poin: list[str], pesan_asli: str) -> str:
    """v8.3: pertanyaan balik saat klarifikasi -> pesanan TETAP belum dicatat."""
    return _gabung(
        "❓ *PESANAN MASIH MENUNGGU KLARIFIKASI*",
        f"*Pesan Ibu:*\n_\"{_potong(pesan_asli, 160)}\"_",
        "*Pesanan belum dicatat karena:*\n" + (_daftar(poin) or "- Data pesanan belum lengkap."),
        _panduan(
            "*Balas dengan jawabannya, contoh:* kamar 5, jumlah 3",
            "*Atau kirim ulang pesanan lengkap, contoh:* sherlly kamar 5 kos pb 3 le minerale",
            "*Untuk membatalkan pesanan ini, ketik:* batal",
        ),
    )


def daftar_merk(merk: list[str], poin: list[str] | None = None, pesan_asli: str | None = None) -> str:
    """Jawaban "daftar galon apa aja?". Jika ada draf klarifikasi, draf tetap menunggu."""
    bagian = [
        "💧 *DAFTAR MERK GALON YANG DIKENALI*",
        ", ".join(merk),
        "Merk lain tetap boleh dicatat. Jika belum dikenali, GlukGalon akan bertanya dulu.",
    ]
    if pesan_asli:
        bagian.append(f"*Pesanan yang masih menunggu klarifikasi:*\n_\"{_potong(pesan_asli, 160)}\"_\n"
                      + (_daftar(poin or []) or "- Data pesanan belum lengkap."))
        bagian.append(_panduan(
            "*Jika data pesanan sudah benar, balas:* iya, benar",
            "*Atau kirim ulang pesanan dengan merk lain, contoh:* sherlly kamar 5 kos pb 3 aqua",
            "*Untuk membatalkan pesanan ini, ketik:* batal",
        ))
    else:
        bagian.append(_panduan("*Untuk mencatat pesanan, contoh:* sherlly kamar 5 kos pb 2 aqua"))
    return _gabung(*bagian)


def klarifikasi_ubah(id_pesanan: int, poin: list[str]) -> str:
    return _gabung(
        f"❓ *PERUBAHAN #{id_pesanan} BELUM DISIMPAN*",
        "*Bagian yang belum jelas:*\n" + _daftar(poin),
        _panduan(
            "*Tulis ulang perubahan dengan menyebut nama datanya, contoh:*",
            f"- ubah {id_pesanan} kamar 8",
            f"- ubah {id_pesanan} jumlah 3",
            f"- ubah {id_pesanan} aqua 2 le minerale 1",
        ),
    )


# -------------------------------------------------------------- 3. ubah
def pesanan_diubah(p: dict, perubahan: list[str], jeda_detik: int = 0) -> str:
    n = p["id_pesanan"]
    ubah = _daftar(perubahan) if perubahan else "- (tidak ada data yang berbeda)"
    return _gabung(
        f"✏️ *PESANAN #{n} DIPERBARUI — GLUKGALON*",
        "*Yang diubah:*\n" + ubah,
        "*Data terbaru:*\n" + _rincian(p),
        _info_jeda(
            f"perubahan disimpan otomatis dalam {teks_jeda(jeda_detik)}.",
            f"*Masih salah:* ketik ubah {n} [data yang benar]",
            "*Tidak jadi diubah:* ketik batal",
        ) if jeda_detik else "",
        _panduan(
            *([] if jeda_detik else [f"*Jika masih salah, ketik:* ubah {n} [data yang benar]"]),
            f"*Jika galon sudah diantar, ketik:* sudah {n}",
        ),
    )


# -------------------------------------------------------- 4. pengingat
def pengingat(antrean: list[dict], jam: str) -> str:
    total = sum(_total_galon(p["items"]) for p in antrean)
    daftar = "\n\n".join(_ringkas_satu_baris(p) for p in antrean)
    contoh = antrean[0]["id_pesanan"]
    contoh2 = ", ".join(str(p["id_pesanan"]) for p in antrean[:2])
    return _gabung(
        f"⏰ *PENGINGAT ANTAR GALON — {jam}*",
        f"📋 *Antrean:* {len(antrean)} pesanan ({total} galon) belum diantar",
        daftar,
        _panduan(
            f"*Jika sudah diantar, ketik:* sudah {contoh}",
            *([f"- *Beberapa sekaligus:* sudah {contoh2}"] if len(antrean) > 1 else []),
            "*Ubah durasi pengingat:* ingatkan [1–60] menit",
            "*Info:* pengingat berhenti otomatis kalau antrean sudah kosong.",
        ),
    )


# --------------------------------------------------------- 5. sudah kirim
def konfirmasi_sudah(hasil: dict[str, list[int]], sisa: list[dict], jeda_detik: int = 0,
                     semua: bool = False) -> str:
    bagian = []
    if hasil["berhasil"]:
        nomor = ", ".join(f"#{n}" for n in hasil["berhasil"])
        bagian.append(f"🚚 *PENGANTARAN SELESAI — GLUKGALON*\n\n*Status:* {nomor} → Sudah Dikirim")
    elif semua:
        bagian.append("⚠️ *TIDAK ADA STATUS YANG BERUBAH*\n\nTidak ada galon yang belum diantar.")
    else:
        bagian.append("⚠️ *TIDAK ADA STATUS YANG BERUBAH*")
    catatan = []
    if hasil["sudah_sebelumnya"]:
        catatan.append("Sudah ditandai terkirim sebelumnya: "
                       + ", ".join(f"#{n}" for n in hasil["sudah_sebelumnya"]))
    if hasil["tidak_ada"]:
        catatan.append("Nomor tidak ditemukan: " + ", ".join(f"#{n}" for n in hasil["tidak_ada"]))
    if catatan:
        bagian.append("*Catatan:*\n" + _daftar(catatan))

    if sisa:
        bagian.append(f"📋 *Sisa antrean:* {len(sisa)} pesanan\n\n"
                      + "\n\n".join(_ringkas_satu_baris(p) for p in sisa))
    else:
        bagian.append("*Antrean kosong:* semua galon sudah diantar.")

    if hasil["berhasil"] and jeda_detik:
        bagian.append(_info_jeda(
            f"{nomor} akan ditandai sudah diantar dalam {teks_jeda(jeda_detik)}.",
            "*Salah nomor:* ketik batal, lalu kirim ulang dengan nomor yang benar",
        ))

    panduan = ["*Ada pembeli baru?* Kirim saja chat pesanannya kapan pun.",
               "- *Contoh:* sherlly kamar 5 kos pb 2 aqua"]
    if hasil["tidak_ada"]:
        panduan.append("*Cek nomor yang benar, ketik:* antrean")
    if sisa:
        panduan.append(f"*Tandai sisa antrean, ketik:* sudah {sisa[0]['id_pesanan']}")
    return _gabung(*bagian, _panduan(*panduan))


# --------------------------------------------------------- 6. AI error
def ai_tidak_tersedia(pesan_asli: str) -> str:
    return _gabung(
        "⚠️ *LAYANAN AI GLUKGALON SEDANG SIBUK*",
        "Maaf Bu, layanan AI GlukGalon sedang gangguan sementara (sibuk/limit/tidak merespons).",
        f"*Pesan ini belum tercatat:*\n_\"{_potong(pesan_asli, 160)}\"_",
        _panduan(
            "*Tunggu dulu:* sekitar 1–2 menit.",
            "*Kirim ulang:* pesan pesanan tadi (salin & tempel saja).",
            "*Kasir sedang ramai?* Catat dulu di kertas supaya tidak terlewat.",
            "*Info:* perintah sudah, antrean, dan ingatkan tetap bisa dipakai karena tidak memakai AI.",
        ),
    )


# --------------------------------------------------------- tambahan
def antrean(daftar: list[dict]) -> str:
    if not daftar:
        return _gabung(
            "📋 *ANTREAN GLUKGALON*",
            "Antrean kosong. Semua galon sudah diantar.",
            _panduan("*Ada pembeli baru?* Kirim saja chat pesanannya kapan pun.",
                     "- *Contoh:* sherlly kamar 5 kos pb 2 aqua"),
        )
    total = sum(_total_galon(p["items"]) for p in daftar)
    return _gabung(
        f"📋 *ANTREAN GLUKGALON* — {len(daftar)} pesanan ({total} galon)",
        "\n\n".join(_ringkas_satu_baris(p) for p in daftar),
        _panduan(f"*Tandai sudah diantar, ketik:* sudah {daftar[0]['id_pesanan']}",
                 f"*Perbaiki data, ketik:* ubah {daftar[0]['id_pesanan']} [data yang benar]"),
    )


def bantuan(nama_warung: str) -> str:
    return _gabung(
        f"🤖 *GLUKGALON — Asisten Galon {nama_warung}*",
        "Yang bisa Ibu kirim:",
        "*Catat pesanan* (bebas, satu pesan)\n- sherlly kamar 5 kos pb 2 le minerale",
        "*Koreksi sebelum tersimpan* (1 menit 30 detik)\n- ubah kamar 8 jumlah 3  atau  batal",
        "*Ubah pesanan*\n- ubah 7 kamar 8 jumlah 3",
        "*Tandai sudah diantar*\n- sudah 7  atau  sudah 7, 8  atau  sudah semua",
        "*Lihat antrean*\n- antrean",
        "*Atur durasi pengingat*\n- ingatkan [1–60] menit",
        _panduan("Mulai saja dengan mengirim pesanan pertama hari ini.", semua_perintah=False),
    )


def bukan_pesanan(pesan_asli: str) -> str:
    return _gabung(
        "🤔 *PESAN TIDAK DIKENALI SEBAGAI PESANAN*",
        f"_\"{_potong(pesan_asli, 120)}\"_",
        _panduan(
            "*Untuk mencatat pesanan, sebutkan nama, kos, kamar, merk & jumlah, contoh:*",
            "- sherlly kamar 5 kos pb 2 aqua",
        ),
    )


def nomor_tidak_ditemukan(id_pesanan: int) -> str:
    return _gabung(
        f"⚠️ *PESANAN #{id_pesanan} TIDAK DITEMUKAN*",
        _panduan("*Lihat nomor pesanan yang aktif, ketik:* antrean",
                 "- Lalu ulangi perintah dengan nomor yang benar."),
    )


def format_perintah_salah(perintah: str) -> str:
    contoh = {
        "sudah": ("sudah [nomor pesanan]", "sudah 7  ·  sudah tujuh  ·  sudah 7, 8"),
        "ubah": ("ubah [nomor pesanan] [data baru]", "ubah 7 kamar 8 jumlah 3  ·  ubah tujuh merk aqua"),
        "interval": ("ingatkan [1–60] menit", None),
    }[perintah]
    nama_tampil = {"interval": "ingatkan"}.get(perintah, perintah)
    return _gabung(
        f"⚠️ *FORMAT PERINTAH \"{nama_tampil.upper()}\" BELUM LENGKAP*",
        _panduan(f"*Gunakan format:* {contoh[0]}",
                 *([f"- *Contoh:* {contoh[1]}"] if contoh[1] else [])),
    )


def _teks_jam(jam_buka: int, jam_tutup: int) -> str:
    return "24 jam" if jam_buka == jam_tutup else f"{jam_buka:02d}.00–{jam_tutup:02d}.00"


def interval_diatur(menit: int, lama: int = 0, berikutnya=None, jumlah_antrean: int = 0,
                    jam_buka: int = 0, jam_tutup: int = 0) -> str:
    return _gabung(
        "✅ *DURASI PENGINGAT BERHASIL DIUBAH*",
        f"*Durasi baru:* pengingat dikirim setiap {menit} menit.",
        _panduan(
            "*Ubah durasi:* ingatkan [1–60] menit",
            "*Lihat antrean:* antrean",
            "*Tandai sudah diantar:* sudah [nomor pesanan]",
            "*Catat pesanan baru:* langsung kirim chat pesanannya",
        ),
    )


def interval_di_luar_rentang(nilai: int, sekarang_menit: int) -> str:
    return _gabung(
        "⚠️ *DURASI PENGINGAT TIDAK DIUBAH*",
        f"Durasi {nilai} menit di luar batas. Durasi yang bisa dipakai adalah 1 sampai 60 menit.",
        f"*Durasi saat ini tetap:* setiap {sekarang_menit} menit.",
        _panduan("*Kirim ulang, ketik:* ingatkan [1–60] menit"),
    )


def info_interval(menit: int, jam_buka: int, jam_tutup: int) -> str:
    return _gabung(
        "⏱️ *DURASI PENGINGAT — GLUKGALON*",
        f"*Durasi saat ini:* setiap {menit} menit, pada jam buka ({_teks_jam(jam_buka, jam_tutup)}) "
        "dan hanya jika ada galon yang belum diantar.",
        _panduan("*Untuk mengubah durasi, ketik:* ingatkan [1–60] menit"),
    )


def dibatalkan(daftar: list[str] | None = None, masih: list[str] | None = None) -> str:
    isi = ("*Yang dibatalkan:*\n" + _daftar(daftar)) if daftar else \
        "Tidak ada pesanan atau perubahan yang sedang menunggu disimpan."
    return _gabung(
        "🗑️ *DIBATALKAN — GLUKGALON*",
        isi,
        ("*Masih menunggu disimpan otomatis:*\n" + _daftar(masih)) if masih else "",
        _panduan("*Kirim pesanan baru kapan saja, contoh:* sherlly kamar 5 kos pb 2 aqua"),
    )


# --------------------------------------------------------- util
def _potong(teks: str, n: int) -> str:
    teks = " ".join((teks or "").split())
    return teks if len(teks) <= n else teks[: n - 1] + "…"


_SATUAN_KATA = ["nol", "satu", "dua", "tiga", "empat", "lima", "enam", "tujuh",
                "delapan", "sembilan", "sepuluh", "sebelas"]


def _terbilang_kecil(n: int) -> str:
    if n < 12:
        return _SATUAN_KATA[n]
    if n < 20:
        return f"{_SATUAN_KATA[n - 10]} belas"
    if n < 100:
        puluh, sisa = divmod(n, 10)
        return f"{_SATUAN_KATA[puluh]} puluh" + (f" {_SATUAN_KATA[sisa]}" if sisa else "")
    return str(n)
