"""Inisialisasi skema database, migrasi kolom aman, dan pengisian data awal (seed).

Script ini bersifat idempotent: aman dijalankan berulang kali tanpa menduplikasi data
dan tanpa menghapus transaksi yang sudah ada.
"""
import sqlite3
from datetime import datetime
from pathlib import Path
from database import DATABASE_PATH, DATABASE_DIR

DEFAULT_CATEGORIES = [
    "Makanan",
    "Minuman",
    "Alat Tulis",
    "Elektronik",
    "Kebutuhan Harian",
]

# Format: (kode_produk, nama_produk, merek, supplier, kategori, harga_rp, stok)
DEFAULT_PRODUCTS = [
    ("PRD001", "Kopi Susu Gula Aren", "Nusantara Brew", "PT Kopi Kita", "Minuman", 15000, 30),
    ("PRD002", "Americano Dingin", "Nusantara Brew", "PT Kopi Kita", "Minuman", 12000, 25),
    ("PRD003", "Air Mineral 600ml", "AquaFresh", "CV Tirta Jaya", "Minuman", 5000, 50),
    ("PRD004", "Roti Cokelat Panggang", "Sari Bakery", "UD Roti Hangat", "Makanan", 8000, 20),
    ("PRD005", "Pulpen Gel 0.5mm", "Kenko", "PT Karya Tulis", "Alat Tulis", 3000, 100),
    ("PRD006", "Buku Tulis 58 Lembar", "Sinar Dunia", "PT Karya Tulis", "Alat Tulis", 7000, 60),
    ("PRD007", "Pensil 2B Ujian", "Faber-Castell", "PT Karya Tulis", "Alat Tulis", 2500, 80),
    ("PRD008", "Penghapus Putih", "Staedtler", "PT Karya Tulis", "Alat Tulis", 2000, 70),
    ("PRD009", "Keyboard USB Slim", "Logitech", "PT Tekno Mandiri", "Elektronik", 85000, 12),
    ("PRD010", "Mouse Wireless Optical", "Logitech", "PT Tekno Mandiri", "Elektronik", 120000, 8),
    ("PRD011", "Flashdisk 32GB USB 3.0", "SanDisk", "PT Tekno Mandiri", "Elektronik", 75000, 15),
    ("PRD012", "Mi Instan Goreng", "Indomie", "PT Sumber Pangan", "Kebutuhan Harian", 3500, 45),
    ("PRD013", "Tisu Wajah 250 Sheet", "Paseo", "CV Bersih Makmur", "Kebutuhan Harian", 11000, 18),
    ("PRD014", "Sabun Mandi Cair 200ml", "Lifebuoy", "CV Bersih Makmur", "Kebutuhan Harian", 6000, 35),
    ("PRD015", "Keripik Kentang Original", "Chitato", "PT Sumber Pangan", "Makanan", 10000, 5),
]


def _table_columns(connection, table_name):
    """Mengembalikan daftar nama kolom yang sudah ada pada tabel tertentu."""
    rows = connection.execute(f"PRAGMA table_info({table_name})").fetchall()
    return {row[1] for row in rows}


