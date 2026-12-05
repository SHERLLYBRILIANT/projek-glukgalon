# TAHAP 1 — Panduan Setup GlukGalon dari Nol (Windows)

Panduan ini khusus untuk laptop **Windows 10/11** dengan IDE **Google Antigravity**. Semua perintah ditulis untuk **PowerShell** (terminal bawaan Antigravity di Windows); versi CMD diberikan bila berbeda.
Ikuti berurutan. Perkiraan waktu: 45–60 menit.

---

## 0. Urutan setup yang benar (dan alasannya)

| Urutan | Komponen | Kenapa di urutan ini |
|---|---|---|
| 1 | **Workspace di Google Antigravity** (folder, Python, `venv`, library) | Semua langkah lain butuh tempat menyimpan kredensial (`.env`) dan butuh server yang bisa dijalankan. Tanpa kode yang jalan di port 8000, ngrok tidak punya tujuan. |
| 2 | **API key Google Gemini** | Langsung bisa diuji di lokal lewat `/simulasi` **tanpa WhatsApp sama sekali**. Kalau AI sudah benar, sisa masalah tinggal di jalur WhatsApp. |
| 3 | **Fonnte** (sambungkan nomor WA asisten, ambil token) | Token dibutuhkan untuk *mengirim* balasan. Nomor harus tersambung (scan QR) sebelum webhook bisa diatur. |
| 4 | **ngrok** (URL publik HTTPS) | Dijalankan **paling akhir** karena URL ngrok hanya berguna jika server FastAPI sudah jalan, dan URL itu yang ditempel ke Fonnte. Pada akun gratis tanpa domain tetap, URL bisa berubah setiap ngrok dijalankan ulang, jadi tempel ke Fonnte setelah semua siap. |
| 5 | **Tempel URL webhook ke Fonnte → uji dari WhatsApp** | Langkah penghubung terakhir: Fonnte → ngrok → FastAPI → Gemini → SQLite → Fonnte → WA pemilik. |

> **Prinsip:** uji dari dalam ke luar. Lokal (`pytest`, `/simulasi`) → AI → WhatsApp. Kalau demo gagal di WhatsApp, Anda tahu masalahnya di Fonnte/ngrok, bukan di logika bot.

**Siapkan dua nomor WhatsApp:**
- **Nomor asisten (bot)**: nomor yang disambungkan ke Fonnte. Sebaiknya HP/nomor cadangan, bukan nomor pribadi.
- **Nomor pemilik**: nomor Bu Laras (atau anggota tim saat demo) yang *mengirim* pesanan ke nomor bot. Nomor inilah yang diisi di `OWNER_WA_NUMBER`.

---

## 1. Workspace di Google Antigravity

### 1.1 Pasang Python
- Butuh **Python 3.10 atau lebih baru** (disarankan 3.12/3.13).
- Unduh installer Windows dari <https://www.python.org/downloads/windows/> lalu jalankan.
- Di layar pertama installer **centang "Add python.exe to PATH"**, lalu klik **Install Now**. Biarkan opsi *py launcher* tercentang.
- Alternatif lewat terminal: `winget install Python.Python.3.13`
- **Tutup lalu buka lagi** Antigravity/terminal setelah instalasi, kemudian cek:
  ```powershell
  py --version
  python --version
  ```
  Jika `python` membuka Microsoft Store atau error, pakai `py` untuk membuat venv (langkah 1.3). Bisa juga matikan alias di **Settings → Apps → Advanced app settings → App execution aliases** → nonaktifkan *python.exe* dan *python3.exe*.

### 1.2 Buka folder proyek
1. Klik kanan `glukgalon-bot.zip` → **Extract All…** → misalnya ke `C:\Users\<nama>\Documents\`. Hasilnya folder `Documents\glukgalon-bot`.
   Bila bisa, hindari folder yang disinkron OneDrive (kadang mengunci file `glukgalon.db`).
2. Buka **Google Antigravity** → menu **File → Open Folder…** → pilih folder `glukgalon-bot`.
   (Jika muncul pertanyaan *trust this folder*, pilih *Trust*.)
3. Buka terminal: menu **Terminal → New Terminal** (atau ``Ctrl+` ``). Pastikan terminal berjenis **PowerShell** (lihat label di pojok kanan panel terminal) dan berada di folder `glukgalon-bot`:
   ```powershell
   cd $HOME\Documents\glukgalon-bot
   dir    # harus terlihat app, scripts, tests, requirements.txt
   ```

