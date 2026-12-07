# SmartPOS Nusantara — Aplikasi Kasir & Inventori (Flask + SQLite)

SmartPOS Nusantara adalah aplikasi Point of Sale (POS) lokal berbasis **Python, Flask, dan SQLite (`sqlite3` tanpa ORM)** yang dikembangkan dari project awal SmartPOS untuk mata kuliah **Automation System**.

---

## 1. Informasi Aplikasi & Anggota Kelompok

- **Nama Aplikasi**: SmartPOS Nusantara
- **Mata Kuliah**: Automation System
- **Teknologi**: Python 3, Flask, SQLite (`sqlite3`), Jinja2, Bootstrap 5, Vanilla JavaScript, OpenPyXL
- **Anggota Kelompok**: *(Silakan sesuaikan dengan data kelompok Anda)*
  1. `[Nama Anggota 1]` — `[NIM]`
  2. `[Nama Anggota 2]` — `[NIM]`
  3. `[Nama Anggota 3]` — `[NIM]`

---

## 2. Fitur Pengembangan yang Ditambahkan

Seluruh fitur utama project awal dipertahankan, disertai 12 pengembangan nyata pada database, backend, pelaporan, dan antarmuka:

1. **Filter Produk Berdasarkan Rentang Harga** (`/produk`): Pengguna dapat memfilter produk dengan `harga_min` dan `harga_max`, dikombinasikan dengan pencarian kata kunci, kategori, stok rendah, dan pengurutan.
2. **Lima Produk Terlaris** (`/`): Dashboard menampilkan Top 5 produk terlaris menggunakan agregasi `SUM()`, `GROUP BY`, `ORDER BY`, dan `LIMIT` (hanya menghitung transaksi berstatus `SELESAI`).
3. **Grafik & Ringkasan Pendapatan per Tanggal** (`/`): Dashboard menampilkan grafik batang responsif (CSS murni) dan tabel pendapatan harian selama 7 hari aktif terakhir menggunakan `GROUP BY date(tanggal_transaksi)`.
4. **Diskon Transaksi dengan Validasi Backend** (`/kasir/checkout`): Mendukung diskon **Nominal (Rp)** maupun **Persentase (%)**. Nilai diskon divalidasi ulang di backend (`0 <= persen <= 100`, `0 <= nominal <= subtotal_awal`) sehingga tidak bisa dimanipulasi dari browser.
5. **Worksheet Rekap Penjualan per Produk pada Export Excel** (`/transaksi/export`): File Excel menghasilkan 3 worksheet rapi (`Ringkasan Transaksi`, `Detail Penjualan`, dan `Rekap Per Produk`) lengkap dengan format Rupiah dan formula `=SUMIF(...)` / `=SUM(...)`.
6. **Field `merek` dan `supplier` pada Produk**: Ditambahkan pada tabel `produk`, data seed awal, formulir tambah/edit, pencarian `LIKE`, dan daftar katalog.
7. **Pembatalan Transaksi dengan Aturan Aman** (`/transaksi/<id>/batal`): Transaksi tidak dihapus permanen, melainkan diubah statusnya menjadi `DIBATALKAN` disertai alasan dan waktu batal, mengembalikan seluruh stok produk secara atomik, dan mencatat mutasi stok `MASUK`.
8. **Laporan Stok Masuk & Stok Keluar** (`/stok` & `/stok/mutasi`): Mencatat seluruh pergerakan stok otomatis (seed awal, penjualan kasir, pembatalan transaksi, edit produk) maupun manual (restok/penyesuaian) dengan pencatatan `stok_sebelum` dan `stok_sesudah`.
9. **Halaman Profil Toko & Pengaturan Aplikasi** (`/pengaturan`): Mengelola nama toko, tagline, alamat, telepon, pesan footer struk, dan batas peringatan stok rendah yang langsung digunakan di navigasi, dashboard, struk, dan laporan.
10. **Identitas Visual Baru ("Emerald & Warm Slate")**: Desain antarmuka diperbarui secara konsisten menggunakan tipografi *Plus Jakarta Sans*, palet hijau emerald & warm slate, active menu indicator, empty state informatif, tombol konfirmasi hapus/batal, serta panel kasir interaktif (`+`/`-`, pencarian instan, tombol uang cepat).
11. **Halaman Cetak Laporan Penjualan** (`/transaksi/cetak`): Tampilan khusus cetak (`@media print`) lengkap dengan kop toko, periode filter, ringkasan KPI, daftar transaksi, dan rekap penjualan per produk.
12. **Validasi Form Lengkap (Frontend & Backend)**: Validasi format kode produk (`^[A-Za-z0-9_-]{3,20}$`), panjang karakter, batas integer, rentang tanggal (`mulai <= sampai`), serta mempertahankan input pengguna jika terjadi error validasi.

