# 💧 GlukGalon

**Asisten WhatsApp pencatat & pengingat pengantaran galon untuk Warung Laras, Dusun Trini, Yogyakarta.**
Prototipe untuk *Jogja AI Innovation Sprint 2026 (AI Center of Excellence)*.

Pemilik warung cukup mengetik satu pesan bebas ke nomor WhatsApp GlukGalon, misalnya
`sherlly, 5, kos pb, le mineral, 2`. GlukGalon memahami pesan itu dengan Google Gemini, menyimpannya
ke SQLite, membalas konfirmasi rapi, lalu **mengingatkan setiap jam** selama masih ada galon yang belum diantar.

---

## ✨ Fitur

| Kode | Fitur | Implementasi |
|---|---|---|
| F-01 | Hanya nomor pemilik terdaftar yang diproses | `pemilik.no_wa` dicek di `/webhook` dan `handler.py`; nomor lain diabaikan |
| F-02 | Ekstraksi pesanan dari teks bebas | Gemini (`google-genai`) + *structured JSON output*; mendukung beberapa merk per pesanan |
| F-03 | Klarifikasi bila data kurang/ambigu | Validasi Python + deteksi angka tanpa label (mis. `sherlly 5, 3 kos pb …`) |
| F-04 | Simpan + konfirmasi `PESANAN #N DICATAT` | `pesanan` + `detail_pesanan` |
| F-05 | `ubah <nomor> <data>` | Tanpa AI untuk pola `kamar/jumlah/merk/nama/kos`; kalimat bebas memakai Gemini |
| F-06 | Pengingat gabungan tiap 1 jam | APScheduler; 1 pesan berisi semua antrean; hanya di jam buka warung |
| F-06b | Durasi pengingat diatur pemilik lewat chat (v2) | `ingatkan [1–60] menit`; batas 1–60 menit, default 60; disimpan di DB & langsung berlaku tanpa restart |
| F-07 | `sudah <nomor…>` | Tanpa AI; mendukung `sudah 7`, `sudah tujuh`, `sudah 7, 8`, `sudah tujuh dan delapan` |

Aturan penting:
- **Angka terbilang selalu jadi angka**: `lima` → `5`, `dua belas` → `12` (jumlah, kamar, nomor pada `ubah`/`sudah`).
- **Jebakan kata "sudah"**: `sudah dibayar sherlly …` atau `sherlly sudah bayar dua aqua …` tetap dicatat sebagai **pesanan baru**. Konfirmasi antar hanya jika setelah `sudah` **hanya ada nomor pesanan**.
- Setiap balasan diakhiri bagian **`📌 Panduan / Langkah Selanjutnya:`**. Langkahnya bernomor (1. 2. 3.),
  contoh/keterangan di bawah tiap langkah berpoin `- `, dan langkah terakhir selalu
  **`Lihat semua perintah: bantuan`** (kecuali balasan `bantuan` itu sendiri).
- Format penulisan yang bersih: emoji hanya di judul paling atas (plus 📌 di judul Panduan dan emoji
  pada daftar antrean); rincian dan daftar memakai poin `- `; cetak **tebal hanya untuk judul/label di awal baris**,
  isi dan perintah yang diketik ditulis biasa. Aturan ini dijaga oleh `tests/test_format.py`.
- Jika Gemini limit/timeout, bot membalas pesan "layanan AI sedang sibuk" + instruksi kirim ulang 1–2 menit lagi. Perintah `sudah`, `antrean`, dan `ubah` sederhana **tetap jalan tanpa AI**.

Perintah lain: `antrean` (lihat antrean), `bantuan` (menu), `batal` (buang draf yang sedang diklarifikasi),
`pengingat` (lihat durasi pengingat), `ingatkan <1–60> menit` (ubah durasi; angka boleh terbilang).

---

## 🏗️ Arsitektur

```
 HP Pemilik ──WA──▶ Nomor Asisten (Fonnte) ──webhook POST──▶ ngrok (HTTPS) ──▶ FastAPI /webhook
                                                                                   │
                                                     ┌─────────────────────────────┤
                                                     ▼                             ▼
                                        parser.py (sudah/ubah/antrean,      llm.py ─▶ Google Gemini
                                        angka terbilang, deteksi ambigu)          (JSON terstruktur)
                                                     │                             │
                                                     └──────────▶ handler.py ◀─────┘
                                                                      │
                                                    SQLite glukgalon.db (pemilik, pesanan, detail_pesanan)
                                                                      │
 HP Pemilik ◀──WA── Fonnte API /send ◀── fonnte.py ◀── templates.py ◀─┘
                                             ▲
                         APScheduler (tiap 60 menit, jam buka) ── pengingat gabungan
```

Webhook selalu membalas HTTP 200 dengan cepat; pemrosesan (Gemini + kirim balasan) berjalan di background
agar Fonnte tidak mengulang kiriman. Kiriman ganda dicegah dengan `inboxid`.

### Skema database

