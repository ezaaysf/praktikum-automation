"""Aplikasi utama SmartPOS berbasis Flask dan SQLite (tanpa ORM)."""
import os
import re
import sqlite3
from datetime import datetime
from pathlib import Path
from flask import (
    Flask,
    flash,
    redirect,
    render_template,
    request,
    send_from_directory,
    url_for,
)
from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from database import BASE_DIR, DATABASE_PATH, get_db_connection, get_store_settings
from init_db import initialize_database

app = Flask(__name__)
app.secret_key = os.environ.get("SMARTPOS_SECRET_KEY", "smartpos-development-key")

EXPORT_DIR = BASE_DIR / "exports"
BACKUP_DIR = BASE_DIR / "backups"
EXPORT_DIR.mkdir(exist_ok=True)
BACKUP_DIR.mkdir(exist_ok=True)

PRODUCT_CODE_PATTERN = re.compile(r"^[A-Za-z0-9_-]{3,20}$")


# ---------------------------------------------------------------------------
# Filter Template & Context Processor
# ---------------------------------------------------------------------------

def format_rupiah(value):
    """Memformat bilangan bulat Rupiah menjadi format Rp15.000."""
    return f"Rp{int(value or 0):,}".replace(",", ".")


def format_timestamp(epoch_seconds):
    """Mengubah unix timestamp file menjadi format tanggal waktu terbaca."""
    return datetime.fromtimestamp(epoch_seconds).strftime("%d/%m/%Y %H:%M:%S")


app.jinja_env.filters["rupiah"] = format_rupiah
app.jinja_env.filters["format_timestamp"] = format_timestamp


@app.context_processor
def inject_global_context():
    """Menyediakan profil toko aktif ke seluruh template Jinja2."""
    db = get_db_connection()
    try:
        store = get_store_settings(db)
    except sqlite3.OperationalError:
        store = {
            "nama_toko": "SmartPOS Nusantara",
            "tagline": "Sistem Kasir & Inventori Pintar",
            "alamat": "Jl. Merdeka No. 45, Bandung",
            "telepon": "0812-3456-7890",
            "pesan_struk": "Terima kasih telah berbelanja!",
            "batas_stok_rendah": 5,
        }
    finally:
        db.close()
    return {"store": store}


# ---------------------------------------------------------------------------
# Helper Validasi Input
# ---------------------------------------------------------------------------

def parse_required_int(form, field, label, minimum=0, maximum=None):
    """Memvalidasi input form agar berupa bilangan bulat dalam rentang yang sah."""
    raw = form.get(field, "").strip()
    if raw == "":
        raise ValueError(f"{label} wajib diisi.")
    try:
        value = int(raw)
    except ValueError:
        raise ValueError(f"{label} harus berupa angka bulat.")
    if value < minimum:
        raise ValueError(f"{label} minimal bernilai {minimum}.")
    if maximum is not None and value > maximum:
        raise ValueError(f"{label} maksimal bernilai {maximum}.")
    return value


def parse_optional_int(args, field, label, minimum=0):
    """Memvalidasi parameter query opsional berupa angka bulat non-negatif."""
    raw = args.get(field, "").strip()
    if raw == "":
        return None
    try:
        value = int(raw)
    except ValueError:
        raise ValueError(f"{label} harus berupa angka bulat.")
    if value < minimum:
        raise ValueError(f"{label} tidak boleh kurang dari {minimum}.")
    return value


def validate_date_str(raw_date, label):
    """Memvalidasi format tanggal YYYY-MM-DD."""
    if not raw_date:
        return ""
    try:
        datetime.strptime(raw_date, "%Y-%m-%d")
        return raw_date
    except ValueError:
        raise ValueError(f"Format {label} tidak valid (gunakan YYYY-MM-DD).")


# ---------------------------------------------------------------------------
# Dashboard & Analitik Penjualan
# ---------------------------------------------------------------------------

@app.route("/")
def dashboard():
    db = get_db_connection()
    try:
        store = get_store_settings(db)
        low_threshold = int(store["batas_stok_rendah"])
        today = datetime.now().strftime("%Y-%m-%d")

        # MATERI 4: SELECT agregasi COUNT dan SUM untuk ringkasan inventori
        inventory_stats = db.execute(
            """SELECT
                COUNT(*) AS total_produk,
                COALESCE(SUM(stok), 0) AS total_stok,
                COALESCE(SUM(harga * stok), 0) AS nilai_inventori
            FROM produk"""
        ).fetchone()

        # Ringkasan transaksi hari ini (hanya menghitung transaksi berstatus SELESAI)
        today_stats = db.execute(
            """SELECT
                COUNT(*) AS jumlah,
                COALESCE(SUM(total_harga), 0) AS pendapatan,
                COALESCE(SUM(diskon_nominal), 0) AS total_diskon
            FROM transaksi
            WHERE date(tanggal_transaksi) = ? AND status = 'SELESAI'""",
            (today,),
        ).fetchone()

        # MATERI 9 & 8: INNER JOIN produk-kategori dengan filter batas stok rendah
        low_stock = db.execute(
            """SELECT p.*, k.nama_kategori
            FROM produk p
            INNER JOIN kategori k ON k.id = p.kategori_id
            WHERE p.stok <= ?
            ORDER BY p.stok ASC, p.nama_produk ASC""",
            (low_threshold,),
        ).fetchall()

        # PENGEMBANGAN #2: 5 Produk Terlaris memakai SUM(), GROUP BY, ORDER BY, dan LIMIT
        top_products = db.execute(
            """SELECT
                d.produk_id,
                p.kode_produk,
                d.nama_produk,
                k.nama_kategori,
                SUM(d.jumlah) AS total_terjual,
                SUM(d.subtotal) AS total_omzet
            FROM detail_transaksi d
            INNER JOIN transaksi t ON t.id = d.transaksi_id
            INNER JOIN produk p ON p.id = d.produk_id
            INNER JOIN kategori k ON k.id = p.kategori_id
            WHERE t.status = 'SELESAI'
            GROUP BY d.produk_id, p.kode_produk, d.nama_produk, k.nama_kategori
            ORDER BY total_terjual DESC, total_omzet DESC
            LIMIT 5"""
        ).fetchall()

        # PENGEMBANGAN #3: Ringkasan & grafik pendapatan per tanggal (7 hari aktif terakhir)
        daily_rows = db.execute(
            """SELECT
                date(tanggal_transaksi) AS tanggal,
                COUNT(*) AS jumlah_transaksi,
                COALESCE(SUM(total_harga), 0) AS pendapatan
            FROM transaksi
            WHERE status = 'SELESAI'
            GROUP BY date(tanggal_transaksi)
            ORDER BY tanggal DESC
            LIMIT 7"""
        ).fetchall()

        # Urutkan kronologis (lama -> baru) untuk tampilan grafik batang
        daily_revenue = list(reversed([dict(row) for row in daily_rows]))
        max_revenue = max((item["pendapatan"] for item in daily_revenue), default=0)
        for item in daily_revenue:
            item["persen"] = (
                round((item["pendapatan"] / max_revenue) * 100)
                if max_revenue > 0
                else 0
            )

        # MATERI 8: ORDER BY dan LIMIT untuk 5 transaksi terakhir
        latest_transactions = db.execute(
            """SELECT *
            FROM transaksi
            ORDER BY tanggal_transaksi DESC, id DESC
            LIMIT 5"""
        ).fetchall()
    finally:
        db.close()

    return render_template(
        "dashboard.html",
        title="Dashboard",
        stats=inventory_stats,
        today_stats=today_stats,
        low_stock=low_stock,
        top_products=top_products,
        daily_revenue=daily_revenue,
        latest=latest_transactions,
    )


