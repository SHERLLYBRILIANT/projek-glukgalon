"""Otak GlukGalon: menerima teks dari pemilik -> balasan WhatsApp.

v7 - kontrol manusia (human-in-the-loop) tanpa menambah balasan:
setiap perubahan data (pesanan baru, ubah, sudah) DITAHAN selama JEDA_SIMPAN_DETIK
(1 menit 30 detik). Selama jeda, hasil bacaan sudah tampil di WhatsApp dan pemilik
bisa mengirim koreksi atau "batal". Jika tidak ada koreksi, data disimpan permanen
secara otomatis tanpa pesan tambahan (hemat kuota Fonnte).

v8.2 - koreksi selama jeda WAJIB diawali "ubah" ("ubah kamar 8" untuk data yang ditahan
paling akhir, atau "ubah 21 kamar 8"). Pesan tanpa "ubah" selalu dibaca sebagai pesanan
baru, sehingga data yang sedang ditahan tidak pernah tertimpa.
"""

from __future__ import annotations

import logging
import threading
import time
from dataclasses import dataclass, field

from . import database as db
from . import scheduler
from . import templates as tpl
from .angka import KHUSUS, SATUAN, tokenize
from .config import normalisasi_nomor, settings
from .llm import Ekstraktor, GeminiEkstraktor, LayananAITidakTersedia
from .parser import (_KATA_MERK, MERK_DIKENAL, kenali_perintah, parse_ubah_sederhana,
                     validasi_pesanan)

log = logging.getLogger("glukgalon.handler")

BATAS_KLARIFIKASI_DETIK = 30 * 60  # draf klarifikasi kedaluwarsa setelah 30 menit
JEDA_SIMPAN_DETIK = 90             # data ditahan 1 menit 30 detik sebelum disimpan permanen


@dataclass
class Draf:
    teks: str
    waktu: float
    dibuat: float = 0.0
    poin: list[str] = field(default_factory=list)   # pertanyaan klarifikasi yang belum dijawab


@dataclass
class PesananTertunda:
    id_pesanan: int          # nomor sudah dipesan (reservasi) agar tidak berubah
    data: dict
    pesan_asli: str
    batas: float
    dibuat: float = 0.0


@dataclass
class UbahTertunda:
    id_pesanan: int
    data: dict
    batas: float
    dibuat: float = 0.0


@dataclass
class SudahTertunda:
    nomor: list[int]
    batas: float
    dibuat: float = 0.0


@dataclass
class Tertunda:
    pesanan: list[PesananTertunda] = field(default_factory=list)
    ubah: list[UbahTertunda] = field(default_factory=list)
    sudah: list[SudahTertunda] = field(default_factory=list)

    def kosong(self) -> bool:
        return not (self.pesanan or self.ubah or self.sudah)