```
pemilik (id_pemilik PK, nama, nama_warung, no_wa UNIQUE, interval_pengingat_menit 1–60)
   1 ──< pesanan (id_pesanan PK, id_pemilik FK, nama_pembeli, nama_kos, no_kamar,
                  pesan_asli, status ∈ {'belum dikirim','sudah dikirim'}, waktu_catat, waktu_kirim NULL)
            1 ──< detail_pesanan (id_detail PK, id_pesanan FK, merk, jumlah INTEGER > 0)
```
Tabel dibuat otomatis saat server start; data pemilik di-*seed* dari `.env` jika tabel `pemilik` kosong.
Database dari v1 di-*upgrade* otomatis (kolom `interval_pengingat_menit` ditambahkan) tanpa menghapus data.

---

## 📁 Struktur folder

```
glukgalon-bot/
├── app/
│   ├── main.py          # FastAPI: /webhook, /simulasi, /simulasi/pengingat, /antrean
│   ├── handler.py       # alur bisnis: pesanan, klarifikasi, ubah, sudah
│   ├── parser.py        # deteksi perintah, validasi, deteksi angka ambigu (tanpa AI)
│   ├── angka.py         # konversi angka terbilang Indonesia -> int
│   ├── llm.py           # Gemini (google-genai), skema JSON, model cadangan
│   ├── templates.py     # 6 template balasan WA + bantuan/antrean
│   ├── fonnte.py        # kirim pesan via api.fonnte.com/send
│   ├── scheduler.py     # APScheduler pengingat + jam buka
│   ├── database.py      # SQLite: skema, seed, query
│   └── config.py        # baca .env
├── scripts/
│   ├── simulasi.py            # uji semua skenario tanpa WhatsApp (Gemini asli)
│   ├── kirim_webhook_palsu.py # tiru payload Fonnte ke /webhook (lokal/ngrok)
│   ├── lihat_db.py            # cetak isi tabel di terminal
│   └── buat_zip.py            # kemas proyek jadi glukgalon-bot.zip
├── tests/               # pytest offline (AI palsu), 155 tes
├── PANDUAN_SETUP.md     # Tahap 1: setup Gemini, Fonnte, ngrok, Antigravity, SQLite Viewer (Windows & macOS)
├── requirements.txt
├── .env.example
└── .gitignore
```

---

## 🚀 Instalasi (sekali saja)

Panduan langkah demi langkah lengkap (membuat API key Gemini, menyambungkan Fonnte, ngrok, dan SQLite Viewer;
untuk Windows dan macOS) ada di **[PANDUAN_SETUP.md](PANDUAN_SETUP.md)**. Ringkasnya, di folder proyek:

**Windows (PowerShell, terminal Google Antigravity):**
```powershell
py -m venv venv
.\venv\Scripts\Activate.ps1      # CMD: venv\Scripts\activate.bat
# jika "running scripts is disabled": Set-ExecutionPolicy -Scope CurrentUser -ExecutionPolicy RemoteSigned
pip install -r requirements.txt
copy .env.example .env
```

**macOS (Terminal):**
```bash
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
```

Lalu isi `.env` (`GEMINI_API_KEY`, `FONNTE_TOKEN`, `OWNER_WA_NUMBER`, `OWNER_NAME`, `WARUNG_NAME`) dan cek:
```
pytest -q                   # 155 passed (offline)
```

## ▶️ Menjalankan server sehari-hari

Bagian ini untuk **setelah setup di atas selesai** (venv, `.env`, nomor Fonnte, dan token sudah siap): cukup nyalakan
server dan ngrok setiap kali ingin memakai bot. Butuh 2 terminal di folder proyek.

**Terminal 1, server** (aktifkan venv dulu):
```powershell
# Windows
.\venv\Scripts\Activate.ps1
uvicorn app.main:app --reload --port 8000
```
```bash
# macOS
source venv/bin/activate
uvicorn app.main:app --reload --port 8000
```

**Terminal 2, tunnel publik** (sama di Windows dan macOS, tidak perlu venv):
```
ngrok http 8000
```

Jika URL ngrok berubah dari sebelumnya, tempel URL baru `https://<subdomain>.ngrok-free.app/webhook` ke
**Fonnte → Device → Edit → Webhook** dan pastikan **Autoread ON**. Setelah itu kirim `bantuan` dari WhatsApp pemilik
ke nomor asisten untuk mengecek. Berhenti dengan `Ctrl+C` di tiap terminal.

### Variabel `.env`

