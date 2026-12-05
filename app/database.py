"""Lapisan database SQLite (glukgalon.db) - 3 tabel berelasi."""

from __future__ import annotations

import logging
import sqlite3
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from .config import normalisasi_nomor, settings

log = logging.getLogger("glukgalon.db")

INTERVAL_MIN = 1
INTERVAL_MAKS = 60

STATUS_BELUM = "belum dikirim"
STATUS_SUDAH = "sudah dikirim"

SKEMA = """
CREATE TABLE IF NOT EXISTS pemilik (
    id_pemilik   INTEGER PRIMARY KEY AUTOINCREMENT,
    nama         VARCHAR(50)  NOT NULL,
    nama_warung  VARCHAR(100) NOT NULL,
    no_wa        VARCHAR(20)  NOT NULL UNIQUE,
    interval_pengingat_menit INTEGER NOT NULL DEFAULT 60
                 CHECK (interval_pengingat_menit BETWEEN 1 AND 60)
);

CREATE TABLE IF NOT EXISTS pesanan (
    id_pesanan    INTEGER PRIMARY KEY AUTOINCREMENT,
    id_pemilik    INTEGER NOT NULL,
    nama_pembeli  VARCHAR(50)  NOT NULL,
    nama_kos      VARCHAR(100) NOT NULL,
    no_kamar      VARCHAR(10)  NOT NULL,
    pesan_asli    TEXT,
    status        VARCHAR(15)  NOT NULL DEFAULT 'belum dikirim'
                  CHECK (status IN ('belum dikirim', 'sudah dikirim')),
    waktu_catat   DATETIME NOT NULL,
    waktu_kirim   DATETIME NULL,
    FOREIGN KEY (id_pemilik) REFERENCES pemilik (id_pemilik)
);

CREATE TABLE IF NOT EXISTS detail_pesanan (
    id_detail   INTEGER PRIMARY KEY AUTOINCREMENT,
    id_pesanan  INTEGER NOT NULL,
    merk        VARCHAR(50) NOT NULL,
    jumlah      INTEGER NOT NULL CHECK (jumlah > 0),
    FOREIGN KEY (id_pesanan) REFERENCES pesanan (id_pesanan) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_pesanan_status ON pesanan (status);
CREATE INDEX IF NOT EXISTS idx_detail_pesanan ON detail_pesanan (id_pesanan);
"""


def sekarang() -> str:
    """Waktu lokal (default WIB) dalam format DATETIME SQLite."""
    return datetime.now(ZoneInfo(settings.timezone)).strftime("%Y-%m-%d %H:%M:%S")


def _db_path() -> Path:
    return settings.db_path


@contextmanager
def koneksi(db_path: Path | None = None):
    conn = sqlite3.connect(db_path or _db_path(), timeout=10)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def init_db() -> None:
    """Buat tabel jika belum ada, lalu auto-seed pemilik dari .env."""
    with koneksi() as conn:
        conn.executescript(SKEMA)
        _migrasi(conn)
        jumlah = conn.execute("SELECT COUNT(*) FROM pemilik").fetchone()[0]
        if jumlah == 0:
            if settings.owner_wa_number:
                conn.execute(
                    "INSERT INTO pemilik (nama, nama_warung, no_wa, interval_pengingat_menit) "
                    "VALUES (?, ?, ?, ?)",
                    (settings.owner_name, settings.warung_name, settings.owner_wa_number,
                     settings.interval_pengingat_menit),
                )
                log.info("Seed pemilik: %s (%s) - %s",
                         settings.owner_name, settings.warung_name, settings.owner_wa_number)
            else:
                log.warning("OWNER_WA_NUMBER kosong di .env; tabel pemilik belum terisi.")
    log.info("Database siap: %s", _db_path())


