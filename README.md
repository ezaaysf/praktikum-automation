### Ringkasan Perubahan & Pengembangan

Skema & Inisialisasi Database (schema.sql, database.py, init_db.py)

1. Menambahkan tabel baru pengaturan_toko dan mutasi_stok.
2. Menambahkan kolom merek dan supplier pada tabel produk.
3. Menambahkan kolom diskon (subtotal_awal, diskon_tipe, diskon_nilai, diskon_nominal) serta pembatalan aman (status, alasan_batal, dibatalkan_pada) pada tabel transaksi.
4. Menambahkan migrasi kolom aman pada init_db.py serta seed idempotent (INSERT OR IGNORE).

Backend Flask, Query SQL, & Validasi (app.py)

1. Filter rentang harga (harga_min–harga_max) dan pencarian kode/nama/merek/supplier di /produk.
2. Lima Produk Terlaris (SUM(), GROUP BY, ORDER BY, LIMIT) & Grafik Pendapatan per Tanggal di Dashboard (/).
3. Diskon transaksi (Nominal Rp / Persen %) dengan validasi penuh di backend pada /kasir/checkout di dalam blok BEGIN IMMEDIATE / commit() / rollback().
4. Pembatalan transaksi aman (/transaksi/<id>/batal) yang mengubah status ke DIBATALKAN, mengembalikan stok atomik, dan mencatat mutasi stok MASUK.
5. Laporan & Pencatatan Mutasi Stok Masuk/Keluar (/stok, /stok/mutasi).
6. Halaman Profil Toko & Pengaturan (/pengaturan) termasuk batas peringatan stok rendah dinamis.
7. Halaman Cetak Laporan Penjualan (/transaksi/cetak) dan Export Excel 3 Worksheet (Ringkasan Transaksi, Detail Penjualan, dan Rekap Per Produk).

Identitas Visual & Antarmuka Baru (style.css, script.js, dan seluruh template di templates/)

1. Tema konsisten "Emerald & Warm Slate" (Plus Jakarta Sans), navigasi aktif, empty state di seluruh tabel, konfirmasi hapus/batal, serta tampilan kasir interaktif (pencarian instan, filter kategori, kontrol jumlah +/-, hitung kembalian otomatis, dan tombol uang cepat).
2. Template baru: stok.html, laporan_cetak.html, dan pengaturan.html.

Pengujian, Contoh Output, & Dokumentasi

1. Pengujian otomatis test_smartpos.py telah dijalankan dan seluruh 7 suite (14 skenario wajib + fitur baru) lulus OK, serta semua 11 halaman pada database aktif merespons 200 OK.
2. Contoh ekspor Excel 3 sheet tersedia di laporan_penjualan_20261207_133151.xlsx dan contoh backup di smartpos_backup_20261207_133151_328402.db.
3. README.md telah dilengkapi penjelasan fitur, perubahan database, query SQL penting, panduan uji, kendala & solusi, serta jawaban 8 pertanyaan refleksi.