class GlukGalon:
    def __init__(self, ekstraktor: Ekstraktor | None = None):
        self.ekstraktor: Ekstraktor = ekstraktor or GeminiEkstraktor()
        self._draf: dict[int, Draf] = {}            # id_pemilik -> pesan yang menunggu klarifikasi
        self._tertunda: dict[int, Tertunda] = {}    # id_pemilik -> perubahan yang masih dalam jeda
        self._lock = threading.RLock()
        self.jam = time.time                         # bisa diganti di tes
        self._nomor_urut = 0                         # urutan aksi, untuk "batal" yang terakhir

    def _urutan(self) -> int:
        self._nomor_urut += 1
        return self._nomor_urut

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
            self.simpan_yang_jatuh_tempo()
            return self._proses(pemilik["id_pemilik"], teks)

    def _proses(self, id_pemilik: int, teks: str) -> str:
        cmd = kenali_perintah(teks)
        log.info("Perintah terdeteksi: %s | %r", cmd.jenis, teks)

        if cmd.jenis == "sudah_belum_jelas":
            cmd = self._baca_perintah_dengan_ai(teks, cmd)
        elif cmd.jenis == "format_salah" and cmd.sisa:
            cmd = self._baca_perintah_dengan_ai(teks, cmd)
        if isinstance(cmd, str):            # balasan langsung (mis. AI sibuk)
            return cmd

        if cmd.jenis == "sudah":
            return self._sudah(id_pemilik, cmd.nomor)
        if cmd.jenis == "sudah_semua":
            nomor = [p["id_pesanan"] for p in db.antrean_belum_dikirim(id_pemilik)]
            return self._sudah(id_pemilik, nomor, semua=True)
        if cmd.jenis == "ubah":
            if not cmd.nomor:                 # "ubah kamar 8" -> data yang ditahan paling akhir
                return self._ubah_terakhir(id_pemilik, cmd.sisa)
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
            return self._batal(id_pemilik)
        if cmd.jenis == "konfirmasi":   # "ya" tidak wajib; hanya mempercepat penyimpanan
            if self._draf_paling_baru(id_pemilik):
                return self._pesanan(id_pemilik, teks)   # v8.3: "iya" = jawaban klarifikasi
            return self._simpan_sekarang(id_pemilik)
        if cmd.jenis == "format_salah" and cmd.perintah_asal == "ubah" and cmd.sisa \
                and self._ditahan_terakhir(id_pemilik) is not None:
            return self._ubah_terakhir(id_pemilik, cmd.sisa)   # "ubah jadi 3 galon" tanpa nomor
        if cmd.jenis == "format_salah":
            return tpl.format_perintah_salah(cmd.perintah_asal)
        return self._pesanan(id_pemilik, teks)

    # ------------------------------------------------------------ AI untuk perintah
    def _baca_perintah_dengan_ai(self, teks: str, cmd):
        """Perintah sudah/ubah/ingatkan yang tidak terbaca aturan kode (mis. bahasa daerah)."""
        try:
            hasil = self.ekstraktor.pahami_perintah(teks)
        except LayananAITidakTersedia as e:
            log.warning("AI tidak tersedia saat membaca perintah: %s", e)
            if cmd.jenis == "sudah_belum_jelas":
                return tpl.ai_tidak_tersedia(teks)
            return cmd
        jenis = hasil.get("jenis")
        nomor = [int(n) for n in (hasil.get("nomor") or []) if str(n).isdigit() and int(n) > 0]
        menit = hasil.get("menit") or 0
        from .parser import Perintah
        if jenis == "sudah" and nomor:
            return Perintah("sudah", nomor=nomor)
        if jenis == "sudah_semua":
            return Perintah("sudah_semua")
        if jenis == "ubah" and nomor and str(hasil.get("data_baru") or "").strip():
            return Perintah("ubah", nomor=nomor[:1], sisa=str(hasil["data_baru"]).strip())
        if jenis == "ingatkan" and isinstance(menit, int) and menit > 0:
            return Perintah("interval", nomor=[menit])
        if jenis == "pesanan":
            return Perintah("pesanan")       # mis. "sudah dibayar sherlly ..." -> pesanan baru
        if cmd.jenis == "sudah_belum_jelas":
            return Perintah("format_salah", perintah_asal="sudah")   # AI ragu -> tidak menebak
        return cmd                           # tetap format_salah -> tampilkan contoh format

    # ------------------------------------------------------------ jeda simpan
    def _antre(self, id_pemilik: int) -> Tertunda:
        return self._tertunda.setdefault(id_pemilik, Tertunda())

    def simpan_yang_jatuh_tempo(self, paksa_id_pemilik: int | None = None) -> int:
        """Simpan permanen semua perubahan yang jedanya sudah lewat (dipanggil berkala).

        paksa_id_pemilik: simpan semua milik pemilik itu sekarang juga (perintah "ya").
        Mengembalikan jumlah perubahan yang disimpan.
        """
        with self._lock:
            now = self.jam()
            jumlah = 0
            for id_pemilik, t in list(self._tertunda.items()):
                paksa = id_pemilik == paksa_id_pemilik
                for p in [p for p in t.pesanan if paksa or p.batas <= now]:
                    d = p.data
                    db.simpan_pesanan(id_pemilik, d["nama_pembeli"], d["nama_kos"], d["no_kamar"],
                                      d["items"], p.pesan_asli, id_pesanan=p.id_pesanan)
                    t.pesanan.remove(p)
                    jumlah += 1
                    log.info("Pesanan #%s disimpan permanen: %s", p.id_pesanan, d)
                for u in [u for u in t.ubah if paksa or u.batas <= now]:
                    d = u.data
                    db.perbarui_pesanan(u.id_pesanan, d["nama_pembeli"], d["nama_kos"],
                                        d["no_kamar"], d["items"])
                    t.ubah.remove(u)
                    jumlah += 1
                    log.info("Perubahan #%s disimpan permanen: %s", u.id_pesanan, d)
                for s in [s for s in t.sudah if paksa or s.batas <= now]:
                    db.tandai_sudah_dikirim(id_pemilik, s.nomor)
                    t.sudah.remove(s)
                    jumlah += 1
                    log.info("Status sudah dikirim disimpan permanen: %s", s.nomor)
                if t.kosong():
                    self._tertunda.pop(id_pemilik, None)
            return jumlah

    def simpan_semua_sekarang(self) -> int:
        """Dipanggil saat server berhenti agar data yang masih ditahan tidak hilang."""
        with self._lock:
            return sum(self.simpan_yang_jatuh_tempo(paksa_id_pemilik=i) for i in list(self._tertunda))

    def _simpan_sekarang(self, id_pemilik: int) -> str:
        if id_pemilik not in self._tertunda:
            return tpl.tidak_ada_yang_ditahan()
        self.simpan_yang_jatuh_tempo(paksa_id_pemilik=id_pemilik)
        return tpl.disimpan_sekarang()

    def _batal(self, id_pemilik: int) -> str:
        """Batalkan HANYA data terakhir yang masih ditahan (bukan semuanya).

        Contoh: pesanan #22 baru dicatat, lalu "sudah 12" salah ketik -> "batal" hanya
        membatalkan tanda sudah #12; pesanan #22 tetap akan tersimpan.
        """
        t = self._tertunda.get(id_pemilik) or Tertunda()
        kandidat = ([(p.dibuat, f"Pesanan #{p.id_pesanan}", t.pesanan, p) for p in t.pesanan]
                    + [(u.dibuat, f"Perubahan pesanan #{u.id_pesanan}", t.ubah, u) for u in t.ubah]
                    + [(s.dibuat, "Tanda sudah diantar " + ", ".join(f"#{n}" for n in s.nomor), t.sudah, s)
                       for s in t.sudah])
        draf = self._draf.get(id_pemilik)
        if draf:
            kandidat.append((draf.dibuat, "Draf pesanan yang sedang diklarifikasi", None, None))
        if not kandidat:
            return tpl.dibatalkan([])
        _, label, wadah, obj = max(kandidat, key=lambda k: k[0])
        if wadah is None:
            self._draf.pop(id_pemilik, None)
        else:
            wadah.remove(obj)
            if t.kosong():
                self._tertunda.pop(id_pemilik, None)
        masih = ([f"Pesanan #{p.id_pesanan}" for p in t.pesanan]
                 + [f"Perubahan pesanan #{u.id_pesanan}" for u in t.ubah]
                 + ["Tanda sudah diantar " + ", ".join(f"#{n}" for n in s.nomor) for s in t.sudah])
        log.info("Dibatalkan: %s", label)
        return tpl.dibatalkan([label], masih)

    def _tertunda_pesanan(self, id_pemilik: int, id_pesanan: int) -> PesananTertunda | None:
        t = self._tertunda.get(id_pemilik)
        if t:
            for p in t.pesanan:
                if p.id_pesanan == id_pesanan:
                    return p
        return None

    # ------------------------------------------------------------ pesanan
    def _ambil_draf(self, id_pemilik: int) -> Draf | None:
        draf = self._draf.get(id_pemilik)
        if draf and self.jam() - draf.waktu > BATAS_KLARIFIKASI_DETIK:
            self._draf.pop(id_pemilik, None)
            return None
        return draf

    def _pesanan(self, id_pemilik: int, teks: str) -> str:
        draf = self._ambil_draf(id_pemilik)
        lengkap_baru = _tampak_pesanan_lengkap(teks)
        if draf and lengkap_baru:
            draf = None  # pemilik mengirim ulang pesanan lengkap -> proses sebagai pesan baru

        # v8.3: pertanyaan balik (mis. "daftar galonnya apa aja?") BUKAN jawaban klarifikasi.
        # Draf tetap menunggu dan tidak pernah tersimpan dari pertanyaan.
        if not lengkap_baru and _tanya_daftar_merk(teks):
            return tpl.daftar_merk(sorted(set(MERK_DIKENAL.values())),
                                   draf.poin if draf else None, draf.teks if draf else None)
        if draf and _tampak_pertanyaan(teks):
            return tpl.klarifikasi_masih_menunggu(draf.poin, draf.teks)

        # v8.2: pesan tanpa "ubah" TIDAK pernah menimpa data yang ditahan. Jika isinya hanya
        # potongan koreksi (mis. "kamar 8 jumlah 3"), ingatkan pemilik untuk memakai "ubah".
        terakhir = self._ditahan_terakhir(id_pemilik)
        if not draf and terakhir is not None and not lengkap_baru \
                and parse_ubah_sederhana(teks) is not None:
            return tpl.koreksi_pakai_ubah(terakhir.id_pesanan, teks)

        if draf:
            tanya = " ".join(draf.poin)
            teks_llm = (f"PESAN AWAL: {draf.teks}\n"
                        + (f"PERTANYAAN BOT: {tanya}\n" if tanya else "")
                        + f"JAWABAN KLARIFIKASI: {teks}")
            pesan_asli = f"{draf.teks} | klarifikasi: {teks}"
        else:
            teks_llm = teks
            pesan_asli = teks

        try:
            data = self.ekstraktor.ekstrak_pesanan(teks_llm, klarifikasi=bool(draf))
        except LayananAITidakTersedia as e:
            log.warning("AI tidak tersedia: %s", e)
            return tpl.ai_tidak_tersedia(teks)

        if data.get("jenis") == "bukan_pesanan":
            if draf:                         # jawaban tidak menjawab klarifikasi -> draf tetap menunggu
                return tpl.klarifikasi_masih_menunggu(draf.poin, draf.teks)
            return tpl.bukan_pesanan(teks)

        hasil = validasi_pesanan(data, teks, cek_heuristik=not draf)
        if not hasil.lengkap:
            self._draf[id_pemilik] = Draf(teks=pesan_asli, waktu=self.jam(), dibuat=self._urutan(),
                                          poin=hasil.poin_kurang)
            return tpl.minta_klarifikasi(hasil.poin_kurang, pesan_asli)

        self._draf.pop(id_pemilik, None)
        p = PesananTertunda(id_pesanan=db.reservasi_id_pesanan(), data=hasil.data,
                            pesan_asli=pesan_asli, batas=self.jam() + JEDA_SIMPAN_DETIK,
                            dibuat=self._urutan())
        self._antre(id_pemilik).pesanan.append(p)
        log.info("Pesanan #%s ditahan %s detik: %s", p.id_pesanan, JEDA_SIMPAN_DETIK, p.data)
        return tpl.pesanan_ditahan(p.id_pesanan, p.data, JEDA_SIMPAN_DETIK)

    def _draf_paling_baru(self, id_pemilik: int) -> bool:
        """True jika aksi terakhir pemilik adalah pertanyaan klarifikasi yang belum dijawab."""
        draf = self._ambil_draf(id_pemilik)
        if draf is None:
            return False
        t = self._tertunda.get(id_pemilik) or Tertunda()
        lain = [x.dibuat for x in (*t.pesanan, *t.ubah, *t.sudah)]
        return not lain or draf.dibuat > max(lain)

    def _ditahan_terakhir(self, id_pemilik: int) -> PesananTertunda | UbahTertunda | None:
        """Pesanan baru / perubahan yang paling akhir masuk jeda (sasaran "ubah" tanpa nomor)."""
        t = self._tertunda.get(id_pemilik)
        if not t or not (t.pesanan or t.ubah):
            return None
        return max([*t.pesanan, *t.ubah], key=lambda x: x.dibuat)

    def _ubah_terakhir(self, id_pemilik: int, instruksi: str) -> str:
        sasaran = self._ditahan_terakhir(id_pemilik)
        if sasaran is None:
            return tpl.ubah_tanpa_nomor()
        if isinstance(sasaran, PesananTertunda):
            return self._koreksi(id_pemilik, sasaran, instruksi)
        return self._ubah(id_pemilik, sasaran.id_pesanan, instruksi)

    def _koreksi(self, id_pemilik: int, p: PesananTertunda, teks: str) -> str:
        baru = _terapkan_ubah_sederhana(p.data, teks)
        if baru is None:
            teks_llm = f"PESAN AWAL: {p.pesan_asli}\nJAWABAN KLARIFIKASI: {teks}"
            try:
                data = self.ekstraktor.ekstrak_pesanan(teks_llm, klarifikasi=True)
            except LayananAITidakTersedia as e:
                log.warning("AI tidak tersedia saat koreksi: %s", e)
                return tpl.ai_tidak_tersedia(teks)
            hasil = validasi_pesanan(data, teks, cek_heuristik=False)
            if not hasil.lengkap:
                return tpl.klarifikasi_ubah(p.id_pesanan, hasil.poin_kurang)
            baru = hasil.data
        perubahan = _daftar_perubahan(p.data, baru)
        p.data = baru
        p.pesan_asli = f"{p.pesan_asli} | koreksi: {teks}"
        p.batas = self.jam() + JEDA_SIMPAN_DETIK      # jeda dihitung ulang setelah koreksi
        p.dibuat = self._urutan()                      # koreksi = aksi terakhir (untuk "batal")
        return tpl.pesanan_ditahan(p.id_pesanan, p.data, JEDA_SIMPAN_DETIK, perubahan)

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
    def _sudah(self, id_pemilik: int, nomor: list[int], semua: bool = False) -> str:
        hasil = {"berhasil": [], "sudah_sebelumnya": [], "tidak_ada": []}
        sedang_ditahan = {n for s in self._tertunda.get(id_pemilik, Tertunda()).sudah for n in s.nomor}
        for n in dict.fromkeys(nomor):
            p = db.ambil_pesanan(n, id_pemilik)
            if p is None and self._tertunda_pesanan(id_pemilik, n) is None:
                hasil["tidak_ada"].append(n)
            elif (p and p["status"] == db.STATUS_SUDAH) or n in sedang_ditahan:
                hasil["sudah_sebelumnya"].append(n)
            else:
                hasil["berhasil"].append(n)
        if hasil["berhasil"]:
            self._antre(id_pemilik).sudah.append(
                SudahTertunda(nomor=hasil["berhasil"], batas=self.jam() + JEDA_SIMPAN_DETIK,
                              dibuat=self._urutan()))
        sisa = [p for p in db.antrean_belum_dikirim(id_pemilik)
                if p["id_pesanan"] not in hasil["berhasil"] and p["id_pesanan"] not in sedang_ditahan]
        log.info("Sudah %s ditahan %s detik -> %s", nomor, JEDA_SIMPAN_DETIK, hasil)
        return tpl.konfirmasi_sudah(hasil, sisa, jeda_detik=JEDA_SIMPAN_DETIK if hasil["berhasil"] else 0,
                                    semua=semua)

    # ------------------------------------------------------------ ubah
    def _ubah(self, id_pemilik: int, id_pesanan: int, instruksi: str) -> str:
        tertunda = self._tertunda_pesanan(id_pemilik, id_pesanan)
        if tertunda is not None:              # pesanan masih dalam jeda -> koreksi langsung
            return self._koreksi(id_pemilik, tertunda, instruksi)

        lama = db.ambil_pesanan(id_pesanan, id_pemilik)
        if lama is None:
            return tpl.nomor_tidak_ditemukan(id_pesanan)
        t = self._antre(id_pemilik)
        sebelumnya = next((u for u in t.ubah if u.id_pesanan == id_pesanan), None)
        if sebelumnya:                        # ubah lagi sebelum jeda habis -> lanjutkan dari versi itu
            lama = {**lama, **sebelumnya.data}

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
        if sebelumnya:
            t.ubah.remove(sebelumnya)
        t.ubah.append(UbahTertunda(id_pesanan=id_pesanan, data=baru,
                                   batas=self.jam() + JEDA_SIMPAN_DETIK, dibuat=self._urutan()))
        tampil = {**lama, **baru}
        log.info("Perubahan #%s ditahan %s detik: %s", id_pesanan, JEDA_SIMPAN_DETIK, perubahan)
        return tpl.pesanan_diubah(tampil, perubahan, jeda_detik=JEDA_SIMPAN_DETIK)