### 1.3 Buat virtual environment (`venv`) & pasang library

**PowerShell:**
```powershell
py -m venv venv
.\venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
```

**Jika muncul error merah** `Activate.ps1 cannot be loaded because running scripts is disabled on this system`:
```powershell
Set-ExecutionPolicy -Scope CurrentUser -ExecutionPolicy RemoteSigned
# jawab Y jika ditanya, lalu ulangi:
.\venv\Scripts\Activate.ps1
```
Pengaturan ini hanya berlaku untuk akun Windows Anda dan cukup dilakukan sekali.

**Jika memakai CMD** (Command Prompt), aktivasinya:
```bat
venv\Scripts\activate.bat
```

Tanda berhasil: di depan prompt muncul `(venv)`, misalnya `(venv) PS C:\Users\...\glukgalon-bot>`.
Setelah venv aktif, `python` otomatis menunjuk ke Python di dalam venv.
**Setiap membuka terminal baru**, aktifkan lagi venv dengan `.\venv\Scripts\Activate.ps1` sebelum menjalankan `uvicorn`, `pytest`, atau skrip.
Agar Antigravity memakai interpreter yang sama: `Ctrl+Shift+P` → **Python: Select Interpreter** → pilih `.\venv\Scripts\python.exe`. (Jika perintah ini tidak muncul, pasang dulu ekstensi **Python** dari panel Extensions.)

### 1.4 Buat file `.env`
```powershell
copy .env.example .env
notepad .env        # atau klik .env di panel Explorer Antigravity
```
Isi `OWNER_WA_NUMBER`, `OWNER_NAME`, `WARUNG_NAME` sekarang. `GEMINI_API_KEY` dan `FONNTE_TOKEN` diisi di langkah 2 dan 3.

### 1.5 Uji logika tanpa internet
```powershell
pytest -q
```
Harus muncul `197 passed`. Tes ini memakai AI palsu, jadi belum butuh API key.

---

## 2. Membuat API Key Google Gemini baru (akun Google sudah login)

1. Buka **<https://aistudio.google.com/apikey>** di browser yang akun Google-nya sudah login.
   Jika ini pertama kali, setujui *Terms of Service*. AI Studio biasanya otomatis membuat satu project default.
2. **Buat project baru khusus lomba** (supaya key-nya benar-benar baru dan kuotanya terpisah):
   - Di panel kiri buka **Dashboard → Projects**.
   - Klik **Create a new project** (atau **Import projects** bila ingin memakai project Google Cloud yang sudah ada), beri nama misalnya `glukgalon-lomba`.
3. Buka halaman **API Keys** → klik **Create API key** → pilih project `glukgalon-lomba` → konfirmasi.
4. Key baru muncul (diawali `AIza...`). Klik ikon **Copy**.
5. *(Disarankan)* Jika key berlabel **Unrestricted**, klik **Add restrictions → Restrict to Gemini API only**.
6. Tempel ke file `.env` **tanpa tanda kutip dan tanpa spasi**:
   ```
   GEMINI_API_KEY=AIzaSy...isi_key_anda...
   ```
7. Simpan file. Jangan pernah menempel key ini di chat, slide, screenshot, atau commit GitHub. `.env` sudah masuk `.gitignore`.

