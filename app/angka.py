"""Konversi angka terbilang Bahasa Indonesia ke integer.

Contoh:
    >>> kata_ke_angka("dua belas")
    12
    >>> ambil_daftar_angka("tujuh dan delapan")
    [7, 8]
"""

from __future__ import annotations

import re

SATUAN = {
    "nol": 0, "kosong": 0,
    "satu": 1, "se": 1, "esa": 1,
    "dua": 2, "tiga": 3, "empat": 4, "lima": 5,
    "enam": 6, "tujuh": 7, "delapan": 8, "sembilan": 9,
}
KHUSUS = {"sepuluh": 10, "sebelas": 11, "seratus": 100, "seribu": 1000}
PENGALI = {"belas": None, "puluh": 10, "ratus": 100, "ribu": 1000}

# kata yang boleh muncul sebagai pemisah antar-angka
PEMISAH = {"dan", "&", "serta", "sama", "+", ",", "-", "/"}

_TOKEN_RE = re.compile(r"\d+|[a-zA-Z]+|[,&+/#-]")


def tokenize(teks: str) -> list[str]:
    """Pecah teks menjadi token kecil (huruf kecil)."""
    return [t.lower() for t in _TOKEN_RE.findall(teks or "")]


def _adalah_kata_angka(tok: str) -> bool:
    return tok in SATUAN or tok in KHUSUS or tok in PENGALI


def parse_angka_dari(tokens: list[str], i: int) -> tuple[int | None, int]:
    """Coba baca SATU bilangan mulai dari tokens[i].

    Mengembalikan (nilai, jumlah_token_terpakai). Jika tidak ada bilangan,
    mengembalikan (None, 0). Mendukung digit ("12"), terbilang ("dua belas",
    "dua puluh tiga", "seratus lima"), dan awalan "se" ("sepuluh").
    """
    if i >= len(tokens):
        return None, 0
    tok = tokens[i]
    if tok.isdigit():
        return int(tok), 1
    if not (tok in SATUAN or tok in KHUSUS) or tok == "se":
        return None, 0

    total = 0
    sekarang = 0
    j = i
    sebelumnya = None  # jenis token sebelumnya: "satuan" | "pengali" | "khusus"
    while j < len(tokens):
        t = tokens[j]
        if t in KHUSUS:
            if sebelumnya == "satuan":
                break  # "dua sepuluh" -> berhenti di "dua"
            nilai = KHUSUS[t]
            if nilai >= 1000:
                total += 1000
            else:
                sekarang += nilai
            sebelumnya = "khusus"
        elif t in SATUAN and t != "se":
            if sebelumnya == "satuan":
                break  # "tujuh delapan" -> dua bilangan terpisah
            if sebelumnya == "khusus" and sekarang % 100 in (10, 11):
                break  # "sepuluh dua" -> dua bilangan
            sekarang += SATUAN[t]
            sebelumnya = "satuan"
        elif t == "belas":
            if sebelumnya != "satuan":
                break
            satuan = sekarang % 10
            sekarang = sekarang - satuan + 10 + satuan
            sebelumnya = "pengali"
        elif t == "puluh":
            if sebelumnya != "satuan":
                break
            satuan = sekarang % 10
            sekarang = sekarang - satuan + satuan * 10
            sebelumnya = "pengali"
        elif t == "ratus":
            if sebelumnya != "satuan":
                break
            satuan = sekarang % 10
            sekarang = sekarang - satuan + satuan * 100
            sebelumnya = "pengali"
        elif t == "ribu":
            if sebelumnya not in ("satuan", "pengali", "khusus"):
                break
            total += sekarang * 1000
            sekarang = 0
            sebelumnya = "pengali"
        else:
            break
        j += 1

    if j == i:
        return None, 0
    return total + sekarang, j - i


def kata_ke_angka(teks: str) -> int | None:
    """Ubah seluruh teks (angka/terbilang) menjadi int. None jika gagal.

    "7" -> 7, "tujuh" -> 7, "dua belas" -> 12, "aqua" -> None
    """
    tokens = tokenize(teks)
    if not tokens:
        return None
    nilai, pakai = parse_angka_dari(tokens, 0)
    if nilai is None or pakai != len(tokens):
        return None
    return nilai


def ambil_daftar_angka(teks: str) -> list[int] | None:
    """Baca daftar bilangan, mis. "7, 8", "tujuh dan delapan", "7 8 #9".

    Mengembalikan None jika ada token lain selain bilangan & pemisah
    (sehingga "dibayar sherlly 5" TIDAK dianggap daftar nomor).
    """
    tokens = [t for t in tokenize(teks) if t != "#"]
    hasil: list[int] = []
    i = 0
    while i < len(tokens):
        if tokens[i] in PEMISAH:
            i += 1
            continue
        nilai, pakai = parse_angka_dari(tokens, i)
        if nilai is None:
            return None
        hasil.append(nilai)
        i += pakai
    return hasil or None


def normalisasi_angka_str(teks: str | None) -> str:
    """Untuk kolom teks berisi angka (mis. no_kamar).

    "lima" -> "5", "dua belas" -> "12", "5A" -> "5A", "" -> "".
    """
    if teks is None:
        return ""
    teks = str(teks).strip()
    if not teks:
        return ""
    nilai = kata_ke_angka(teks)
    if nilai is not None:
        return str(nilai)
    # buang kata label yang kadang ikut, mis. "kamar 5" / "no. 5"
    bersih = re.sub(r"^(kamar|kmr|km|no\.?|nomor|nomer)\s*", "", teks, flags=re.I).strip()
    nilai = kata_ke_angka(bersih)
    if nilai is not None:
        return str(nilai)
    return bersih[:10]


def normalisasi_jumlah(nilai) -> int | None:
    """Untuk kolom INTEGER jumlah. Menerima int, "3", "tiga"."""
    if nilai is None:
        return None
    if isinstance(nilai, bool):
        return None
    if isinstance(nilai, int):
        return nilai if nilai > 0 else None
    if isinstance(nilai, float):
        return int(nilai) if nilai > 0 else None
    hasil = kata_ke_angka(str(nilai))
    if hasil is None:
        m = re.search(r"\d+", str(nilai))
        hasil = int(m.group()) if m else None
    return hasil if hasil and hasil > 0 else None