def _migrasi(conn) -> None:
    """Upgrade database v1 -> v2 tanpa menghapus data.

    v2 menambah kolom pemilik.interval_pengingat_menit (durasi pengingat yang
    bisa diatur pemilik lewat chat). Database lama otomatis diberi kolom ini
    dengan nilai awal dari INTERVAL_PENGINGAT_MENIT di .env.
    """
    kolom = {r["name"] for r in conn.execute("PRAGMA table_info(pemilik)").fetchall()}
    if "interval_pengingat_menit" not in kolom:
        conn.execute(
            f"ALTER TABLE pemilik ADD COLUMN interval_pengingat_menit INTEGER NOT NULL "
            f"DEFAULT {int(settings.interval_pengingat_menit)}"
        )
        log.info("Migrasi DB: kolom pemilik.interval_pengingat_menit ditambahkan (%s menit).",
                 settings.interval_pengingat_menit)


# ---------------------------------------------------------------- pemilik
def cari_pemilik(no_wa: str) -> sqlite3.Row | None:
    no_wa = normalisasi_nomor(no_wa)
    if not no_wa:
        return None
    with koneksi() as conn:
        return conn.execute("SELECT * FROM pemilik WHERE no_wa = ?", (no_wa,)).fetchone()


def ambil_interval(id_pemilik: int) -> int:
    with koneksi() as conn:
        row = conn.execute("SELECT interval_pengingat_menit FROM pemilik WHERE id_pemilik = ?",
                           (id_pemilik,)).fetchone()
    nilai = row[0] if row and row[0] else settings.interval_pengingat_menit
    return min(INTERVAL_MAKS, max(INTERVAL_MIN, int(nilai)))


def simpan_interval(id_pemilik: int, menit: int) -> None:
    if not INTERVAL_MIN <= menit <= INTERVAL_MAKS:
        raise ValueError(f"interval harus {INTERVAL_MIN}-{INTERVAL_MAKS} menit")
    with koneksi() as conn:
        conn.execute("UPDATE pemilik SET interval_pengingat_menit = ? WHERE id_pemilik = ?",
                     (menit, id_pemilik))


def semua_pemilik() -> list[sqlite3.Row]:
    with koneksi() as conn:
        return conn.execute("SELECT * FROM pemilik ORDER BY id_pemilik").fetchall()


# ---------------------------------------------------------------- pesanan
def _detail(conn, id_pesanan: int) -> list[dict]:
    rows = conn.execute(
        "SELECT merk, jumlah FROM detail_pesanan WHERE id_pesanan = ? ORDER BY id_detail",
        (id_pesanan,),
    ).fetchall()
    return [{"merk": r["merk"], "jumlah": r["jumlah"]} for r in rows]


def _row_ke_dict(conn, row: sqlite3.Row) -> dict:
    data = dict(row)
    data["items"] = _detail(conn, row["id_pesanan"])
    return data


def reservasi_id_pesanan() -> int:
    """Pesan nomor pesanan berikutnya TANPA menyimpan pesanan.

    Dipakai saat pesanan masih ditahan (jeda sebelum disimpan permanen) supaya nomor
    yang ditampilkan ke pemilik tidak berubah. Jika pesanan dibatalkan, nomornya dilewati.
    """
    with koneksi() as conn:
        conn.execute("INSERT INTO sqlite_sequence (name, seq) SELECT 'pesanan', "
                     "COALESCE((SELECT MAX(id_pesanan) FROM pesanan), 0) "
                     "WHERE NOT EXISTS (SELECT 1 FROM sqlite_sequence WHERE name = 'pesanan')")
        conn.execute("UPDATE sqlite_sequence SET seq = seq + 1 WHERE name = 'pesanan'")
        return conn.execute("SELECT seq FROM sqlite_sequence WHERE name = 'pesanan'").fetchone()[0]