---

## 3. Perubahan Struktur Database (`schema.sql`)

Skema database dikembangkan menjadi **6 tabel berelasi** dengan `PRAGMA foreign_keys = ON`:

| Tabel | Perubahan / Peran |
| :--- | :--- |
| `pengaturan_toko` *(baru)* | Menyimpan profil toko (singleton `id = 1`: `nama_toko`, `tagline`, `alamat`, `telepon`, `pesan_struk`, `batas_stok_rendah`). |
| `kategori` | Master kategori produk (`1—N` terhadap `produk`). |
| `produk` *(diperluas)* | Ditambah kolom `merek` dan `supplier`, serta indeks `idx_produk_harga` untuk mempercepat filter rentang harga. |
| `transaksi` *(diperluas)* | Ditambah kolom `subtotal_awal`, `diskon_tipe`, `diskon_nilai`, `diskon_nominal`, `status` (`SELESAI`/`DIBATALKAN`), `alasan_batal`, dan `dibatalkan_pada`. |
| `detail_transaksi` | Menyimpan snapshot `nama_produk` dan `harga_satuan` saat transaksi terjadi (`ON DELETE RESTRICT`). |
| `mutasi_stok` *(baru)* | Mencatat seluruh histori stok `MASUK` dan `KELUAR` (`produk_id`, `tipe`, `jumlah`, `stok_sebelum`, `stok_sesudah`, `keterangan`, `referensi`, `created_at`). |

File `init_db.py` juga menyediakan migrasi otomatis (`_migrate_existing_tables`) sehingga tetap aman dijalankan baik dari nol maupun pada database versi starter, serta menggunakan `INSERT OR IGNORE` agar seed tidak pernah menduplikasi data.

---

## 4. Query SQL Penting yang Digunakan

Seluruh query menggunakan **parameterized query (`?`)** untuk mencegah SQL Injection:

- **Lima Produk Terlaris (`INNER JOIN` + `SUM` + `GROUP BY` + `ORDER BY` + `LIMIT`)**:
  ```sql
  SELECT d.produk_id, p.kode_produk, d.nama_produk, k.nama_kategori,
         SUM(d.jumlah) AS total_terjual, SUM(d.subtotal) AS total_omzet
  FROM detail_transaksi d
  INNER JOIN transaksi t ON t.id = d.transaksi_id
  INNER JOIN produk p ON p.id = d.produk_id
  INNER JOIN kategori k ON k.id = p.kategori_id
  WHERE t.status = 'SELESAI'
  GROUP BY d.produk_id, p.kode_produk, d.nama_produk, k.nama_kategori
  ORDER BY total_terjual DESC, total_omzet DESC
  LIMIT 5
  ```
- **Ringkasan Pendapatan per Tanggal**:
  ```sql
  SELECT date(tanggal_transaksi) AS tanggal,
         COUNT(*) AS jumlah_transaksi,
         COALESCE(SUM(total_harga), 0) AS pendapatan
  FROM transaksi
  WHERE status = 'SELESAI'
  GROUP BY date(tanggal_transaksi)
  ORDER BY tanggal DESC
  LIMIT 7
  ```
- **Filter Produk & Rentang Harga**:
  ```sql
  SELECT p.*, k.nama_kategori
  FROM produk p
  INNER JOIN kategori k ON p.kategori_id = k.id
  WHERE (p.kode_produk LIKE ? OR p.nama_produk LIKE ? OR p.merek LIKE ? OR p.supplier LIKE ?)
    AND p.harga >= ? AND p.harga <= ?
  ORDER BY p.nama_produk ASC
  ```
- **Transaksi Atomik Checkout & Pengurangan Stok Aman**:
  ```sql
  BEGIN IMMEDIATE;
  -- insert transaksi, insert detail_transaksi, lalu update stok dengan guard stok >= ?
  UPDATE produk SET stok = stok - ? WHERE id = ? AND stok >= ?;
  -- insert mutasi_stok KELUAR
  COMMIT; -- atau ROLLBACK apabila terjadi kesalahan
  ```

---

## 5. Cara Instalasi dan Menjalankan Aplikasi