def _migrate_existing_tables(connection):
    """Menambahkan kolom baru secara aman apabila database berasal dari versi starter."""
    produk_cols = _table_columns(connection, "produk")
    if "merek" not in produk_cols:
        connection.execute("ALTER TABLE produk ADD COLUMN merek TEXT NOT NULL DEFAULT '-'")
    if "supplier" not in produk_cols:
        connection.execute("ALTER TABLE produk ADD COLUMN supplier TEXT NOT NULL DEFAULT '-'")

    transaksi_cols = _table_columns(connection, "transaksi")
    if "subtotal_awal" not in transaksi_cols:
        connection.execute("ALTER TABLE transaksi ADD COLUMN subtotal_awal INTEGER NOT NULL DEFAULT 0")
        connection.execute("UPDATE transaksi SET subtotal_awal = total_harga WHERE subtotal_awal = 0")
    if "diskon_tipe" not in transaksi_cols:
        connection.execute("ALTER TABLE transaksi ADD COLUMN diskon_tipe TEXT NOT NULL DEFAULT 'NOMINAL'")
    if "diskon_nilai" not in transaksi_cols:
        connection.execute("ALTER TABLE transaksi ADD COLUMN diskon_nilai INTEGER NOT NULL DEFAULT 0")
    if "diskon_nominal" not in transaksi_cols:
        connection.execute("ALTER TABLE transaksi ADD COLUMN diskon_nominal INTEGER NOT NULL DEFAULT 0")
    if "status" not in transaksi_cols:
        connection.execute("ALTER TABLE transaksi ADD COLUMN status TEXT NOT NULL DEFAULT 'SELESAI'")
    if "alasan_batal" not in transaksi_cols:
        connection.execute("ALTER TABLE transaksi ADD COLUMN alasan_batal TEXT")
    if "dibatalkan_pada" not in transaksi_cols:
        connection.execute("ALTER TABLE transaksi ADD COLUMN dibatalkan_pada TEXT")


def initialize_database():
    """Membuat database, menjalankan schema.sql, migrasi, dan seed data awal."""
    DATABASE_DIR.mkdir(exist_ok=True)
    connection = sqlite3.connect(DATABASE_PATH)
    connection.execute("PRAGMA foreign_keys = ON")

    schema_sql = Path(__file__).with_name("schema.sql").read_text(encoding="utf-8")
    # MATERI 2: Eksekusi DDL pembuatan tabel dan indeks dari schema.sql
    connection.executescript(schema_sql)

    # Pastikan database lama tetap kompatibel dengan kolom baru
    _migrate_existing_tables(connection)

    # Seed pengaturan toko default (id=1) tanpa menimpa pengaturan user
    connection.execute(
        """INSERT OR IGNORE INTO pengaturan_toko
        (id, nama_toko, tagline, alamat, telepon, pesan_struk, batas_stok_rendah)
        VALUES (1, ?, ?, ?, ?, ?, ?)""",
        (
            "SmartPOS Nusantara",
            "Sistem Kasir & Inventori Pintar",
            "Jl. Merdeka No. 45, Bandung",
            "0812-3456-7890",
            "Terima kasih telah berbelanja! Barang yang sudah dibeli tidak dapat ditukar.",
            5,
        ),
    )

    # MATERI 3: INSERT OR IGNORE agar seed dapat dijalankan berulang tanpa duplikasi
    for category_name in DEFAULT_CATEGORIES:
        connection.execute(
            "INSERT OR IGNORE INTO kategori (nama_kategori) VALUES (?)",
            (category_name,),
        )

    now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    for code, name, brand, supplier, category_name, price, stock in DEFAULT_PRODUCTS:
        cursor = connection.execute(
            """INSERT OR IGNORE INTO produk
            (kode_produk, nama_produk, merek, supplier, kategori_id, harga, stok)
            VALUES (?, ?, ?, ?, (SELECT id FROM kategori WHERE nama_kategori = ?), ?, ?)""",
            (code, name, brand, supplier, category_name, price, stock),
        )
        # Catat mutasi stok awal hanya ketika baris produk baru benar-benar ditambahkan
        if cursor.rowcount == 1 and stock > 0:
            connection.execute(
                """INSERT INTO mutasi_stok
                (produk_id, tipe, jumlah, stok_sebelum, stok_sesudah, keterangan, referensi, created_at)
                VALUES (?, 'MASUK', ?, 0, ?, ?, ?, ?)""",
                (cursor.lastrowid, stock, stock, "Stok awal seed database", code, now_str),
            )

    # MATERI 11: commit() menyimpan seluruh perubahan secara permanen
    connection.commit()
    connection.close()
    print(f"Database siap digunakan: {DATABASE_PATH}")


if __name__ == "__main__":
    initialize_database()
