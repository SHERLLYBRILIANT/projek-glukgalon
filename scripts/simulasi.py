"""Uji GlukGalon secara lokal TANPA WhatsApp (memakai Gemini asli).

Jalankan server dulu di terminal lain:
    uvicorn app.main:app --reload --port 8000

Lalu:
    python scripts/simulasi.py              # jalankan semua skenario demo
    python scripts/simulasi.py --interaktif # ketik pesan sendiri seperti chat WA
    python scripts/simulasi.py --pesan "sudah 1"
    python scripts/simulasi.py --pengingat  # lihat pesan pengingat sekarang

Catatan: pakai database yang sama dengan server (glukgalon.db). Untuk mulai
bersih, matikan server, hapus glukgalon.db, lalu jalankan server lagi.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
import urllib.error
import urllib.request

if hasattr(sys.stdout, "reconfigure"):  # supaya emoji tampil di terminal Windows
    sys.stdout.reconfigure(encoding="utf-8")

SKENARIO = [
    ("Bantuan / menu", "bantuan"),
    ("1. Pesanan lengkap -> dicatat, ditahan 1 menit 30 detik", "sherlly, 5, kos pb, le mineral, 2"),
    ("1-ya. (Opsional) simpan sekarang tanpa menunggu jeda", "ya"),
    ("1b. Angka terbilang + jebakan 'sudah bayar'", "sherlly sudah bayar dua aqua kamar 5 kos melati"),
    ("1b-ya. (Opsional) simpan sekarang", "ya"),
    ("1c. Multi-merk + terbilang", "dina kamar tujuh kos anggrek dua le minerale satu aqua"),
    ("1c-koreksi. Koreksi selama jeda, wajib diawali ubah (tanpa AI)", "ubah kamar 8"),
    ("1c-ya. (Opsional) simpan sekarang", "ya"),
    ("2. Jebakan 'sudah dibayar' + angka ambigu -> klarifikasi", "sudah dibayar sherlly 5, 3 kos pb le mineral"),
    ("2b. Jawab klarifikasi -> dicatat, ditahan", "kamar 5 jumlah tiga"),
    ("2b-ya. (Opsional) simpan sekarang", "ya"),
    ("2e. Pesanan bahasa daerah (dibaca Gemini)", "rina kamar pitu kos mawar loro aqua"),
    ("2e-batal. Batalkan sebelum tersimpan", "batal"),
    ("2c. Data kurang (tanpa kamar) -> klarifikasi", "budi kos mawar 2 cleo"),
    ("2d. Batalkan draf", "batal"),
    ("3. Ubah dengan nomor terbilang", "ubah satu kamar delapan jumlah tiga"),
    ("3b. Ubah merk", "ubah 2 merk cleo"),
    ("3c. Ubah kalimat bebas (pakai Gemini)", "ubah 3 jadi 1 le minerale 3 aqua"),
    ("Lihat antrean", "antrean"),
    ("4. Pengingat (dipicu manual)", "<PENGINGAT>"),
    ("5. Konfirmasi antar (terbilang)", "sudah satu"),
    ("5b. Konfirmasi beberapa + nomor tidak ada", "sudah 2, tiga dan 99"),
    ("5c. Konfirmasi antar bahasa daerah (dibaca Gemini)", "sudah papat"),
    ("Format 'sudah' tanpa nomor", "sudah"),
    ("6. Lihat durasi pengingat", "pengingat"),
    ("6b. Atur durasi pengingat (terbilang)", "ingatkan dua menit"),
    ("6c. Durasi di luar batas 1-60", "ingatkan 90 menit"),
    ("6d. Kembalikan ke 60 menit", "ingatkan 1 jam"),
    ("Nomor asing (harus diabaikan)", "<ASING>sherlly kamar 1 kos pb 1 aqua"),
]


def _post(url: str, data: dict | None = None) -> dict:
    body = json.dumps(data or {}).encode()
    req = urllib.request.Request(url, data=body, headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=90) as r:
        return json.loads(r.read())


def kirim(base: str, pesan: str, pengirim: str | None = None) -> None:
    res = _post(f"{base}/simulasi", {"pesan": pesan, "pengirim": pengirim})
    print(f"\n👩 PEMILIK ({res['pengirim']}): {pesan}")
    if res["diabaikan"]:
        print("🤖 (pesan diabaikan: bukan nomor pemilik terdaftar)")
    else:
        print("🤖 GLUKGALON:\n" + res["balasan"])


def pengingat(base: str) -> None:
    res = _post(f"{base}/simulasi/pengingat")
    if not res["pengingat"]:
        print("\n⏰ (antrean kosong -> tidak ada pengingat yang dikirim)")
    for t in res["pengingat"]:
        print("\n⏰ PENGINGAT OTOMATIS:\n" + t)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--base", default="http://127.0.0.1:8000")
    ap.add_argument("--pesan")
    ap.add_argument("--interaktif", action="store_true")
    ap.add_argument("--pengingat", action="store_true")
    ap.add_argument("--jeda", type=float, default=1.0, help="jeda antar pesan (detik), hindari limit Gemini")
    args = ap.parse_args()

    try:
        if args.pesan:
            kirim(args.base, args.pesan)
        elif args.pengingat:
            pengingat(args.base)
        elif args.interaktif:
            print("Ketik pesan seperti di WhatsApp. 'pengingat' = picu pengingat, 'keluar' = selesai.")
            while True:
                teks = input("\n> ").strip()
                if teks.lower() in ("keluar", "exit", "quit"):
                    break
                if teks.lower() == "pengingat":
                    pengingat(args.base)
                elif teks:
                    kirim(args.base, teks)
        else:
            for judul, pesan in SKENARIO:
                print("\n" + "=" * 60 + f"\n▶ {judul}")
                if pesan == "<PENGINGAT>":
                    pengingat(args.base)
                elif pesan.startswith("<ASING>"):
                    kirim(args.base, pesan.removeprefix("<ASING>"), pengirim="6289999999999")
                else:
                    kirim(args.base, pesan)
                time.sleep(args.jeda)
    except urllib.error.URLError as e:
        sys.exit(f"Tidak bisa menghubungi server di {args.base} ({e}). "
                 "Sudah menjalankan 'uvicorn app.main:app --port 8000'?")


if __name__ == "__main__":
    main()