### Windows (PowerShell / Command Prompt)
```bash
python -m venv .venv
.venv\Scripts\activate
python -m pip install -r requirements.txt
python init_db.py
python app.py
```

### macOS / Linux
```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python init_db.py
python app.py
```

Buka browser dan akses: **`http://127.0.0.1:5000`**

---

## 6. Cara Menguji Fitur Utama & Bukti Pengujian

Aplikasi dilengkapi test suite otomatis pada file `test_smartpos.py` yang menguji seluruh **14 skenario wajib** beserta fitur tambahan:

```bash
python test_smartpos.py
```

Ringkasan skenario yang diverifikasi lulus (`7/7 OK`):
1. Pembuatan database dari awal (`init_db.py`).
2. Seed data dijalankan berulang tanpa duplikasi (`INSERT OR IGNORE`).
3. CRUD produk (tambah, tampil, edit termasuk `merek` & `supplier`, hapus).
4. Penolakan kode produk duplikat (`UNIQUE` constraint).
5. Pencarian (`LIKE`) dan filter rentang harga (`harga_min`–`harga_max`).
6. Transaksi multi-produk dengan diskon validasi backend.
7. Pengurangan stok sesuai jumlah beli + pencatatan mutasi stok `KELUAR`.
8. Penolakan transaksi ketika stok tidak mencukupi.
9. Penolakan transaksi ketika jumlah pembayaran kurang.
10. Rollback atomik ketika salah satu item gagal (stok item lain tidak berubah).
11. Snapshot nama dan harga pada `detail_transaksi` tetap terjaga meski master produk diubah.
12. Export Excel valid berisi 3 worksheet (`Ringkasan Transaksi`, `Detail Penjualan`, `Rekap Per Produk`). Contoh file tersedia di folder `exports/`.
13. Backup database menggunakan `sqlite3.Connection.backup()` dapat dibuat, diunduh, dan dibuka kembali. Contoh file tersedia di folder `backups/`.
14. Seluruh route menu utama (`/`, `/kasir`, `/produk`, `/kategori`, `/stok`, `/transaksi`, `/transaksi/cetak`, `/pengaturan`, `/backup`) merespons `200 OK` tanpa error, termasuk pembatalan transaksi aman.

---

## 7. Screenshot Hasil Aplikasi

*(Tambahkan screenshot tampilan aplikasi Anda di folder `screenshots/` setelah menjalankan `python app.py` pada browser, misalnya: Dashboard, Kasir, Daftar Produk, Mutasi Stok, Riwayat Transaksi, Detail Struk, dan Pengaturan Toko).*

---

## 8. Kendala yang Ditemukan dan Solusinya

1. **Kompatibilitas Database Versi Starter**: Menjalankan aplikasi baru pada file `smartpos.db` lama menyebabkan error kolom tidak ditemukan (`merek`, `status`, `diskon_nominal`).
   - *Solusi*: Menambahkan fungsi `_migrate_existing_tables()` di `init_db.py` menggunakan `PRAGMA table_info()` untuk menambahkan kolom baru secara aman tanpa menghapus data lama.
2. **Proteksi Penghapusan Produk vs Log Mutasi Stok**: Jika `mutasi_stok` memakai `ON DELETE RESTRICT`, produk baru yang belum pernah ditransaksikan menjadi gagal dihapus karena sudah punya log stok awal.
   - *Solusi*: `mutasi_stok` menggunakan `ON DELETE CASCADE`, sementara `detail_transaksi` tetap menggunakan `ON DELETE RESTRICT` sehingga produk yang sudah memiliki riwayat transaksi tetap terlindungi.
3. **Total Pendapatan Excel Saat Ada Transaksi Dibatalkan**: Rumus `=SUM(...)` biasa akan ikut menjumlahkan transaksi berstatus `DIBATALKAN`.
   - *Solusi*: Menggunakan formula Excel `=SUMIF(D2:D...,"SELESAI",G2:G...)` pada worksheet `Ringkasan Transaksi` dan memfilter `WHERE status = 'SELESAI'` pada query dashboard serta `Rekap Per Produk`.

---

## 9. Pembagian Tugas Anggota Kelompok

*(Silakan sesuaikan dengan kontribusi masing-masing anggota)*
- **Anggota 1**: Perancangan skema SQLite, migrasi, query agregasi dashboard, dan pengujian otomatis.
- **Anggota 2**: Pengembangan route Flask (kasir, diskon backend, pembatalan aman, mutasi stok, export Excel 3 sheet).
- **Anggota 3**: Redesain antarmuka Emerald & Warm Slate, interaksi JavaScript kasir, halaman cetak laporan, dan penyusunan dokumentasi.