**Cek model:** default `.env.example` memakai `GEMINI_MODEL=gemini-3.8-flash` dengan cadangan `gemini-3.5-flash-lite` (daftar model per Desember 2026 di <https://ai.google.dev/gemini-api/docs/models>). Jika suatu saat muncul error *model not found* di log, ganti nilainya dengan model Flash yang tercantum di halaman itu.

**Uji Gemini tanpa WhatsApp:**
```powershell
# Terminal 1
.\venv\Scripts\Activate.ps1
uvicorn app.main:app --reload --port 8000
```
Saat pertama kali, **Windows Defender Firewall** mungkin bertanya; pilih **Allow** (jaringan Private cukup).
Buka terminal kedua (ikon **+** di panel terminal):
```powershell
# Terminal 2
.\venv\Scripts\Activate.ps1
python scripts\simulasi.py --pesan "sherlly, 5, kos pb, le mineral, 2"
```
Jika balasannya `✅ *PESANAN #1 DICATAT*` dengan data yang benar, Gemini sudah benar (pesanan tersimpan otomatis 1 menit 30 detik kemudian). Jika `⚠️ LAYANAN AI ... SIBUK`, lihat log terminal 1 (biasanya key salah atau limit).

---

## 3. Setup Fonnte & ngrok

### 3.1 Sambungkan nomor WhatsApp asisten di Fonnte
1. Daftar/masuk di **<https://fonnte.com>** → dashboard (md.fonnte.com).
2. Menu **Device → Add device**: isi nama (mis. `GlukGalon`) dan **nomor WA asisten** dengan kode negara (`628…`), pilih paket (Free cukup untuk demo; kuota ±1.000 pesan/bulan dan pesan diberi tanda *sent via fonnte*).
3. Pada device tersebut klik **Connect** → muncul **QR code**.
4. Di HP nomor asisten: WhatsApp → **⋮ / Settings → Linked devices / Perangkat tertaut → Link a device** → scan QR. Status device menjadi **connect**.
5. **Token API:** di daftar **Device**, salin **Token** milik device itu → tempel ke `.env`:
   ```
   FONNTE_TOKEN=xxxxxxxxxxxxxxxxxxxx
   ```
6. Klik **Edit** pada device dan pastikan **Autoread = ON**. Menurut dokumentasi Fonnte, webhook tidak berjalan jika autoread mati. Fitur autoreply Fonnte juga otomatis nonaktif saat webhook dipakai (memang itu yang kita mau).

Restart server (`Ctrl+C`, lalu `uvicorn app.main:app --reload --port 8000`) supaya `.env` baru terbaca.

### 3.2 Jalankan ngrok
1. Daftar gratis di <https://dashboard.ngrok.com/signup>.
2. Pasang ngrok (pilih salah satu):
   - **winget** (paling mudah):
     ```powershell
     winget install ngrok -s msstore
     ```
   - **Manual**: unduh ZIP Windows dari <https://ngrok.com/download>, extract `ngrok.exe` ke `C:\ngrok\`, lalu jalankan dengan `C:\ngrok\ngrok.exe` (ganti `ngrok` di perintah bawah dengan path itu). Jangan taruh `ngrok.exe` di folder proyek agar tidak ikut ter-commit.
   Jika Windows Defender/SmartScreen memblokir, klik **More info → Run anyway** (pastikan file memang dari ngrok.com).
   Tutup & buka lagi terminal, lalu cek: `ngrok version`.
3. Salin authtoken dari <https://dashboard.ngrok.com/get-started/your-authtoken>, lalu sekali saja:
   ```powershell
   ngrok config add-authtoken TOKEN_NGROK_ANDA
   ```
4. Pastikan FastAPI sudah jalan di port 8000 (Terminal 1), lalu buka **Terminal 3** (tidak perlu venv):
   ```powershell
   ngrok http 8000
   ```
5. Salin URL di baris **Forwarding**, contoh `https://ab12-cd34.ngrok-free.app`.
   *(Opsional)* Setiap akun ngrok punya satu **dev domain** tetap (lihat <https://dashboard.ngrok.com/domains>). Jalankan `ngrok http 8000 --url https://nama-anda.ngrok-free.app` agar URL tidak berubah dan tidak perlu menempel ulang ke Fonnte.
6. Cek dari browser: buka `https://ab12-cd34.ngrok-free.app/` → harus tampil `{"app":"GlukGalon",...,"status":"ok"}`.
   Dashboard lalu lintas ngrok: <http://127.0.0.1:4040>.

### 3.3 Tempel URL webhook ke Fonnte
1. Fonnte → **Device → Edit** pada device asisten.
2. Kolom **Webhook**: isi `https://ab12-cd34.ngrok-free.app/webhook`
   (jika `WEBHOOK_SECRET` diisi di `.env`: `https://ab12-cd34.ngrok-free.app/webhook?secret=ISI_SECRET`).
3. Klik **Update/Save**.
4. Uji: dari **HP pemilik**, kirim `bantuan` ke nomor asisten. Dalam beberapa detik bot membalas menu. Di terminal FastAPI tampil `Webhook masuk dari 62...`.

**Jika tidak ada balasan**, cek berurutan:
- Terminal ngrok: ada `POST /webhook 200`? Jika tidak ada, URL di Fonnte salah atau autoread mati.
- Log FastAPI: `Diabaikan: ... bukan nomor pemilik` → `OWNER_WA_NUMBER` tidak sama dengan nomor pengirim. Ubah `.env`, hapus `glukgalon.db` (`del glukgalon.db`), restart (data pemilik di-seed ulang).
- Log `Fonnte menolak` → token salah / device disconnect / kuota habis.

---

## 4. SQLite Viewer di Google Antigravity

### 4.1 Pasang ekstensi
1. Buka panel **Extensions** (`Ctrl+Shift+X` / `Cmd+Shift+X`).
2. Cari **SQLite Viewer** (penerbit **Florian Klampfer**) → **Install**.
   Antigravity mengambil ekstensi dari registry Open VSX. Jika tidak ketemu, alternatifnya ekstensi **SQLite** (alexcvzz) atau jalankan `python scripts\lihat_db.py` di terminal.

### 4.2 Melihat isi tabel
1. Jalankan server sekali agar `glukgalon.db` terbentuk (tabel dibuat & data pemilik di-seed otomatis).
2. Di panel Explorer, klik file **`glukgalon.db`** → terbuka sebagai tabel.
3. Pilih tabel di sisi kiri:
   - `pemilik` → harus ada 1 baris Warung Laras.
   - `pesanan` → satu baris per pesanan, lihat kolom `status` (`belum dikirim`/`sudah dikirim`) dan `waktu_kirim`.
   - `detail_pesanan` → satu baris per merk; cocokkan `id_pesanan` dengan tabel `pesanan`. Kolom `jumlah` selalu angka (mis. "tiga" tersimpan `3`).
4. Data baru tidak selalu muncul otomatis: tutup tab lalu buka lagi file `.db` (atau klik ikon refresh bila ada).
5. Untuk **mengulang dari nol** sebelum demo: matikan server (`Ctrl+C` di Terminal 1), tutup tab SQLite Viewer, lalu:
   ```powershell
   del glukgalon.db
   uvicorn app.main:app --reload --port 8000
   ```
   Jika muncul *being used by another process*, berarti tab SQLite Viewer atau server masih membuka file itu.

---

## 5. Checklist hari-H demo

- [ ] `pytest -q` → semua lulus.
- [ ] `python scripts\simulasi.py` → semua skenario membalas sesuai harapan (pakai Gemini asli).
- [ ] Laptop tidak tidur saat dicolok listrik: **Settings → System → Power & battery → Screen and sleep → Never**, supaya server & ngrok tidak putus.
- [ ] HP nomor asisten tetap online & tersambung di Fonnte (status *connect*).
- [ ] FastAPI + ngrok jalan, URL webhook di Fonnte sudah yang terbaru.
- [ ] Untuk menunjukkan pengingat tanpa menunggu 1 jam: dari WA pemilik kirim **`ingatkan 1 menit`** (atau `ingatkan 2 menit`), tunggu pengingat masuk, lalu kembalikan dengan **`ingatkan 60 menit`** setelah demo agar kuota Fonnte tidak habis. Alternatif: `python scripts\simulasi.py --pengingat`. Pastikan jam demo berada di dalam `JAM_BUKA`–`JAM_TUTUP`.
- [ ] Rencana cadangan jika WiFi/WhatsApp bermasalah: tampilkan `python scripts\simulasi.py --interaktif` di layar + SQLite Viewer.
