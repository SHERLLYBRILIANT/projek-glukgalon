"""Deteksi perintah & validasi aturan bisnis TANPA AI (deterministik).

Bagian ini sengaja tidak memakai LLM supaya aturan penting selalu konsisten:
- "sudah" hanya perintah jika DIIKUTI LANGSUNG nomor pesanan saja.
- "ubah <nomor> <data>" dengan nomor angka/terbilang.
- "ubah <data>" tanpa nomor (mis. "ubah kamar 8") -> koreksi data yang ditahan paling akhir.
- deteksi angka ambigu (kamar vs jumlah).
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from .angka import (ambil_daftar_angka, normalisasi_angka_str, normalisasi_jumlah,
                    parse_angka_dari, tokenize)

# ------------------------------------------------------------------ perintah
KATA_SUDAH = r"(?:sudah|sdh|udah|udh|sudh)"
# kata pengisi yang boleh ada di antara "sudah" dan nomor: "sudah diantar 7", "sudah no 7"
KATA_ISI = {"diantar", "diantarkan", "antar", "dikirim", "kirim", "terkirim", "pesanan",
            "no", "nomor", "nomer", "order", "id"}

RE_SUDAH = re.compile(rf"^\s*{KATA_SUDAH}\b(?P<sisa>.*)$", re.I | re.S)
RE_UBAH = re.compile(r"^\s*(?:ubah|ganti|edit|koreksi|revisi)\b(?P<sisa>.*)$", re.I | re.S)
RE_ANTREAN = re.compile(r"^\s*(?:antrean|antrian|cek|list|daftar|status)\s*[.!?]*\s*$", re.I)
RE_BANTUAN = re.compile(r"^\s*(?:bantuan|help|menu|panduan|\?|halo|hai|hi|p|ping|tes|test)\s*[.!?]*\s*$", re.I)
# "ingatkan 15 menit", "ingatkan lima", "pengingat tiap sepuluh menit", "atur pengingat 1 jam"
RE_INTERVAL = re.compile(
    r"^\s*(?:atur|set|ubah|ganti)?\s*(?:pengingat|ingatkan)\b"
    r"(?:\s+(?:pengingat|ingatkan))?(?P<sisa>.*)$", re.I | re.S)
KATA_ISI_INTERVAL = {"tiap", "setiap", "per", "jadi", "ke", "menjadi", "saya", "aku", "sekali", "durasi"}
SATUAN_MENIT = {"menit", "mnt", "mnit", "m", "min", "mins", "minute", "minutes"}
SATUAN_JAM = {"jam", "j", "hour", "hours"}

KATA_SEMUA = {"semua", "semuanya", "smua", "semua", "all"}
RE_SEMUA_SUDAH = re.compile(r"^\s*(?:semua|semuanya)\s+(?:sudah|sdh|udah)(?:\s+(?:diantar|dikirim|terkirim))?\s*[.!]*\s*$", re.I)

RE_BATAL = re.compile(r"^\s*(?:batal|batalkan|cancel)\s*[.!]*\s*$", re.I)
# "ya" opsional: menyimpan data yang sedang ditahan tanpa menunggu jeda habis
RE_YA = re.compile(
    r"^\s*(?:ya|iya|y|yes|yup|ok|oke|okay|okey|sip|siap|benar|betul|bener|simpan|lanjut|"
    r"nggih|inggih|enggih|injih|iyo|yo|leres)(?:\s+(?:simpan|benar|betul|bener|sudah benar))?"
    r"\s*[.!]*\s*$", re.I)


@dataclass
class Perintah:
    jenis: str  # "sudah" | "sudah_semua" | "sudah_belum_jelas" | "ubah" | "interval" | "antrean" | "bantuan"
    #             | "batal" | "konfirmasi" | "pesanan" | "format_salah"
    nomor: list[int] = field(default_factory=list)
    sisa: str = ""
    perintah_asal: str = ""


def kenali_perintah(teks: str) -> Perintah:
    teks = (teks or "").strip()

    if RE_BATAL.match(teks):
        return Perintah("batal")
    if RE_YA.match(teks):
        return Perintah("konfirmasi")
    if RE_SEMUA_SUDAH.match(teks):
        return Perintah("sudah_semua")
    if RE_ANTREAN.match(teks):
        return Perintah("antrean")
    if RE_BANTUAN.match(teks):
        return Perintah("bantuan")

    m = RE_INTERVAL.match(teks)
    if m:
        tokens = [t for t in tokenize(m.group("sisa")) if t not in KATA_ISI_INTERVAL and t != "="]
        if not tokens:
            return Perintah("interval_info")
        nilai, pakai = parse_angka_dari(tokens, 0)
        sisa_tok = tokens[pakai:]
        if nilai is not None and all(t in SATUAN_MENIT | SATUAN_JAM for t in sisa_tok):
            if any(t in SATUAN_JAM for t in sisa_tok):
                nilai *= 60
            return Perintah("interval", nomor=[nilai])
        # mis. "ingatkan limo menit" (bahasa daerah) -> dibaca AI
        return Perintah("format_salah", perintah_asal="interval", sisa=m.group("sisa").strip())

    m = RE_SUDAH.match(teks)
    if m:
        tokens = [t for t in tokenize(m.group("sisa")) if t not in KATA_ISI]
        if not tokens:
            return Perintah("format_salah", perintah_asal="sudah")
        if set(tokens) <= KATA_SEMUA:
            return Perintah("sudah_semua")
        nomor = ambil_daftar_angka(" ".join(tokens))
        if nomor:
            return Perintah("sudah", nomor=nomor)
        # "sudah dibayar sherlly 5, kos pb le mineral" -> jelas pesanan baru
        if set(tokens) & (_KATA_MERK | {"kos", "kost", "kosan", "kamar", "kmr"}):
            return Perintah("pesanan")
        # mis. "sudah loro karo telu" (bahasa daerah) -> biar AI yang memutuskan
        return Perintah("sudah_belum_jelas", sisa=m.group("sisa").strip())

    m = RE_UBAH.match(teks)
    if m:
        sisa = m.group("sisa").strip().lstrip("#").strip()
        tokens = tokenize(sisa)
        # buang kata "pesanan/no/nomor" di depan nomor
        while tokens and tokens[0] in {"pesanan", "no", "nomor", "nomer", "order"}:
            tokens.pop(0)
        nilai, pakai = parse_angka_dari(tokens, 0)
        if nilai is None and tokens and tokens[0] in KUNCI_UBAH:
            # "ubah kamar 8 jumlah 3" tanpa nomor -> berlaku ke data yang ditahan paling akhir
            return Perintah("ubah", nomor=[], sisa=sisa.strip(" ,.:-"))
        if nilai is None:
            # mis. "ubah siji kamar wolu" (bahasa daerah) -> dibaca AI; kosong -> contoh format
            return Perintah("format_salah", perintah_asal="ubah", sisa=sisa if len(tokens) > 1 else "")
        # potong teks asli setelah token nomor
        data_baru = _sisa_setelah_token(sisa, tokens[:pakai])
        if not data_baru.strip(" ,.:-"):
            return Perintah("format_salah", perintah_asal="ubah")
        return Perintah("ubah", nomor=[nilai], sisa=data_baru.strip(" ,.:-"))

    return Perintah("pesanan")


def _sisa_setelah_token(teks: str, token_nomor: list[str]) -> str:
    pos = 0
    rendah = teks.lower()
    for kata in ("pesanan", "nomor", "nomer", "order", "no"):
        if rendah[pos:].lstrip().startswith(kata + " "):
            pos = len(rendah) - len(rendah[pos:].lstrip()) + len(kata)
            break
    for tok in token_nomor:
        idx = rendah.find(tok, pos)
        if idx < 0:
            break
        pos = idx + len(tok)
    return teks[pos:]


# ------------------------------------------------------------------ merk
MERK_DIKENAL = {
    "le minerale": "Le Minerale", "le mineral": "Le Minerale", "leminerale": "Le Minerale",
    "lemineral": "Le Minerale", "le min": "Le Minerale", "lemin": "Le Minerale", "le": "Le Minerale",
    "aqua": "Aqua", "akua": "Aqua",
    "cleo": "Cleo", "club": "Club", "vit": "VIT", "ades": "Ades", "prima": "Prima",
    "nestle": "Nestlé Pure Life", "pure life": "Nestlé Pure Life", "oasis": "Oasis",
    "santri": "Santri", "crystalline": "Crystalline", "isi ulang": "Isi Ulang",
    "total": "Total", "amidis": "Amidis",
}
_KATA_MERK = {w for k in MERK_DIKENAL for w in k.split()}


def rapikan_merk(merk: str) -> str:
    kunci = " ".join((merk or "").lower().split())
    if kunci in MERK_DIKENAL:
        return MERK_DIKENAL[kunci]
    return " ".join(w.capitalize() for w in kunci.split())


# ------------------------------------------------------------------ ambigu
LABEL_KAMAR = {"kamar", "kmr", "km", "no", "nomor", "nomer", "room", "kmar"}
LABEL_JUMLAH = {"jumlah", "jml", "qty", "sebanyak", "x"}
SATUAN_JUMLAH = {"galon", "gln", "biji", "buah", "pcs", "x", "botol"}


def angka_ambigu(teks: str, merk_tambahan: list[str] | None = None) -> list[str]:
    """Cari angka tanpa label yang tidak menempel ke merk.

    Mengembalikan daftar angka (sebagai teks) yang ambigu jika jumlahnya >= 2.
    Contoh: "sherlly 5, 3 kos pb le mineral" -> ["5", "3"].
    """
    kata_merk = set(_KATA_MERK)
    for m in merk_tambahan or []:
        kata_merk.update(t for t in tokenize(m) if not t.isdigit())

    tokens = tokenize(teks)
    # pisahkan "2x" -> "2", "x"
    tok2: list[str] = []
    for t in tokens:
        m = re.fullmatch(r"(\d+)x", t)
        if m:
            tok2 += [m.group(1), "x"]
        else:
            tok2.append(t)
    tokens = tok2

    def kata_sekitar(idx: int) -> str:
        return tokens[idx] if 0 <= idx < len(tokens) else ""

    ambigu: list[str] = []
    i = 0
    while i < len(tokens):
        nilai, pakai = parse_angka_dari(tokens, i)
        if nilai is None:
            i += 1
            continue
        sebelum = kata_sekitar(i - 1)
        sesudah_idx = i + pakai
        sesudah = kata_sekitar(sesudah_idx)
        # lompati koma saat melihat tetangga merk: "le mineral, 2"
        sebelum_nk = kata_sekitar(i - 2) if sebelum == "," else sebelum
        sesudah_nk = kata_sekitar(sesudah_idx + 1) if sesudah == "," else sesudah
        berlabel = (sebelum in LABEL_KAMAR or sebelum in LABEL_JUMLAH
                    or sesudah in SATUAN_JUMLAH or sebelum == "x")
        menempel_merk = (sesudah in kata_merk or sesudah_nk in kata_merk
                         or sebelum in kata_merk or sebelum_nk in kata_merk)
        if not berlabel and not menempel_merk:
            ambigu.append(str(nilai))
        i += pakai
    return ambigu if len(ambigu) >= 2 else []


# ------------------------------------------------------------------ hasil LLM
@dataclass
class HasilValidasi:
    lengkap: bool
    data: dict
    poin_kurang: list[str]


def validasi_pesanan(data: dict, teks_asli: str, cek_heuristik: bool = True) -> HasilValidasi:
    """Normalisasi jawaban LLM + cek kelengkapan & ambiguitas."""
    nama = str(data.get("nama_pembeli") or "").strip()
    kos = str(data.get("nama_kos") or "").strip()
    kos = re.sub(r"^(kos|kost|kosan)\s+", "", kos, flags=re.I).strip()
    kamar = normalisasi_angka_str(data.get("no_kamar"))
    items_mentah = data.get("items") or []

    items: list[dict] = []
    jumlah_kosong: list[str] = []
    for it in items_mentah:
        if not isinstance(it, dict):
            continue
        merk = rapikan_merk(str(it.get("merk") or ""))
        jumlah = normalisasi_jumlah(it.get("jumlah"))
        if not merk:
            continue
        if jumlah is None:
            jumlah_kosong.append(merk)
            continue
        # gabungkan merk yang sama
        for lama in items:
            if lama["merk"] == merk:
                lama["jumlah"] += jumlah
                break
        else:
            items.append({"merk": merk, "jumlah": jumlah})

    poin: list[str] = []
    if data.get("ambigu"):
        alasan = str(data.get("alasan_ambigu") or "").strip()
        poin.append(alasan or "Ada data yang ambigu.")
    if cek_heuristik and not data.get("ambigu"):
        angka = angka_ambigu(teks_asli, [it["merk"] for it in items] + jumlah_kosong)
        if angka:
            poin.append(f"Angka {' dan '.join(angka)} tidak berlabel: mana nomor kamar, "
                        "mana jumlah galon?")
    ada_ambigu = bool(poin)
    if not nama:
        poin.append("Nama pembeli belum ada.")
    if not kos:
        poin.append("Nama kos belum ada.")
    if not kamar and not ada_ambigu:
        poin.append("Nomor kamar belum ada.")
    if not items and not jumlah_kosong:
        poin.append("Merk galon belum disebut.")
    for merk in ([] if ada_ambigu else jumlah_kosong):
        poin.append(f"Jumlah galon {merk} belum disebut.")

    bersih = {"nama_pembeli": _rapikan_nama(nama), "nama_kos": _rapikan_kos(kos),
              "no_kamar": kamar, "items": items}
    return HasilValidasi(lengkap=not poin, data=bersih, poin_kurang=poin)


def _rapikan_nama(nama: str) -> str:
    return " ".join(w if w.isupper() and len(w) > 1 else w.capitalize() for w in nama.split())


def _rapikan_kos(kos: str) -> str:
    # singkatan pendek (pb, ab) jadi kapital semua; lainnya Title Case
    return " ".join(w.upper() if len(w) <= 3 and w.isalpha() else w.capitalize() for w in kos.split())


# ------------------------------------------------------------------ ubah tanpa AI
KUNCI_UBAH = {
    "nama": "nama_pembeli", "pembeli": "nama_pembeli",
    "kos": "nama_kos", "kost": "nama_kos", "kosan": "nama_kos",
    "kamar": "no_kamar", "kmr": "no_kamar",
    "jumlah": "jumlah", "jml": "jumlah",
    "merk": "merk", "merek": "merk",
}


def parse_ubah_sederhana(instruksi: str) -> dict | None:
    """Parse "kamar 8 jumlah 3", "merk aqua", "nama dina kos melati".

    Mengembalikan dict perubahan, atau None jika kalimat terlalu bebas
    (diserahkan ke Gemini).
    """
    kata = re.findall(r"[^\s,;:]+", instruksi.lower())
    if not kata or kata[0] not in KUNCI_UBAH:
        return None
    hasil: dict[str, str] = {}
    kunci = None
    nilai: list[str] = []
    for k in kata + ["<akhir>"]:
        if k in KUNCI_UBAH or k == "<akhir>":
            if kunci:
                if not nilai or kunci in hasil:
                    return None
                hasil[kunci] = " ".join(nilai)
            kunci = KUNCI_UBAH.get(k)
            nilai = []
        else:
            nilai.append(k)
    out: dict = {}
    for k, v in hasil.items():
        if k == "no_kamar":
            out[k] = normalisasi_angka_str(v)
        elif k == "jumlah":
            j = normalisasi_jumlah(v)
            if j is None:
                return None
            out[k] = j
        elif k == "merk":
            out[k] = rapikan_merk(v)
        elif k == "nama_pembeli":
            out[k] = _rapikan_nama(v)
        else:
            out[k] = _rapikan_kos(re.sub(r"^(kos|kost)\s+", "", v))
    return out