| Nama | Wajib | Keterangan |
|---|---|---|
| `GEMINI_API_KEY` | ✅ | Dari <https://aistudio.google.com/apikey> |
| `FONNTE_TOKEN` | ✅ | Token device Fonnte |
| `OWNER_WA_NUMBER` | ✅ | Nomor WA pemilik (`62…`/`08…`) |
| `OWNER_NAME`, `WARUNG_NAME` | ✅ | Untuk seed tabel `pemilik` |
| `GEMINI_MODEL` / `GEMINI_FALLBACK_MODEL` | | Default `gemini-3.8-flash` / `gemini-3.5-flash-lite` |
| `INTERVAL_PENGINGAT_MENIT` | | Durasi awal 1–60 (default 60). Setelah pemilik mengirim `ingatkan … menit`, nilai di database yang dipakai |
| `JAM_BUKA`, `JAM_TUTUP`, `TIMEZONE` | | Pengingat hanya dikirim di jam buka (default 07–21 WIB) agar kuota Fonnte hemat |
| `FONNTE_DRY_RUN` | | `true` = balasan hanya dicetak di log, tidak dikirim |
| `WEBHOOK_SECRET` | | Jika diisi, URL webhook harus `…/webhook?secret=…` |
| `SIMULASI_AKTIF` | | Endpoint `/simulasi` (hanya bisa dari localhost, ditolak jika lewat ngrok) |

---

## 🧪 Menguji sebelum demo

**1. Tes otomatis (offline, tanpa API key)**
```powershell
pytest -q
```
Mencakup: konversi terbilang, jebakan `sudah dibayar …`, klarifikasi angka ambigu, `ubah`, `sudah`, pengingat gabungan,
AI error, filter nomor asing, webhook duplikat, dan memastikan setiap balasan punya `📌 Panduan`.

**2. Simulasi chat dengan Gemini asli (tanpa WhatsApp)** — server harus jalan:
```powershell
python scripts/simulasi.py              # 17 skenario berurutan
python scripts/simulasi.py --interaktif # ketik sendiri seperti di WA
python scripts/simulasi.py --pengingat  # lihat pesan pengingat sekarang
```

Skenario yang dijalankan & hasil yang diharapkan:

| Pesan pemilik | Harapan |
|---|---|
| `sherlly, 5, kos pb, le mineral, 2` | ✅ Dicatat: kamar 5, Le Minerale ×2 |
| `sherlly sudah bayar dua aqua kamar 5 kos melati` | ✅ Dicatat (bukan konfirmasi), Aqua ×**2**, kamar **5** |
| `dina kamar tujuh kos anggrek dua le minerale satu aqua` | ✅ Dicatat: kamar **7**, 2 merk |
| `sudah dibayar sherlly 5, 3 kos pb le mineral` | ❓ Klarifikasi: angka 5 & 3 mana kamar/jumlah, **tidak disimpan** |
| `kamar 5 jumlah tiga` | ✅ Draf tadi dicatat dengan jumlah **3** |
| `budi kos mawar 2 cleo` → `batal` | ❓ Nomor kamar belum ada → 🗑️ dibatalkan |
| `ubah satu kamar delapan jumlah tiga` | ✏️ Pesanan #1: kamar **8**, jumlah **3** |
| `ubah 3 jadi 1 le minerale 3 aqua` | ✏️ Diubah lewat Gemini |
| *(pengingat)* | ⏰ 1 pesan gabungan semua antrean |
| `sudah satu` / `sudah 2, tiga dan 99` | 🚚 Status berubah; #99 dilaporkan tidak ditemukan |
| `ingatkan 1 menit` / `ingatkan 2 menit` | ⏱️ Durasi pengingat berubah seketika |
| `ingatkan 90 menit` | ⚠️ Ditolak: batas 1–60 menit, durasi lama tetap |
| pesan dari nomor lain | diabaikan |

**3. Uji jalur webhook** (setelah ngrok jalan):
```powershell
python scripts/kirim_webhook_palsu.py --url https://<subdomain>.ngrok-free.app/webhook --pesan "antrean"
```

**4. Uji AI error**: isi `GEMINI_API_KEY` dengan key asal-asalan, restart, kirim pesanan → muncul balasan
"⚠️ LAYANAN AI GLUKGALON SEDANG SIBUK".

---

## 🗄️ Mengecek data di SQLite Viewer

1. Pasang ekstensi **SQLite Viewer** (Florian Klampfer) dari panel Extensions di Google Antigravity.
2. Klik `glukgalon.db` di Explorer → pilih tabel `pemilik`, `pesanan`, atau `detail_pesanan`.
3. Tutup & buka lagi tab untuk melihat data terbaru. Alternatif terminal: `python scripts/lihat_db.py`.

---

## 📦 Membuat ZIP & push ke GitHub

```powershell
python scripts/buat_zip.py          # -> ../glukgalon-bot.zip (tanpa .env, *.db, venv)

git init
git add .
git commit -m "GlukGalon: prototipe asisten galon Warung Laras"
git branch -M main
git remote add origin https://github.com/<akun>/glukgalon-bot.git
git push -u origin main
```
Sebelum `git add`, jalankan `git status` dan pastikan `.env` serta `glukgalon.db` **tidak** muncul.

---

## ⚠️ Batasan prototipe

- Fonnte bukan API resmi WhatsApp: tidak ada tombol/list, kuota paket gratis terbatas, nomor asisten harus tetap online.
- Draf klarifikasi disimpan di memori server (hilang jika server restart, kedaluwarsa 30 menit).
- URL ngrok gratis bisa berubah tiap dijalankan ulang (kecuali memakai dev domain tetap).

Tim: Sherlly Briliant Saputri & Syafiqka Emalinda Aflikha.