# ---------------------------------------------------------------------------
# Manajemen Kategori (CRUD)
# ---------------------------------------------------------------------------

@app.route("/kategori")
def kategori():
    db = get_db_connection()
    try:
        # MATERI 9: LEFT JOIN + GROUP BY untuk menghitung jumlah produk tiap kategori
        rows = db.execute(
            """SELECT k.*, COUNT(p.id) AS jumlah_produk
            FROM kategori k
            LEFT JOIN produk p ON p.kategori_id = k.id
            GROUP BY k.id
            ORDER BY k.nama_kategori ASC"""
        ).fetchall()
    finally:
        db.close()
    return render_template("kategori.html", title="Kategori", categories=rows)


@app.post("/kategori/tambah")
def kategori_tambah():
    name = request.form.get("nama_kategori", "").strip()
    if len(name) < 2 or len(name) > 60:
        flash("Nama kategori wajib diisi (2 hingga 60 karakter).", "danger")
        return redirect(url_for("kategori"))

    db = get_db_connection()
    try:
        # MATERI 3: Parameterized INSERT dengan placeholder (?)
        db.execute("INSERT INTO kategori (nama_kategori) VALUES (?)", (name,))
        db.commit()
        flash(f"Kategori '{name}' berhasil ditambahkan.", "success")
    except sqlite3.IntegrityError:
        flash("Nama kategori sudah digunakan.", "danger")
    finally:
        db.close()
    return redirect(url_for("kategori"))


@app.post("/kategori/edit/<int:category_id>")
def kategori_edit(category_id):
    name = request.form.get("nama_kategori", "").strip()
    if len(name) < 2 or len(name) > 60:
        flash("Nama kategori wajib diisi (2 hingga 60 karakter).", "danger")
        return redirect(url_for("kategori"))

    db = get_db_connection()
    try:
        # MATERI 5: Parameterized UPDATE kategori
        updated = db.execute(
            "UPDATE kategori SET nama_kategori = ? WHERE id = ?",
            (name, category_id),
        )
        if updated.rowcount == 0:
            flash("Kategori tidak ditemukan.", "danger")
        else:
            db.commit()
            flash("Kategori berhasil diperbarui.", "success")
    except sqlite3.IntegrityError:
        flash("Nama kategori sudah digunakan oleh kategori lain.", "danger")
    finally:
        db.close()
    return redirect(url_for("kategori"))


@app.post("/kategori/hapus/<int:category_id>")
def kategori_hapus(category_id):
    db = get_db_connection()
    try:
        # Cek apakah kategori masih dipakai pada tabel produk sebelum dihapus
        used_count = db.execute(
            "SELECT COUNT(*) AS jumlah FROM produk WHERE kategori_id = ?",
            (category_id,),
        ).fetchone()["jumlah"]
        if used_count > 0:
            flash(
                f"Kategori tidak dapat dihapus karena masih digunakan oleh {used_count} produk.",
                "danger",
            )
        else:
            # MATERI 6: Parameterized DELETE
            db.execute("DELETE FROM kategori WHERE id = ?", (category_id,))
            db.commit()
            flash("Kategori berhasil dihapus.", "success")
    finally:
        db.close()
    return redirect(url_for("kategori"))


# ---------------------------------------------------------------------------
# Manajemen Produk (CRUD + Filter Rentang Harga + Merek/Supplier)
# ---------------------------------------------------------------------------

def render_product_form(product=None, form_data=None):
    db = get_db_connection()
    try:
        categories = db.execute(
            "SELECT * FROM kategori ORDER BY nama_kategori ASC"
        ).fetchall()
    finally:
        db.close()
    return render_template(
        "produk_form.html",
        title="Edit Produk" if product else "Tambah Produk",
        product=product,
        form_data=form_data,
        categories=categories,
    )


@app.route("/produk")
def produk():
    keyword = request.args.get("q", "").strip()
    category = request.args.get("kategori", "").strip()
    low = request.args.get("stok_rendah", "")
    sort = request.args.get("sort", "nama")
    harga_min_raw = request.args.get("harga_min", "").strip()
    harga_max_raw = request.args.get("harga_max", "").strip()

    harga_min = None
    harga_max = None
    try:
        harga_min = parse_optional_int(request.args, "harga_min", "Harga minimum", 0)
        harga_max = parse_optional_int(request.args, "harga_max", "Harga maksimum", 0)
        if harga_min is not None and harga_max is not None and harga_min > harga_max:
            raise ValueError("Harga minimum tidak boleh lebih besar dari harga maksimum.")
    except ValueError as err:
        flash(str(err), "warning")
        harga_min = None
        harga_max = None

    # Allowlist kolom pengurutan untuk mencegah SQL injection pada klausa ORDER BY
    allowed_sorts = {
        "nama": "p.nama_produk ASC",
        "harga_asc": "p.harga ASC",
        "harga_desc": "p.harga DESC",
        "stok": "p.stok ASC, p.nama_produk ASC",
        "terbaru": "p.id DESC",
    }

    db = get_db_connection()
    try:
        store = get_store_settings(db)
        low_threshold = int(store["batas_stok_rendah"])

        clauses = []
        params = []

        # MATERI 7: Pencarian menggunakan LIKE dan parameterized placeholder (?)
        if keyword:
            clauses.append(
                "(p.kode_produk LIKE ? OR p.nama_produk LIKE ? OR p.merek LIKE ? OR p.supplier LIKE ?)"
            )
            like_pattern = f"%{keyword}%"
            params.extend([like_pattern, like_pattern, like_pattern, like_pattern])

        if category.isdigit():
            clauses.append("p.kategori_id = ?")
            params.append(int(category))

        # PENGEMBANGAN #1: Filter produk berdasarkan rentang harga
        if harga_min is not None:
            clauses.append("p.harga >= ?")
            params.append(harga_min)
        if harga_max is not None:
            clauses.append("p.harga <= ?")
            params.append(harga_max)

        if low:
            clauses.append("p.stok <= ?")
            params.append(low_threshold)

        # MATERI 9: INNER JOIN antara tabel produk dan kategori
        sql = (
            "SELECT p.*, k.nama_kategori "
            "FROM produk p "
            "INNER JOIN kategori k ON p.kategori_id = k.id"
        )
        if clauses:
            sql += " WHERE " + " AND ".join(clauses)
        sql += " ORDER BY " + allowed_sorts.get(sort, allowed_sorts["nama"])

        products = db.execute(sql, params).fetchall()
        categories = db.execute(
            "SELECT * FROM kategori ORDER BY nama_kategori ASC"
        ).fetchall()
    finally:
        db.close()

    return render_template(
        "produk.html",
        title="Daftar Produk",
        products=products,
        categories=categories,
        q=keyword,
        selected_category=category,
        harga_min=harga_min_raw,
        harga_max=harga_max_raw,
        low=low,
        sort=sort,
    )