# ---------------------------------------------------------------- util
def _tampak_pesanan_lengkap(teks: str) -> bool:
    tokens = set(tokenize(teks))
    ada_kos = bool(tokens & {"kos", "kost", "kosan"})
    ada_merk = bool(tokens & _KATA_MERK)
    ada_angka = any(t.isdigit() or (t in SATUAN and t != "se") or t in KHUSUS for t in tokens)
    return ada_kos and ada_merk and ada_angka and len(tokens) >= 5


_KATA_TANYA = {"apa", "apakah", "gimana", "bagaimana", "kenapa", "mengapa", "napa", "kok",
               "emang", "memang", "mana", "manakah", "siapa", "kapan", "bisakah", "bolehkah"}


def _tampak_pertanyaan(teks: str) -> bool:
    """Pertanyaan balik dari pemilik, mis. "daftar galonnya apa aja?" atau "kok belum terdaftar"."""
    t = teks.strip().lower()
    kata = t.replace("?", " ").split()
    return t.endswith("?") or bool(kata and kata[0] in _KATA_TANYA) \
        or any(f in t for f in ("apa aja", "apa saja", "apa ya", "maksudnya"))


def _tanya_daftar_merk(teks: str) -> bool:
    kata = set(teks.lower().replace("?", " ").replace(",", " ").split())
    soal_merk = bool(kata & {"merk", "merek", "galon", "galonnya", "merknya", "mereknya"})
    minta_daftar = bool(kata & {"daftar", "list", "terdaftar", "tersedia"}) \
        or any(f in teks.lower() for f in ("apa aja", "apa saja", "ada apa"))
    return soal_merk and minta_daftar and _tampak_pertanyaan(teks) or (
        soal_merk and bool(kata & {"daftar", "list"}) and len(kata) <= 4)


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
