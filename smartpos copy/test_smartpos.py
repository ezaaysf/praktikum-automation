"""Pengujian otomatis seluruh 14 skenario wajib dan fitur tambahan SmartPOS.

Jalankan dengan:
    python test_smartpos.py
"""
import sqlite3
import tempfile
import unittest
from pathlib import Path
from openpyxl import load_workbook

import app as smartpos_app
import database as smartpos_db
import init_db as smartpos_init


class SmartPOSTestSuite(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.TemporaryDirectory()
        tmp_path = Path(self.tmpdir.name)

        self.orig_db_dir = smartpos_db.DATABASE_DIR
        self.orig_db_path = smartpos_db.DATABASE_PATH
        self.orig_init_dir = smartpos_init.DATABASE_DIR
        self.orig_init_path = smartpos_init.DATABASE_PATH
        self.orig_export_dir = smartpos_app.EXPORT_DIR
        self.orig_backup_dir = smartpos_app.BACKUP_DIR

        smartpos_db.DATABASE_DIR = tmp_path / "database"
        smartpos_db.DATABASE_PATH = smartpos_db.DATABASE_DIR / "smartpos.db"
        smartpos_init.DATABASE_DIR = smartpos_db.DATABASE_DIR
        smartpos_init.DATABASE_PATH = smartpos_db.DATABASE_PATH
        smartpos_app.DATABASE_PATH = smartpos_db.DATABASE_PATH
        smartpos_app.EXPORT_DIR = tmp_path / "exports"
        smartpos_app.BACKUP_DIR = tmp_path / "backups"
        smartpos_app.EXPORT_DIR.mkdir(exist_ok=True)
        smartpos_app.BACKUP_DIR.mkdir(exist_ok=True)

        smartpos_init.initialize_database()
        smartpos_app.app.config["TESTING"] = True
        self.client = smartpos_app.app.test_client()

    def tearDown(self):
        smartpos_db.DATABASE_DIR = self.orig_db_dir
        smartpos_db.DATABASE_PATH = self.orig_db_path
        smartpos_init.DATABASE_DIR = self.orig_init_dir
        smartpos_init.DATABASE_PATH = self.orig_init_path
        smartpos_app.DATABASE_PATH = self.orig_db_path
        smartpos_app.EXPORT_DIR = self.orig_export_dir
        smartpos_app.BACKUP_DIR = self.orig_backup_dir
        self.tmpdir.cleanup()

    def test_01_02_fresh_db_and_idempotent_seed(self):
        """Skenario 1 & 2: DB dapat dibuat dari awal dan seed tidak menduplikasi data."""
        self.assertTrue(smartpos_db.DATABASE_PATH.exists())
        db = smartpos_db.get_db_connection()
        count_cat_1 = db.execute("SELECT COUNT(*) FROM kategori").fetchone()[0]
        count_prd_1 = db.execute("SELECT COUNT(*) FROM produk").fetchone()[0]
        db.close()

        # Jalankan ulang init_db.py
        smartpos_init.initialize_database()

        db = smartpos_db.get_db_connection()
        count_cat_2 = db.execute("SELECT COUNT(*) FROM kategori").fetchone()[0]
        count_prd_2 = db.execute("SELECT COUNT(*) FROM produk").fetchone()[0]
        db.close()

        self.assertEqual(count_cat_1, 5)
        self.assertEqual(count_prd_1, 15)
        self.assertEqual(count_cat_1, count_cat_2)
        self.assertEqual(count_prd_1, count_prd_2)

    def test_03_04_product_crud_and_duplicate_code(self):
        """Skenario 3 & 4: CRUD produk lengkap (termasuk merek/supplier) & tolak kode duplikat."""
        db = smartpos_db.get_db_connection()
        cat_id = db.execute("SELECT id FROM kategori WHERE nama_kategori = 'Minuman'").fetchone()["id"]
        db.close()

        # Tambah produk
        res = self.client.post(
            "/produk/tambah",
            data={
                "kode_produk": "PRD900",
                "nama_produk": "Matcha Latte Botol",
                "merek": "UjiCraft",
                "supplier": "PT Teh Hijau",
                "kategori_id": cat_id,
                "harga": 18000,
                "stok": 20,
            },
            follow_redirects=True,
        )
        self.assertEqual(res.status_code, 200)
        self.assertIn(b"Matcha Latte Botol", res.data)
        self.assertIn(b"UjiCraft", res.data)

        # Kode duplikat harus ditolak
        dup_res = self.client.post(
            "/produk/tambah",
            data={
                "kode_produk": "PRD900",
                "nama_produk": "Produk Duplikat",
                "merek": "X",
                "supplier": "Y",
                "kategori_id": cat_id,
                "harga": 10000,
                "stok": 5,
            },
            follow_redirects=True,
        )
        self.assertIn(b"Kode produk sudah digunakan", dup_res.data)

        # Edit produk
        db = smartpos_db.get_db_connection()
        pid = db.execute("SELECT id FROM produk WHERE kode_produk = 'PRD900'").fetchone()["id"]
        db.close()

        edit_res = self.client.post(
            f"/produk/edit/{pid}",
            data={
                "nama_produk": "Matcha Latte Premium",
                "merek": "UjiCraft",
                "supplier": "PT Teh Nusantara",
                "kategori_id": cat_id,
                "harga": 21000,
                "stok": 25,
            },
            follow_redirects=True,
        )
        self.assertIn(b"Matcha Latte Premium", edit_res.data)

        # Hapus produk yang belum punya riwayat transaksi
        del_res = self.client.post(f"/produk/hapus/{pid}", follow_redirects=True)
        self.assertIn(b"Produk berhasil dihapus", del_res.data)

    def test_05_search_and_price_range_filter(self):
        """Skenario 5 & Pengembangan #1: Pencarian dan filter rentang harga bekerja."""
        res = self.client.get("/produk?harga_min=10000&harga_max=20000")
        self.assertEqual(res.status_code, 200)
        self.assertIn(b"PRD001", res.data)  # 15.000
        self.assertNotIn(b"PRD005", res.data)  # 3.000
        self.assertNotIn(b"PRD010", res.data)  # 120.000

        res_brand = self.client.get("/produk?q=Logitech")
        self.assertIn(b"PRD009", res_brand.data)
        self.assertIn(b"PRD010", res_brand.data)

    def test_06_07_11_multi_item_checkout_discount_and_snapshot(self):
        """Skenario 6, 7, 11 & Pengembangan #4: Multi-item, diskon backend, stok berkurang, snapshot terjaga."""
        db = smartpos_db.get_db_connection()
        p1 = db.execute("SELECT * FROM produk WHERE kode_produk = 'PRD001'").fetchone()  # 15000, stok 30
        p2 = db.execute("SELECT * FROM produk WHERE kode_produk = 'PRD004'").fetchone()  # 8000, stok 20
        db.close()

        # Subtotal = 2*15000 + 3*8000 = 54000; Diskon 10% = 5400; Total = 48600; Bayar = 50000; Kembalian = 1400
        res = self.client.post(
            "/kasir/checkout",
            data={
                "items": f"{p1['id']}:2,{p2['id']}:3",
                "diskon_tipe": "PERSEN",
                "diskon_nilai": 10,
                "jumlah_bayar": 50000,
            },
            follow_redirects=True,
        )
        self.assertEqual(res.status_code, 200)
        self.assertIn(b"berhasil disimpan", res.data)

        db = smartpos_db.get_db_connection()
        p1_after = db.execute("SELECT stok FROM produk WHERE id = ?", (p1["id"],)).fetchone()["stok"]
        p2_after = db.execute("SELECT stok FROM produk WHERE id = ?", (p2["id"],)).fetchone()["stok"]
        trx = db.execute("SELECT * FROM transaksi ORDER BY id DESC LIMIT 1").fetchone()
        # Ubah nama dan harga produk setelah transaksi untuk menguji snapshot
        db.execute("UPDATE produk SET nama_produk = 'Nama Baru', harga = 99999 WHERE id = ?", (p1["id"],))
        db.commit()
        detail = db.execute(
            "SELECT nama_produk, harga_satuan FROM detail_transaksi WHERE transaksi_id = ? AND produk_id = ?",
            (trx["id"], p1["id"]),
        ).fetchone()
        db.close()

        self.assertEqual(p1_after, p1["stok"] - 2)
        self.assertEqual(p2_after, p2["stok"] - 3)
        self.assertEqual(trx["subtotal_awal"], 54000)
        self.assertEqual(trx["diskon_nominal"], 5400)
        self.assertEqual(trx["total_harga"], 48600)
        self.assertEqual(trx["kembalian"], 1400)
        # Snapshot nama dan harga saat transaksi tetap tidak berubah
        self.assertEqual(detail["nama_produk"], p1["nama_produk"])
        self.assertEqual(detail["harga_satuan"], p1["harga"])

    def test_08_09_10_insufficient_stock_payment_and_rollback(self):
        """Skenario 8, 9, 10: Stok kurang, bayar kurang, diskon invalid -> ditolak & rollback atomik."""
        db = smartpos_db.get_db_connection()
        p1 = db.execute("SELECT * FROM produk WHERE kode_produk = 'PRD001'").fetchone()  # stok 30
        p15 = db.execute("SELECT * FROM produk WHERE kode_produk = 'PRD015'").fetchone()  # stok 5
        db.close()

        # Item pertama cukup (2), item kedua melebihi stok (99) -> harus ROLLBACK penuh
        res_stock = self.client.post(
            "/kasir/checkout",
            data={
                "items": f"{p1['id']}:2,{p15['id']}:99",
                "diskon_tipe": "NOMINAL",
                "diskon_nilai": 0,
                "jumlah_bayar": 5000000,
            },
            follow_redirects=True,
        )
        self.assertIn(b"tidak mencukupi", res_stock.data)

        # Pembayaran kurang
        res_pay = self.client.post(
            "/kasir/checkout",
            data={
                "items": f"{p1['id']}:2",
                "diskon_tipe": "NOMINAL",
                "diskon_nilai": 0,
                "jumlah_bayar": 1000,
            },
            follow_redirects=True,
        )
        self.assertIn(b"kurang dari total belanja", res_pay.data)

        # Diskon persen > 100 ditolak backend
        res_disc = self.client.post(
            "/kasir/checkout",
            data={
                "items": f"{p1['id']}:1",
                "diskon_tipe": "PERSEN",
                "diskon_nilai": 150,
                "jumlah_bayar": 20000,
            },
            follow_redirects=True,
        )
        self.assertIn(b"tidak boleh melebihi 100%", res_disc.data)

        # Verifikasi rollback: stok p1 tetap utuh & tidak ada transaksi tersimpan
        db = smartpos_db.get_db_connection()
        p1_stock = db.execute("SELECT stok FROM produk WHERE id = ?", (p1["id"],)).fetchone()["stok"]
        trx_count = db.execute("SELECT COUNT(*) FROM transaksi").fetchone()[0]
        db.close()

        self.assertEqual(p1_stock, p1["stok"])
        self.assertEqual(trx_count, 0)

    def test_12_13_excel_3_sheets_and_backup_download(self):
        """Skenario 12, 13 & Pengembangan #5: Export Excel 3 worksheet & backup valid."""
        db = smartpos_db.get_db_connection()
        p1 = db.execute("SELECT * FROM produk WHERE kode_produk = 'PRD001'").fetchone()
        db.close()

        self.client.post(
            "/kasir/checkout",
            data={"items": f"{p1['id']}:3", "diskon_tipe": "NOMINAL", "diskon_nilai": 5000, "jumlah_bayar": 50000},
        )

        # Export Excel
        res_excel = self.client.get("/transaksi/export")
        self.assertEqual(res_excel.status_code, 200)
        res_excel.close()
        excel_files = list(smartpos_app.EXPORT_DIR.glob("*.xlsx"))
        self.assertEqual(len(excel_files), 1)
        wb = load_workbook(excel_files[0])
        self.assertEqual(
            wb.sheetnames,
            ["Ringkasan Transaksi", "Detail Penjualan", "Rekap Per Produk"],
        )
        self.assertEqual(wb["Rekap Per Produk"]["C2"].value, p1["nama_produk"])
        self.assertEqual(wb["Rekap Per Produk"]["E2"].value, 3)

        # Buat & unduh backup
        res_bk = self.client.post("/backup/create", follow_redirects=True)
        self.assertIn(b"berhasil dibuat", res_bk.data)
        backup_files = list(smartpos_app.BACKUP_DIR.glob("*.db"))
        self.assertEqual(len(backup_files), 1)

        dl_res = self.client.get(f"/backup/download/{backup_files[0].name}")
        self.assertEqual(dl_res.status_code, 200)
        dl_res.close()

        # Pastikan file backup bisa dibuka dan berisi data utuh
        conn = sqlite3.connect(backup_files[0])
        self.assertEqual(conn.execute("SELECT COUNT(*) FROM transaksi").fetchone()[0], 1)
        conn.close()

    def test_14_all_main_routes_and_extra_features(self):
        """Skenario 14 + Pembatalan transaksi aman, mutasi stok, pengaturan toko."""
        db = smartpos_db.get_db_connection()
        p1 = db.execute("SELECT * FROM produk WHERE kode_produk = 'PRD001'").fetchone()
        db.close()

        # Buat transaksi lalu batalkan secara aman
        self.client.post(
            "/kasir/checkout",
            data={"items": f"{p1['id']}:4", "diskon_tipe": "NOMINAL", "diskon_nilai": 0, "jumlah_bayar": 60000},
        )
        db = smartpos_db.get_db_connection()
        trx_id = db.execute("SELECT id FROM transaksi ORDER BY id DESC LIMIT 1").fetchone()["id"]
        db.close()

        cancel_res = self.client.post(
            f"/transaksi/{trx_id}/batal",
            data={"alasan_batal": "Salah input jumlah oleh kasir"},
            follow_redirects=True,
        )
        self.assertIn(b"berhasil dibatalkan", cancel_res.data)

        # Stok harus kembali utuh seperti semula
        db = smartpos_db.get_db_connection()
        restored_stock = db.execute("SELECT stok FROM produk WHERE id = ?", (p1["id"],)).fetchone()["stok"]
        db.close()
        self.assertEqual(restored_stock, p1["stok"])

        # Catat restok manual
        restok_res = self.client.post(
            "/stok/mutasi",
            data={
                "produk_id": p1["id"],
                "tipe": "MASUK",
                "jumlah": 10,
                "keterangan": "Restok mingguan supplier",
                "referensi": "PO-001",
            },
            follow_redirects=True,
        )
        self.assertIn(b"berhasil dicatat", restok_res.data)

        # Simpan pengaturan toko
        set_res = self.client.post(
            "/pengaturan",
            data={
                "nama_toko": "Toko Berkah Digital",
                "tagline": "Cepat & Akurat",
                "alamat": "Jl. Diponegoro No. 10, Bandung",
                "telepon": "0811-2233-4455",
                "pesan_struk": "Terima kasih sudah berbelanja!",
                "batas_stok_rendah": 8,
            },
            follow_redirects=True,
        )
        self.assertIn(b"Toko Berkah Digital", set_res.data)

        # Akses seluruh menu utama tanpa error
        for path in [
            "/",
            "/kasir",
            "/produk",
            "/produk/tambah",
            "/kategori",
            "/stok",
            "/transaksi",
            f"/transaksi/{trx_id}",
            "/transaksi/cetak",
            "/pengaturan",
            "/backup",
        ]:
            resp = self.client.get(path)
            self.assertEqual(resp.status_code, 200, f"Route {path} gagal diakses!")


if __name__ == "__main__":
    unittest.main(verbosity=2)