---

## 10. Jawaban Pertanyaan Refleksi

1. **Mengapa harga pada `detail_transaksi` perlu disimpan ulang?**
   Karena harga (dan nama) produk pada tabel master `produk` dapat berubah sewaktu-waktu (kenaikan harga, promo, atau koreksi nama). Menyimpan ulang (`snapshot`) `harga_satuan` dan `nama_produk` di `detail_transaksi` menjamin riwayat transaksi, struk cetak ulang, dan laporan keuangan masa lalu tetap akurat sesuai kondisi saat transaksi terjadi.

2. **Apa perbedaan `commit()` dan `rollback()`?**
   `commit()` menyimpan seluruh perubahan dalam satu blok transaksi secara permanen ke file database SQLite. Sebaliknya, `rollback()` membatalkan seluruh perubahan yang belum di-commit apabila terjadi error di tengah proses, sehingga database kembali ke keadaan konsisten sebelum transaksi dimulai (prinsip *atomicity*).

3. **Mengapa input pengguna harus menggunakan parameterized query (`?`)?**
   Parameterized query memisahkan struktur perintah SQL dari data input pengguna. SQLite memperlakukan nilai parameter murni sebagai data, bukan kode SQL yang dieksekusi, sehingga mencegah serangan **SQL Injection** sekaligus menghindari bug akibat karakter khusus seperti tanda kutip (`'`).

4. **Mengapa stok harus diperiksa ulang di backend?**
   Validasi di frontend (HTML/JavaScript) mudah dilewati atau dimodifikasi melalui DevTools/HTTP request langsung, dan data stok di browser bisa sudah usang. Pemeriksaan ulang di backend di dalam transaksi `BEGIN IMMEDIATE` serta klausa `UPDATE produk SET stok = stok - ? WHERE id = ? AND stok >= ?` menjamin stok tidak pernah bernilai negatif.

5. **Apa manfaat `INNER JOIN` pada aplikasi ini?**
   `INNER JOIN` menggabungkan data yang saling berelasi antar tabel ternormalisasi tanpa duplikasi data master. Contohnya: menampilkan `nama_kategori` pada daftar produk (`produk` + `kategori`), menampilkan `kode_produk` pada detail struk (`detail_transaksi` + `produk`), serta menghitung produk terlaris hanya dari transaksi berstatus `SELESAI` (`detail_transaksi` + `transaksi` + `produk` + `kategori`).

6. **Apa risiko menyalin database aktif menggunakan copy file biasa?**
   Jika file `.db` disalin langsung dengan copy OS saat aplikasi sedang menulis transaksi (terutama bila memakai journal/WAL), salinan yang dihasilkan dapat berada pada kondisi setengah tertulis (*torn write*), tidak sinkron dengan file journal, atau korup saat dibuka kembali. API `sqlite3.Connection.backup()` mengelola kunci dan halaman database secara aman sehingga menghasilkan salinan yang konsisten.

7. **Fitur apa yang paling sulit dibuat dan mengapa?**
   Fitur **transaksi checkout dengan diskon + pembatalan transaksi aman yang terintegrasi dengan mutasi stok**, karena harus menjaga konsistensi lintas tiga tabel (`transaksi`, `produk`, dan `mutasi_stok`) secara atomik, mencegah pembatalan ganda (`status = 'SELESAI'`), memastikan transaksi batal tidak ikut terhitung di dashboard/Excel, dan menjaga validasi tetap ketat di backend.

8. **Jika aplikasi dikembangkan untuk banyak kasir, apa yang perlu diperbaiki?**
   Diperlukan beberapa peningkatan penting:
   - Sistem autentikasi & manajemen peran pengguna (Admin, Kasir) dengan password ter-hash (misalnya Werkzeug/Argon2) dan pencatatan `user_id` pada setiap transaksi serta mutasi stok.
   - Mode SQLite **WAL (Write-Ahead Logging)** atau migrasi ke RDBMS server (seperti PostgreSQL) untuk menangani penulisan konkuren tinggi dari banyak terminal kasir sekaligus.
   - Proteksi CSRF (Flask-WTF), HTTPS, manajemen shift kasir (buka/tutup kasir), serta audit log lengkap.