def simpan_pesanan(id_pemilik: int, nama_pembeli: str, nama_kos: str, no_kamar: str,
                   items: list[dict], pesan_asli: str, id_pesanan: int | None = None) -> dict:
    with koneksi() as conn:
        cur = conn.execute(
            """INSERT INTO pesanan (id_pesanan, id_pemilik, nama_pembeli, nama_kos, no_kamar,
                                    pesan_asli, status, waktu_catat)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
            (id_pesanan, id_pemilik, nama_pembeli[:50], nama_kos[:100], str(no_kamar)[:10],
             pesan_asli, STATUS_BELUM, sekarang()),
        )
        id_pesanan = cur.lastrowid
        conn.executemany(
            "INSERT INTO detail_pesanan (id_pesanan, merk, jumlah) VALUES (?, ?, ?)",
            [(id_pesanan, it["merk"][:50], int(it["jumlah"])) for it in items],
        )
        row = conn.execute("SELECT * FROM pesanan WHERE id_pesanan = ?", (id_pesanan,)).fetchone()
        return _row_ke_dict(conn, row)


def ambil_pesanan(id_pesanan: int, id_pemilik: int | None = None) -> dict | None:
    with koneksi() as conn:
        sql = "SELECT * FROM pesanan WHERE id_pesanan = ?"
        args: list = [id_pesanan]
        if id_pemilik is not None:
            sql += " AND id_pemilik = ?"
            args.append(id_pemilik)
        row = conn.execute(sql, args).fetchone()
        return _row_ke_dict(conn, row) if row else None


def perbarui_pesanan(id_pesanan: int, nama_pembeli: str, nama_kos: str, no_kamar: str,
                     items: list[dict]) -> dict:
    with koneksi() as conn:
        conn.execute(
            """UPDATE pesanan SET nama_pembeli = ?, nama_kos = ?, no_kamar = ?
               WHERE id_pesanan = ?""",
            (nama_pembeli[:50], nama_kos[:100], str(no_kamar)[:10], id_pesanan),
        )
        conn.execute("DELETE FROM detail_pesanan WHERE id_pesanan = ?", (id_pesanan,))
        conn.executemany(
            "INSERT INTO detail_pesanan (id_pesanan, merk, jumlah) VALUES (?, ?, ?)",
            [(id_pesanan, it["merk"][:50], int(it["jumlah"])) for it in items],
        )
        row = conn.execute("SELECT * FROM pesanan WHERE id_pesanan = ?", (id_pesanan,)).fetchone()
        return _row_ke_dict(conn, row)


def tandai_sudah_dikirim(id_pemilik: int, daftar_id: list[int]) -> dict[str, list[int]]:
    """Ubah status ke 'sudah dikirim'.

    Mengembalikan {"berhasil": [...], "sudah_sebelumnya": [...], "tidak_ada": [...]}.
    """
    hasil = {"berhasil": [], "sudah_sebelumnya": [], "tidak_ada": []}
    waktu = sekarang()
    with koneksi() as conn:
        for id_pesanan in dict.fromkeys(daftar_id):  # buang duplikat, urutan tetap
            row = conn.execute(
                "SELECT status FROM pesanan WHERE id_pesanan = ? AND id_pemilik = ?",
                (id_pesanan, id_pemilik),
            ).fetchone()
            if row is None:
                hasil["tidak_ada"].append(id_pesanan)
            elif row["status"] == STATUS_SUDAH:
                hasil["sudah_sebelumnya"].append(id_pesanan)
            else:
                conn.execute(
                    "UPDATE pesanan SET status = ?, waktu_kirim = ? WHERE id_pesanan = ?",
                    (STATUS_SUDAH, waktu, id_pesanan),
                )
                hasil["berhasil"].append(id_pesanan)
    return hasil


def antrean_belum_dikirim(id_pemilik: int | None = None) -> list[dict]:
    with koneksi() as conn:
        sql = "SELECT * FROM pesanan WHERE status = ?"
        args: list = [STATUS_BELUM]
        if id_pemilik is not None:
            sql += " AND id_pemilik = ?"
            args.append(id_pemilik)
        sql += " ORDER BY id_pesanan"
        return [_row_ke_dict(conn, r) for r in conn.execute(sql, args).fetchall()]