@app.route("/produk/tambah", methods=["GET", "POST"])
def produk_tambah():
    if request.method == "GET":
        return render_product_form()

    form_data = request.form.to_dict()
    db = None
    try:
        code = request.form.get("kode_produk", "").strip().upper()
        name = request.form.get("nama_produk", "").strip()
        brand = request.form.get("merek", "").strip() or "-"
        supplier = request.form.get("supplier", "").strip() or "-"
        category_id = parse_required_int(request.form, "kategori_id", "Kategori", 1)
        price = parse_required_int(request.form, "harga", "Harga", 0)
        stock = parse_required_int(request.form, "stok", "Stok", 0)

        if not PRODUCT_CODE_PATTERN.match(code):
            raise ValueError(
                "Kode produk harus 3-20 karakter dan hanya berisi huruf, angka, tanda hubung (-), atau garis bawah (_)."
            )
        if len(name) < 2 or len(name) > 100:
            raise ValueError("Nama produk harus terdiri dari 2 hingga 100 karakter.")
        if len(brand) > 80 or len(supplier) > 80:
            raise ValueError("Merek dan supplier maksimal 80 karakter.")

        db = get_db_connection()
        db.execute("BEGIN IMMEDIATE")

        # Validasi kategori tersedia
        cat_exists = db.execute(
            "SELECT id FROM kategori WHERE id = ?", (category_id,)
        ).fetchone()
        if not cat_exists:
            raise ValueError("Kategori yang dipilih tidak valid.")

        # MATERI 3: Parameterized INSERT produk lengkap dengan merek dan supplier
        cursor = db.execute(
            """INSERT INTO produk
            (kode_produk, nama_produk, merek, supplier, kategori_id, harga, stok)
            VALUES (?, ?, ?, ?, ?, ?, ?)""",
            (code, name, brand, supplier, category_id, price, stock),
        )
        new_product_id = cursor.lastrowid

        # Catat mutasi stok awal apabila stok > 0
        if stock > 0:
            now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            db.execute(
                """INSERT INTO mutasi_stok
                (produk_id, tipe, jumlah, stok_sebelum, stok_sesudah, keterangan, referensi, created_at)
                VALUES (?, 'MASUK', ?, 0, ?, ?, ?, ?)""",
                (new_product_id, stock, stock, "Stok awal produk baru", code, now_str),
            )

        db.commit()
        flash(f"Produk '{name}' ({code}) berhasil ditambahkan.", "success")
        return redirect(url_for("produk"))
    except sqlite3.IntegrityError:
        if db is not None:
            db.rollback()
        flash("Gagal menambah produk: Kode produk sudah digunakan.", "danger")
        return render_product_form(form_data=form_data)
    except ValueError as err:
        if db is not None:
            db.rollback()
        flash(f"Gagal menambah produk: {err}", "danger")
        return render_product_form(form_data=form_data)
    finally:
        if db is not None:
            db.close()


