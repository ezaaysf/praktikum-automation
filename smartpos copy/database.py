"""Modul pengelolaan koneksi database SQLite untuk SmartPOS."""
import sqlite3
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
DATABASE_DIR = BASE_DIR / "database"
DATABASE_PATH = DATABASE_DIR / "smartpos.db"


def get_db_connection():
    """Membuka koneksi SQLite dengan Row factory dan foreign key aktif.

    Row factory memungkinkan hasil query diakses memakai nama kolom
    (misal row['nama_produk']), bukan hanya indeks angka.
    """
    DATABASE_DIR.mkdir(exist_ok=True)
    # MATERI 1: Koneksi database SQLite secara langsung tanpa ORM
    connection = sqlite3.connect(DATABASE_PATH)
    connection.row_factory = sqlite3.Row
    # Mengaktifkan validasi FOREIGN KEY pada setiap koneksi SQLite
    connection.execute("PRAGMA foreign_keys = ON")
    return connection


def get_store_settings(connection):
    """Mengambil pengaturan profil toko aktif dari tabel pengaturan_toko."""
    row = connection.execute(
        "SELECT * FROM pengaturan_toko WHERE id = 1"
    ).fetchone()
    if row is not None:
        return dict(row)
    return {
        "id": 1,
        "nama_toko": "SmartPOS Nusantara",
        "tagline": "Sistem Kasir & Inventori Pintar",
        "alamat": "Jl. Merdeka No. 45, Bandung",
        "telepon": "0812-3456-7890",
        "pesan_struk": "Terima kasih telah berbelanja!",
        "batas_stok_rendah": 5,
    }
