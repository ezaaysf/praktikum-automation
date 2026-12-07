-- ============================================================
-- SKEMA DATABASE SMARTPOS (SQLite tanpa ORM)
-- ============================================================
-- MATERI 2: CREATE TABLE, tipe data, dan constraint (CHECK, UNIQUE, NOT NULL)
-- MATERI 9: Relasi tabel dengan PRIMARY KEY dan FOREIGN KEY
PRAGMA foreign_keys = ON;

-- Tabel profil dan pengaturan aplikasi toko (hanya menyimpan 1 baris pengaturan)
CREATE TABLE IF NOT EXISTS pengaturan_toko (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    nama_toko TEXT NOT NULL DEFAULT 'SmartPOS Nusantara',
    tagline TEXT NOT NULL DEFAULT 'Sistem Kasir & Inventori Pintar',
    alamat TEXT NOT NULL DEFAULT 'Jl. Merdeka No. 45, Bandung',
    telepon TEXT NOT NULL DEFAULT '0812-3456-7890',
    pesan_struk TEXT NOT NULL DEFAULT 'Terima kasih telah berbelanja! Barang yang sudah dibeli tidak dapat ditukar.',
    batas_stok_rendah INTEGER NOT NULL DEFAULT 5 CHECK (batas_stok_rendah >= 0),
    updated_at TEXT DEFAULT CURRENT_TIMESTAMP
);

-- Tabel master kategori produk (relasi 1-N ke tabel produk)
CREATE TABLE IF NOT EXISTS kategori (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    nama_kategori TEXT NOT NULL UNIQUE
);

-- Tabel master produk dilengkapi merek dan supplier; harga disimpan sebagai INTEGER Rupiah
CREATE TABLE IF NOT EXISTS produk (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    kode_produk TEXT NOT NULL UNIQUE,
    nama_produk TEXT NOT NULL,
    merek TEXT NOT NULL DEFAULT '-',
    supplier TEXT NOT NULL DEFAULT '-',
    kategori_id INTEGER NOT NULL,
    harga INTEGER NOT NULL CHECK (harga >= 0),
    stok INTEGER NOT NULL CHECK (stok >= 0),
    created_at TEXT DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (kategori_id) REFERENCES kategori(id) ON DELETE RESTRICT ON UPDATE CASCADE
);

-- Tabel header transaksi penjualan dilengkapi dukungan diskon dan status pembatalan aman
CREATE TABLE IF NOT EXISTS transaksi (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    kode_transaksi TEXT NOT NULL UNIQUE,
    tanggal_transaksi TEXT NOT NULL,
    subtotal_awal INTEGER NOT NULL DEFAULT 0 CHECK (subtotal_awal >= 0),
    diskon_tipe TEXT NOT NULL DEFAULT 'NOMINAL' CHECK (diskon_tipe IN ('NOMINAL', 'PERSEN')),
    diskon_nilai INTEGER NOT NULL DEFAULT 0 CHECK (diskon_nilai >= 0),
    diskon_nominal INTEGER NOT NULL DEFAULT 0 CHECK (diskon_nominal >= 0),
    total_harga INTEGER NOT NULL CHECK (total_harga >= 0),
    jumlah_bayar INTEGER NOT NULL CHECK (jumlah_bayar >= total_harga),
    kembalian INTEGER NOT NULL CHECK (kembalian >= 0),
    status TEXT NOT NULL DEFAULT 'SELESAI' CHECK (status IN ('SELESAI', 'DIBATALKAN')),
    alasan_batal TEXT,
    dibatalkan_pada TEXT
);

-- Tabel detail item transaksi; menyimpan snapshot nama_produk & harga_satuan saat transaksi terjadi
CREATE TABLE IF NOT EXISTS detail_transaksi (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    transaksi_id INTEGER NOT NULL,
    produk_id INTEGER NOT NULL,
    nama_produk TEXT NOT NULL,
    harga_satuan INTEGER NOT NULL CHECK (harga_satuan >= 0),
    jumlah INTEGER NOT NULL CHECK (jumlah > 0),
    subtotal INTEGER NOT NULL CHECK (subtotal >= 0),
    FOREIGN KEY (transaksi_id) REFERENCES transaksi(id) ON DELETE RESTRICT,
    FOREIGN KEY (produk_id) REFERENCES produk(id) ON DELETE RESTRICT
);

-- Tabel riwayat mutasi stok (stok masuk dan stok keluar)
-- ON DELETE CASCADE dipakai agar produk baru yang belum pernah ditransaksikan tetap bisa dihapus;
-- produk yang sudah punya transaksi tetap terlindungi oleh ON DELETE RESTRICT di detail_transaksi.
CREATE TABLE IF NOT EXISTS mutasi_stok (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    produk_id INTEGER NOT NULL,
    tipe TEXT NOT NULL CHECK (tipe IN ('MASUK', 'KELUAR')),
    jumlah INTEGER NOT NULL CHECK (jumlah > 0),
    stok_sebelum INTEGER NOT NULL CHECK (stok_sebelum >= 0),
    stok_sesudah INTEGER NOT NULL CHECK (stok_sesudah >= 0),
    keterangan TEXT NOT NULL,
    referensi TEXT,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (produk_id) REFERENCES produk(id) ON DELETE CASCADE
);

-- Indeks untuk mempercepat pencarian, filter tanggal/harga, dan operasi JOIN
CREATE INDEX IF NOT EXISTS idx_transaksi_tanggal ON transaksi(tanggal_transaksi);
CREATE INDEX IF NOT EXISTS idx_transaksi_status ON transaksi(status);
CREATE INDEX IF NOT EXISTS idx_produk_kategori ON produk(kategori_id);
CREATE INDEX IF NOT EXISTS idx_produk_harga ON produk(harga);
CREATE INDEX IF NOT EXISTS idx_detail_transaksi ON detail_transaksi(transaksi_id);
CREATE INDEX IF NOT EXISTS idx_detail_produk ON detail_transaksi(produk_id);
CREATE INDEX IF NOT EXISTS idx_mutasi_produk ON mutasi_stok(produk_id);
CREATE INDEX IF NOT EXISTS idx_mutasi_tanggal ON mutasi_stok(created_at);