@app.route("/produk/edit/<int:product_id>", methods=["GET", "POST"])
def produk_edit(product_id):
    db = get_db_connection()
    product = db.execute("SELECT * FROM produk WHERE id = ?", (product_id,)).fetchone()
    db.close()

    if not product:
        flash("Produk tidak ditemukan.", "danger")
        return redirect(url_for("produk"))

    if request.method == "GET":
        return render_product_form(product=product)

    form_data = request.form.to_dict()
    db = None
    try:
        name = request.form.get("nama_produk", "").strip()
        brand = request.form.get("merek", "").strip() or "-"
        supplier = request.form.get("supplier", "").strip() or "-"
        category_id = parse_required_int(request.form, "kategori_id", "Kategori", 1)
        price = parse_required_int(request.form, "harga", "Harga", 0)
        new_stock = parse_required_int(request.form, "stok", "Stok", 0)

        if len(name) < 2 or len(name) > 100:
            raise ValueError("Nama produk harus terdiri dari 2 hingga 100 karakter.")
        if len(brand) > 80 or len(supplier) > 80:
            raise ValueError("Merek dan supplier maksimal 80 karakter.")

        db = get_db_connection()
        db.execute("BEGIN IMMEDIATE")

        current = db.execute(
            "SELECT * FROM produk WHERE id = ?", (product_id,)
        ).fetchone()
        if not current:
            raise ValueError("Produk tidak ditemukan.")

        old_stock = int(current["stok"])

        # MATERI 5: Parameterized UPDATE data produk
        db.execute(
            """UPDATE produk
            SET nama_produk = ?, merek = ?, supplier = ?, kategori_id = ?, harga = ?, stok = ?
            WHERE id = ?""",
            (name, brand, supplier, category_id, price, new_stock, product_id),
        )

        # Catat selisih stok otomatis ke tabel mutasi_stok bila stok berubah
        diff = new_stock - old_stock
        if diff != 0:
            now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            tipe = "MASUK" if diff > 0 else "KELUAR"
            db.execute(
                """INSERT INTO mutasi_stok
                (produk_id, tipe, jumlah, stok_sebelum, stok_sesudah, keterangan, referensi, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    product_id,
                    tipe,
                    abs(diff),
                    old_stock,
                    new_stock,
                    "Penyesuaian stok saat edit produk",
                    current["kode_produk"],
                    now_str,
                ),
            )

        db.commit()
        flash(f"Produk '{name}' berhasil diperbarui.", "success")
        return redirect(url_for("produk"))
    except (ValueError, sqlite3.IntegrityError) as err:
        if db is not None:
            db.rollback()
        flash(f"Gagal mengubah produk: {err}", "danger")
        return render_product_form(product=product, form_data=form_data)
    finally:
        if db is not None:
            db.close()


@app.post("/produk/hapus/<int:product_id>")
def produk_hapus(product_id):
    db = get_db_connection()
    try:
        # MATERI 6: DELETE terlindungi FOREIGN KEY ON DELETE RESTRICT dari detail_transaksi
        db.execute("DELETE FROM produk WHERE id = ?", (product_id,))
        db.commit()
        flash("Produk berhasil dihapus.", "success")
    except sqlite3.IntegrityError:
        flash(
            "Produk tidak dapat dihapus karena sudah memiliki riwayat transaksi.",
            "danger",
        )
    finally:
        db.close()
    return redirect(url_for("produk"))


# ---------------------------------------------------------------------------
# Laporan & Pencatatan Mutasi Stok Masuk / Keluar (Pengembangan #8)
# ---------------------------------------------------------------------------

@app.route("/stok")
def stok_laporan():
    tipe = request.args.get("tipe", "").strip().upper()
    produk_id = request.args.get("produk_id", "").strip()
    start = request.args.get("mulai", "").strip()
    end = request.args.get("sampai", "").strip()

    try:
        start = validate_date_str(start, "tanggal mulai")
        end = validate_date_str(end, "tanggal sampai")
        if start and end and start > end:
            raise ValueError("Tanggal mulai tidak boleh melebihi tanggal sampai.")
    except ValueError as err:
        flash(str(err), "warning")
        start, end = "", ""

    clauses = []
    params = []

    if tipe in ("MASUK", "KELUAR"):
        clauses.append("m.tipe = ?")
        params.append(tipe)
    else:
        tipe = ""

    if produk_id.isdigit():
        clauses.append("m.produk_id = ?")
        params.append(int(produk_id))

    if start:
        clauses.append("date(m.created_at) >= ?")
        params.append(start)
    if end:
        clauses.append("date(m.created_at) <= ?")
        params.append(end)

    where_sql = (" WHERE " + " AND ".join(clauses)) if clauses else ""

    db = get_db_connection()
    try:
        # INNER JOIN mutasi_stok dengan produk untuk menampilkan detail pergerakan stok
        movements = db.execute(
            f"""SELECT m.*, p.kode_produk, p.nama_produk, p.stok AS stok_saat_ini
            FROM mutasi_stok m
            INNER JOIN produk p ON p.id = m.produk_id
            {where_sql}
            ORDER BY m.created_at DESC, m.id DESC""",
            params,
        ).fetchall()

        # Agregasi total stok masuk dan keluar sesuai filter aktif
        summary = db.execute(
            f"""SELECT
                COALESCE(SUM(CASE WHEN m.tipe = 'MASUK' THEN m.jumlah ELSE 0 END), 0) AS total_masuk,
                COALESCE(SUM(CASE WHEN m.tipe = 'KELUAR' THEN m.jumlah ELSE 0 END), 0) AS total_keluar,
                COUNT(*) AS total_catatan
            FROM mutasi_stok m
            {where_sql}""",
            params,
        ).fetchone()

        products = db.execute(
            "SELECT id, kode_produk, nama_produk, stok FROM produk ORDER BY nama_produk ASC"
        ).fetchall()
    finally:
        db.close()

    return render_template(
        "stok.html",
        title="Laporan Stok",
        movements=movements,
        summary=summary,
        products=products,
        tipe=tipe,
        selected_produk=produk_id,
        start=start,
        end=end,
    )


@app.post("/stok/mutasi")
def stok_mutasi_tambah():
    """Mencatat stok masuk (restok) atau stok keluar (penyesuaian) secara atomik."""
    db = None
    try:
        product_id = parse_required_int(request.form, "produk_id", "Produk", 1)
        tipe = request.form.get("tipe", "").strip().upper()
        qty = parse_required_int(request.form, "jumlah", "Jumlah", 1)
        note = request.form.get("keterangan", "").strip()
        ref = request.form.get("referensi", "").strip() or "MANUAL"

        if tipe not in ("MASUK", "KELUAR"):
            raise ValueError("Tipe mutasi harus MASUK atau KELUAR.")
        if len(note) < 3 or len(note) > 150:
            raise ValueError("Keterangan mutasi wajib diisi (3 hingga 150 karakter).")

        db = get_db_connection()
        # MATERI 11: Transaksi atomik untuk pembaruan stok + pencatatan log mutasi
        db.execute("BEGIN IMMEDIATE")

        product = db.execute(
            "SELECT id, nama_produk, stok FROM produk WHERE id = ?",
            (product_id,),
        ).fetchone()
        if not product:
            raise ValueError("Produk tidak ditemukan.")

        old_stock = int(product["stok"])
        if tipe == "KELUAR" and old_stock < qty:
            raise ValueError(
                f"Stok '{product['nama_produk']}' tidak mencukupi (tersedia {old_stock})."
            )

        new_stock = old_stock + qty if tipe == "MASUK" else old_stock - qty
        if tipe == "KELUAR":
            updated = db.execute(
                "UPDATE produk SET stok = stok - ? WHERE id = ? AND stok >= ?",
                (qty, product_id, qty),
            )
            if updated.rowcount != 1:
                raise ValueError("Gagal mengurangi stok karena stok berubah.")
        else:
            db.execute(
                "UPDATE produk SET stok = stok + ? WHERE id = ?",
                (qty, product_id),
            )

        now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        db.execute(
            """INSERT INTO mutasi_stok
            (produk_id, tipe, jumlah, stok_sebelum, stok_sesudah, keterangan, referensi, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
            (product_id, tipe, qty, old_stock, new_stock, note, ref, now_str),
        )

        db.commit()
        flash(
            f"Mutasi stok {tipe} ({qty} unit) untuk '{product['nama_produk']}' berhasil dicatat.",
            "success",
        )
    except Exception as err:
        if db is not None:
            db.rollback()
        flash(f"Gagal mencatat mutasi stok: {err}", "danger")
    finally:
        if db is not None:
            db.close()

    return redirect(url_for("stok_laporan"))


# ---------------------------------------------------------------------------
# Kasir & Checkout Transaksi (Atomicity + Validasi Diskon Backend)
# ---------------------------------------------------------------------------

@app.route("/kasir")
def kasir():
    db = get_db_connection()
    try:
        # Hanya menampilkan produk yang stoknya masih tersedia (> 0)
        products = db.execute(
            """SELECT p.*, k.nama_kategori
            FROM produk p
            INNER JOIN kategori k ON k.id = p.kategori_id
            WHERE p.stok > 0
            ORDER BY p.nama_produk ASC"""
        ).fetchall()
        categories = db.execute(
            "SELECT * FROM kategori ORDER BY nama_kategori ASC"
        ).fetchall()
    finally:
        db.close()
    return render_template(
        "kasir.html",
        title="Kasir",
        products=products,
        categories=categories,
    )


@app.post("/kasir/checkout")
def checkout():
    db = None
    try:
        raw_items = request.form.get("items", "").strip()
        payment = parse_required_int(request.form, "jumlah_bayar", "Jumlah bayar", 0)
        diskon_tipe = request.form.get("diskon_tipe", "NOMINAL").strip().upper()
        diskon_nilai = parse_required_int(
            {"diskon_nilai": request.form.get("diskon_nilai", "0") or "0"},
            "diskon_nilai",
            "Diskon",
            0,
        )

        if diskon_tipe not in ("NOMINAL", "PERSEN"):
            raise ValueError("Tipe diskon tidak valid.")

        # Parse keranjang dengan format "produk_id:qty,produk_id:qty"
        requested = {}
        for part in raw_items.split(","):
            part = part.strip()
            if not part:
                continue
            pieces = part.split(":")
            if len(pieces) != 2:
                raise ValueError("Format item keranjang tidak valid.")
            pid = int(pieces[0])
            qty = int(pieces[1])
            requested[pid] = requested.get(pid, 0) + qty

        if not requested:
            raise ValueError("Keranjang masih kosong.")
        if any(qty <= 0 for qty in requested.values()):
            raise ValueError("Jumlah pembelian setiap produk minimal 1.")

        db = get_db_connection()
        # MATERI 11: BEGIN IMMEDIATE mengunci transaksi tulis agar atomik
        db.execute("BEGIN IMMEDIATE")

        verified_items = []
        for pid, qty in requested.items():
            # Validasi ulang harga & stok langsung dari database (bukan percaya input frontend)
            product = db.execute(
                "SELECT * FROM produk WHERE id = ?",
                (pid,),
            ).fetchone()
            if not product:
                raise ValueError("Salah satu produk tidak ditemukan di database.")
            if int(product["stok"]) < qty:
                raise ValueError(
                    f"Stok {product['nama_produk']} tidak mencukupi (tersedia {product['stok']}, diminta {qty})."
                )
            verified_items.append((product, qty))

        subtotal_awal = sum(int(p["harga"]) * qty for p, qty in verified_items)

        # PENGEMBANGAN #4: Validasi diskon sepenuhnya di backend
        if diskon_tipe == "PERSEN":
            if diskon_nilai > 100:
                raise ValueError("Diskon persentase tidak boleh melebihi 100%.")
            diskon_nominal = (subtotal_awal * diskon_nilai) // 100
        else:
            if diskon_nilai > subtotal_awal:
                raise ValueError("Diskon nominal tidak boleh melebihi subtotal transaksi.")
            diskon_nominal = diskon_nilai

        total_harga = subtotal_awal - diskon_nominal
        if payment < total_harga:
            raise ValueError(
                f"Uang pembayaran ({format_rupiah(payment)}) kurang dari total belanja ({format_rupiah(total_harga)})."
            )

        kembalian = payment - total_harga
        now_dt = datetime.now()
        code = "TRX-" + now_dt.strftime("%Y%m%d%H%M%S%f")
        timestamp_str = now_dt.strftime("%Y-%m-%d %H:%M:%S")

        # 1) Simpan header transaksi
        cursor = db.execute(
            """INSERT INTO transaksi
            (kode_transaksi, tanggal_transaksi, subtotal_awal, diskon_tipe, diskon_nilai,
             diskon_nominal, total_harga, jumlah_bayar, kembalian, status)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'SELESAI')""",
            (
                code,
                timestamp_str,
                subtotal_awal,
                diskon_tipe,
                diskon_nilai,
                diskon_nominal,
                total_harga,
                payment,
                kembalian,
            ),
        )
        transaction_id = cursor.lastrowid

        # 2) Simpan detail snapshot produk, kurangi stok, dan catat mutasi stok KELUAR
        for product, qty in verified_items:
            old_stock = int(product["stok"])
            new_stock = old_stock - qty
            item_subtotal = int(product["harga"]) * qty

            # Snapshot nama_produk dan harga_satuan disimpan ulang agar riwayat tetap akurat
            db.execute(
                """INSERT INTO detail_transaksi
                (transaksi_id, produk_id, nama_produk, harga_satuan, jumlah, subtotal)
                VALUES (?, ?, ?, ?, ?, ?)""",
                (
                    transaction_id,
                    product["id"],
                    product["nama_produk"],
                    int(product["harga"]),
                    qty,
                    item_subtotal,
                ),
            )

            # Update stok dengan guard stok >= ? untuk mencegah stok minus
            updated = db.execute(
                "UPDATE produk SET stok = stok - ? WHERE id = ? AND stok >= ?",
                (qty, product["id"], qty),
            )
            if updated.rowcount != 1:
                raise ValueError(
                    f"Stok {product['nama_produk']} berubah dan tidak mencukupi."
                )

            db.execute(
                """INSERT INTO mutasi_stok
                (produk_id, tipe, jumlah, stok_sebelum, stok_sesudah, keterangan, referensi, created_at)
                VALUES (?, 'KELUAR', ?, ?, ?, ?, ?, ?)""",
                (
                    product["id"],
                    qty,
                    old_stock,
                    new_stock,
                    "Penjualan kasir",
                    code,
                    timestamp_str,
                ),
            )

        # MATERI 11: COMMIT menyimpan seluruh tahapan checkout secara atomik
        db.commit()
        flash(f"Transaksi {code} berhasil disimpan.", "success")
        return redirect(url_for("transaksi_detail", transaction_id=transaction_id))
    except Exception as error:
        # MATERI 11: ROLLBACK membatalkan seluruh perubahan jika terjadi kesalahan apa pun
        if db is not None:
            db.rollback()
        flash(f"Transaksi gagal: {error}", "danger")
        return redirect(url_for("kasir"))
    finally:
        if db is not None:
            db.close()


# ---------------------------------------------------------------------------
# Riwayat Transaksi, Detail Struk, Pembatalan Aman, Cetak Laporan, Export Excel
# ---------------------------------------------------------------------------

def build_transaction_filters():
    """Menyusun klausa WHERE dan parameter filter riwayat transaksi secara aman."""
    code = request.args.get("kode", "").strip()
    start = request.args.get("mulai", "").strip()
    end = request.args.get("sampai", "").strip()
    status = request.args.get("status", "").strip().upper()

    try:
        start = validate_date_str(start, "tanggal mulai")
        end = validate_date_str(end, "tanggal sampai")
        if start and end and start > end:
            raise ValueError("Tanggal mulai tidak boleh lebih besar dari tanggal sampai.")
    except ValueError as err:
        flash(str(err), "warning")
        start, end = "", ""

    clauses = []
    params = []

    if code:
        clauses.append("kode_transaksi LIKE ?")
        params.append(f"%{code}%")
    if start:
        clauses.append("date(tanggal_transaksi) >= ?")
        params.append(start)
    if end:
        clauses.append("date(tanggal_transaksi) <= ?")
        params.append(end)
    if status in ("SELESAI", "DIBATALKAN"):
        clauses.append("status = ?")
        params.append(status)
    else:
        status = ""

    return code, start, end, status, clauses, params


@app.route("/transaksi")
def transaksi():
    code, start, end, status, clauses, params = build_transaction_filters()
    where_sql = (" WHERE " + " AND ".join(clauses)) if clauses else ""

    db = get_db_connection()
    try:
        rows = db.execute(
            f"SELECT * FROM transaksi{where_sql} ORDER BY tanggal_transaksi DESC, id DESC",
            params,
        ).fetchall()

        summary = db.execute(
            f"""SELECT
                COUNT(*) AS total_baris,
                SUM(CASE WHEN status = 'SELESAI' THEN 1 ELSE 0 END) AS jumlah_selesai,
                SUM(CASE WHEN status = 'DIBATALKAN' THEN 1 ELSE 0 END) AS jumlah_batal,
                COALESCE(SUM(CASE WHEN status = 'SELESAI' THEN total_harga ELSE 0 END), 0) AS total_pendapatan,
                COALESCE(SUM(CASE WHEN status = 'SELESAI' THEN diskon_nominal ELSE 0 END), 0) AS total_diskon
            FROM transaksi{where_sql}""",
            params,
        ).fetchone()
    finally:
        db.close()

    return render_template(
        "transaksi.html",
        title="Riwayat Transaksi",
        transactions=rows,
        summary=summary,
        code=code,
        start=start,
        end=end,
        status=status,
    )


@app.route("/transaksi/<int:transaction_id>")
def transaksi_detail(transaction_id):
    db = get_db_connection()
    try:
        transaction = db.execute(
            "SELECT * FROM transaksi WHERE id = ?",
            (transaction_id,),
        ).fetchone()
        # MATERI 9: INNER JOIN detail_transaksi dengan produk untuk menampilkan kode produk
        details = db.execute(
            """SELECT d.*, p.kode_produk
            FROM detail_transaksi d
            INNER JOIN produk p ON p.id = d.produk_id
            WHERE d.transaksi_id = ?
            ORDER BY d.id ASC""",
            (transaction_id,),
        ).fetchall()
    finally:
        db.close()

    if not transaction:
        flash("Transaksi tidak ditemukan.", "danger")
        return redirect(url_for("transaksi"))

    return render_template(
        "transaksi_detail.html",
        title=f"Detail {transaction['kode_transaksi']}",
        transaction=transaction,
        details=details,
    )


@app.post("/transaksi/<int:transaction_id>/batal")
def transaksi_batal(transaction_id):
    """PENGEMBANGAN #7: Membatalkan transaksi secara aman dan mengembalikan stok atomik."""
    alasan = request.form.get("alasan_batal", "").strip()
    if len(alasan) < 3 or len(alasan) > 200:
        flash("Alasan pembatalan wajib diisi (minimal 3 karakter).", "danger")
        return redirect(url_for("transaksi_detail", transaction_id=transaction_id))

    db = None
    try:
        db = get_db_connection()
        db.execute("BEGIN IMMEDIATE")

        trx = db.execute(
            "SELECT * FROM transaksi WHERE id = ?",
            (transaction_id,),
        ).fetchone()
        if not trx:
            raise ValueError("Transaksi tidak ditemukan.")
        if trx["status"] != "SELESAI":
            raise ValueError("Transaksi ini sudah pernah dibatalkan sebelumnya.")

        now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        # 1) Ubah status transaksi menjadi DIBATALKAN (riwayat tidak dihapus permanen)
        db.execute(
            """UPDATE transaksi
            SET status = 'DIBATALKAN', alasan_batal = ?, dibatalkan_pada = ?
            WHERE id = ? AND status = 'SELESAI'""",
            (alasan, now_str, transaction_id),
        )

        # 2) Kembalikan stok semua item transaksi dan catat mutasi stok MASUK
        details = db.execute(
            "SELECT produk_id, jumlah FROM detail_transaksi WHERE transaksi_id = ?",
            (transaction_id,),
        ).fetchall()

        for item in details:
            product = db.execute(
                "SELECT id, stok FROM produk WHERE id = ?",
                (item["produk_id"],),
            ).fetchone()
            if not product:
                raise ValueError("Data produk terkait transaksi tidak ditemukan.")

            old_stock = int(product["stok"])
            qty = int(item["jumlah"])
            new_stock = old_stock + qty

            db.execute(
                "UPDATE produk SET stok = stok + ? WHERE id = ?",
                (qty, product["id"]),
            )
            db.execute(
                """INSERT INTO mutasi_stok
                (produk_id, tipe, jumlah, stok_sebelum, stok_sesudah, keterangan, referensi, created_at)
                VALUES (?, 'MASUK', ?, ?, ?, ?, ?, ?)""",
                (
                    product["id"],
                    qty,
                    old_stock,
                    new_stock,
                    f"Pengembalian stok batal transaksi: {alasan}",
                    trx["kode_transaksi"],
                    now_str,
                ),
            )

        db.commit()
        flash(
            f"Transaksi {trx['kode_transaksi']} berhasil dibatalkan dan stok produk telah dikembalikan.",
            "success",
        )
    except Exception as err:
        if db is not None:
            db.rollback()
        flash(f"Gagal membatalkan transaksi: {err}", "danger")
    finally:
        if db is not None:
            db.close()

    return redirect(url_for("transaksi_detail", transaction_id=transaction_id))


@app.route("/transaksi/cetak")
def transaksi_cetak():
    """PENGEMBANGAN #11: Halaman cetak laporan penjualan yang rapi."""
    code, start, end, status, clauses, params = build_transaction_filters()
    where_sql = (" WHERE " + " AND ".join(clauses)) if clauses else ""

    db = get_db_connection()
    try:
        rows = db.execute(
            f"SELECT * FROM transaksi{where_sql} ORDER BY tanggal_transaksi DESC, id DESC",
            params,
        ).fetchall()

        summary = db.execute(
            f"""SELECT
                COUNT(*) AS total_baris,
                SUM(CASE WHEN status = 'SELESAI' THEN 1 ELSE 0 END) AS jumlah_selesai,
                SUM(CASE WHEN status = 'DIBATALKAN' THEN 1 ELSE 0 END) AS jumlah_batal,
                COALESCE(SUM(CASE WHEN status = 'SELESAI' THEN subtotal_awal ELSE 0 END), 0) AS total_bruto,
                COALESCE(SUM(CASE WHEN status = 'SELESAI' THEN diskon_nominal ELSE 0 END), 0) AS total_diskon,
                COALESCE(SUM(CASE WHEN status = 'SELESAI' THEN total_harga ELSE 0 END), 0) AS total_pendapatan
            FROM transaksi{where_sql}""",
            params,
        ).fetchone()

        completed_ids = [r["id"] for r in rows if r["status"] == "SELESAI"]
        product_recap = []
        if completed_ids:
            placeholders = ",".join("?" * len(completed_ids))
            product_recap = db.execute(
                f"""SELECT
                    p.kode_produk,
                    d.nama_produk,
                    SUM(d.jumlah) AS total_qty,
                    COUNT(DISTINCT d.transaksi_id) AS jumlah_transaksi,
                    SUM(d.subtotal) AS total_omzet
                FROM detail_transaksi d
                INNER JOIN produk p ON p.id = d.produk_id
                WHERE d.transaksi_id IN ({placeholders})
                GROUP BY d.produk_id, p.kode_produk, d.nama_produk
                ORDER BY total_qty DESC, total_omzet DESC""",
                completed_ids,
            ).fetchall()
    finally:
        db.close()

    return render_template(
        "laporan_cetak.html",
        title="Cetak Laporan Penjualan",
        transactions=rows,
        summary=summary,
        product_recap=product_recap,
        code=code,
        start=start,
        end=end,
        status=status,
        printed_at=datetime.now().strftime("%d/%m/%Y %H:%M:%S"),
    )


def build_excel_report(rows, details, product_recap, store_name):
    """Membuat workbook Excel 3 worksheet: Ringkasan, Detail Penjualan, & Rekap Per Produk."""
    workbook = Workbook()

    # Worksheet 1: Ringkasan Transaksi
    summary_sheet = workbook.active
    summary_sheet.title = "Ringkasan Transaksi"
    summary_sheet.append([
        "Nomor",
        "Kode Transaksi",
        "Tanggal",
        "Status",
        "Subtotal Awal",
        "Diskon",
        "Total Harga",
        "Jumlah Bayar",
        "Kembalian",
    ])
    for idx, row in enumerate(rows, 1):
        summary_sheet.append([
            idx,
            row["kode_transaksi"],
            row["tanggal_transaksi"],
            row["status"],
            int(row["subtotal_awal"]),
            int(row["diskon_nominal"]),
            int(row["total_harga"]),
            int(row["jumlah_bayar"]),
            int(row["kembalian"]),
        ])

    # Worksheet 2: Detail Penjualan
    detail_sheet = workbook.create_sheet("Detail Penjualan")
    detail_sheet.append([
        "Kode Transaksi",
        "Tanggal",
        "Status",
        "Kode Produk",
        "Nama Produk",
        "Harga Satuan",
        "Jumlah",
        "Subtotal",
    ])
    for row in details:
        detail_sheet.append([
            row["kode_transaksi"],
            row["tanggal_transaksi"],
            row["status"],
            row["kode_produk"],
            row["nama_produk"],
            int(row["harga_satuan"]),
            int(row["jumlah"]),
            int(row["subtotal"]),
        ])

    # PENGEMBANGAN #5: Worksheet 3 — Rekap Penjualan per Produk (khusus transaksi SELESAI)
    recap_sheet = workbook.create_sheet("Rekap Per Produk")
    recap_sheet.append([
        "Peringkat",
        "Kode Produk",
        "Nama Produk",
        "Kategori",
        "Total Qty Terjual",
        "Jumlah Transaksi",
        "Total Pendapatan",
    ])
    for rank, row in enumerate(product_recap, 1):
        recap_sheet.append([
            rank,
            row["kode_produk"],
            row["nama_produk"],
            row["nama_kategori"],
            int(row["total_qty"]),
            int(row["jumlah_transaksi"]),
            int(row["total_omzet"]),
        ])

    # Styling profesional (warna hijau emerald konsisten dengan identitas visual aplikasi)
    header_fill = PatternFill("solid", fgColor="0F5132")
    total_fill = PatternFill("solid", fgColor="E9F7EF")
    thin_side = Side(style="thin", color="CBD5E1")
    row_border = Border(bottom=thin_side)

    for sheet in workbook.worksheets:
        sheet.freeze_panes = "A2"
        sheet.auto_filter.ref = sheet.dimensions
        for cell in sheet[1]:
            cell.font = Font(bold=True, color="FFFFFF")
            cell.fill = header_fill
            cell.alignment = Alignment(vertical="center")
            cell.border = row_border
        for row in sheet.iter_rows(min_row=2):
            for cell in row:
                cell.border = row_border

    # Format angka Rupiah
    last_summary_data_row = max(summary_sheet.max_row, 2)
    for row in summary_sheet.iter_rows(min_row=2, min_col=5, max_col=9):
        for cell in row:
            cell.number_format = '"Rp"#,##0'

    for row in detail_sheet.iter_rows(min_row=2, min_col=6, max_col=6):
        row[0].number_format = '"Rp"#,##0'
    for row in detail_sheet.iter_rows(min_row=2, min_col=8, max_col=8):
        row[0].number_format = '"Rp"#,##0'

    last_recap_data_row = max(recap_sheet.max_row, 2)
    for row in recap_sheet.iter_rows(min_row=2, min_col=7, max_col=7):
        row[0].number_format = '"Rp"#,##0'

    # Baris total dengan formula SUMIF (hanya transaksi SELESAI) pada Ringkasan Transaksi
    if rows:
        total_row = summary_sheet.max_row + 2
        summary_sheet.cell(total_row, 3, f"Total Pendapatan Sah ({store_name})").font = Font(bold=True)
        summary_sheet.cell(total_row, 6, f'=SUMIF(D2:D{last_summary_data_row},"SELESAI",F2:F{last_summary_data_row})')
        summary_sheet.cell(total_row, 7, f'=SUMIF(D2:D{last_summary_data_row},"SELESAI",G2:G{last_summary_data_row})')
        for col_idx in (6, 7):
            c = summary_sheet.cell(total_row, col_idx)
            c.font = Font(bold=True)
            c.fill = total_fill
            c.number_format = '"Rp"#,##0'

    # Baris total pada Rekap Per Produk
    if product_recap:
        recap_total_row = recap_sheet.max_row + 2
        recap_sheet.cell(recap_total_row, 4, "Total Rekap Penjualan").font = Font(bold=True)
        qty_cell = recap_sheet.cell(recap_total_row, 5, f"=SUM(E2:E{last_recap_data_row})")
        qty_cell.font = Font(bold=True)
        qty_cell.fill = total_fill
        omzet_cell = recap_sheet.cell(recap_total_row, 7, f"=SUM(G2:G{last_recap_data_row})")
        omzet_cell.font = Font(bold=True)
        omzet_cell.fill = total_fill
        omzet_cell.number_format = '"Rp"#,##0'

    # Auto-width kolom rapi
    for sheet in workbook.worksheets:
        for column in sheet.columns:
            max_len = max(len(str(cell.value or "")) for cell in column)
            sheet.column_dimensions[get_column_letter(column[0].column)].width = min(
                max(max_len + 3, 13), 34
            )

    filename = "laporan_penjualan_" + datetime.now().strftime("%Y%m%d_%H%M%S") + ".xlsx"
    workbook.save(EXPORT_DIR / filename)
    return filename


@app.route("/transaksi/export")
def export_excel():
    code, start, end, status, clauses, params = build_transaction_filters()
    where_sql = (" WHERE " + " AND ".join(clauses)) if clauses else ""

    db = get_db_connection()
    try:
        store = get_store_settings(db)
        rows = db.execute(
            f"SELECT * FROM transaksi{where_sql} ORDER BY tanggal_transaksi DESC, id DESC",
            params,
        ).fetchall()

        all_ids = [row["id"] for row in rows]
        completed_ids = [row["id"] for row in rows if row["status"] == "SELESAI"]

        details = []
        if all_ids:
            placeholders = ",".join("?" * len(all_ids))
            details = db.execute(
                f"""SELECT
                    t.kode_transaksi,
                    t.tanggal_transaksi,
                    t.status,
                    p.kode_produk,
                    d.nama_produk,
                    d.harga_satuan,
                    d.jumlah,
                    d.subtotal
                FROM detail_transaksi d
                INNER JOIN transaksi t ON t.id = d.transaksi_id
                INNER JOIN produk p ON p.id = d.produk_id
                WHERE t.id IN ({placeholders})
                ORDER BY t.tanggal_transaksi DESC, d.id ASC""",
                all_ids,
            ).fetchall()

        # Query agregasi untuk worksheet Rekap Per Produk (khusus transaksi SELESAI)
        product_recap = []
        if completed_ids:
            placeholders = ",".join("?" * len(completed_ids))
            product_recap = db.execute(
                f"""SELECT
                    p.kode_produk,
                    d.nama_produk,
                    k.nama_kategori,
                    SUM(d.jumlah) AS total_qty,
                    COUNT(DISTINCT d.transaksi_id) AS jumlah_transaksi,
                    SUM(d.subtotal) AS total_omzet
                FROM detail_transaksi d
                INNER JOIN produk p ON p.id = d.produk_id
                INNER JOIN kategori k ON k.id = p.kategori_id
                WHERE d.transaksi_id IN ({placeholders})
                GROUP BY d.produk_id, p.kode_produk, d.nama_produk, k.nama_kategori
                ORDER BY total_qty DESC, total_omzet DESC""",
                completed_ids,
            ).fetchall()
    finally:
        db.close()

    filename = build_excel_report(rows, details, product_recap, store["nama_toko"])
    return send_from_directory(EXPORT_DIR, filename, as_attachment=True)


# ---------------------------------------------------------------------------
# Pengaturan Profil Toko (Pengembangan #9)
# ---------------------------------------------------------------------------

@app.route("/pengaturan", methods=["GET", "POST"])
def pengaturan():
    if request.method == "POST":
        db = None
        try:
            nama_toko = request.form.get("nama_toko", "").strip()
            tagline = request.form.get("tagline", "").strip()
            alamat = request.form.get("alamat", "").strip()
            telepon = request.form.get("telepon", "").strip()
            pesan_struk = request.form.get("pesan_struk", "").strip()
            batas_stok = parse_required_int(
                request.form, "batas_stok_rendah", "Batas stok rendah", 0, 1000
            )

            if len(nama_toko) < 2 or len(nama_toko) > 80:
                raise ValueError("Nama toko wajib diisi (2 hingga 80 karakter).")
            if len(tagline) > 120:
                raise ValueError("Tagline maksimal 120 karakter.")
            if len(alamat) < 3 or len(alamat) > 200:
                raise ValueError("Alamat toko wajib diisi (3 hingga 200 karakter).")
            if len(telepon) < 5 or len(telepon) > 30:
                raise ValueError("Nomor telepon wajib diisi (5 hingga 30 karakter).")
            if len(pesan_struk) > 200:
                raise ValueError("Pesan struk maksimal 200 karakter.")

            now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            db = get_db_connection()
            db.execute(
                """UPDATE pengaturan_toko
                SET nama_toko = ?, tagline = ?, alamat = ?, telepon = ?,
                    pesan_struk = ?, batas_stok_rendah = ?, updated_at = ?
                WHERE id = 1""",
                (
                    nama_toko,
                    tagline or "Sistem Kasir & Inventori Pintar",
                    alamat,
                    telepon,
                    pesan_struk or "Terima kasih telah berbelanja!",
                    batas_stok,
                    now_str,
                ),
            )
            db.commit()
            flash("Profil toko dan pengaturan aplikasi berhasil disimpan.", "success")
            return redirect(url_for("pengaturan"))
        except ValueError as err:
            flash(f"Gagal menyimpan pengaturan: {err}", "danger")
        finally:
            if db is not None:
                db.close()

    return render_template("pengaturan.html", title="Pengaturan Toko")


# ---------------------------------------------------------------------------
# Backup Database Menggunakan sqlite3.Connection.backup()
# ---------------------------------------------------------------------------

@app.route("/backup")
def backup():
    files = sorted(
        [p for p in BACKUP_DIR.iterdir() if p.is_file() and p.suffix == ".db"],
        key=lambda p: p.stat().st_mtime,
        reverse=True,
    )
    return render_template("backup.html", title="Backup Database", files=files)


@app.post("/backup/create")
def backup_create():
    filename = (
        "smartpos_backup_" + datetime.now().strftime("%Y%m%d_%H%M%S_%f") + ".db"
    )
    target = BACKUP_DIR / filename
    source = get_db_connection()
    destination = sqlite3.connect(target)
    try:
        # Menggunakan SQLite online backup API agar salinan konsisten meski DB aktif
        source.backup(destination)
        flash(f"Backup database '{filename}' berhasil dibuat.", "success")
    finally:
        destination.close()
        source.close()
    return redirect(url_for("backup"))


@app.get("/backup/download/<path:filename>")
def backup_download(filename):
    # Mencegah path traversal dengan memastikan hanya nama file .db yang diterima
    if Path(filename).name != filename or not filename.endswith(".db"):
        return "Nama file tidak valid", 400
    target = BACKUP_DIR / filename
    if not target.exists():
        return "File backup tidak ditemukan", 404
    return send_from_directory(BACKUP_DIR, filename, as_attachment=True)


if __name__ == "__main__":
    if not DATABASE_PATH.exists():
        initialize_database()
    app.run(debug=True, host="127.0.0.1", port=5000)
