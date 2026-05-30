from __future__ import annotations

import csv
import io
import os
import secrets
import shutil
import sqlite3
from datetime import datetime, date, timedelta
from functools import wraps
from pathlib import Path

from flask import (
    Flask,
    Response,
    flash,
    g,
    jsonify,
    redirect,
    render_template,
    request,
    send_file,
    session,
    url_for,
)
from werkzeug.security import check_password_hash, generate_password_hash
from werkzeug.utils import secure_filename

from config import Config

try:
    import qrcode
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
except ImportError:  # Optional until the matching feature is used.
    qrcode = None
    SimpleDocTemplate = None

try:
    from openpyxl import Workbook
except ImportError:
    Workbook = None


app = Flask(__name__)
app.config.from_object(Config)

BASE_DIR = Path(__file__).resolve().parent
DB_PATH = BASE_DIR / "database" / "billing.db"
BACKUP_DIR = BASE_DIR / "database" / "backups"
UPLOAD_DIR = BASE_DIR / "static" / "images"


def get_db() -> sqlite3.Connection:
    if "db" not in g:
        g.db = sqlite3.connect(DB_PATH)
        g.db.row_factory = sqlite3.Row
        g.db.execute("PRAGMA foreign_keys = ON")
    return g.db


@app.teardown_appcontext
def close_db(_error=None):
    db = g.pop("db", None)
    if db is not None:
        db.close()


def query_one(sql: str, params: tuple = ()):
    return get_db().execute(sql, params).fetchone()


def query_all(sql: str, params: tuple = ()):
    return get_db().execute(sql, params).fetchall()


def execute(sql: str, params: tuple = ()):
    db = get_db()
    cur = db.execute(sql, params)
    db.commit()
    return cur


def init_db():
    DB_PATH.parent.mkdir(exist_ok=True)
    BACKUP_DIR.mkdir(parents=True, exist_ok=True)
    UPLOAD_DIR.mkdir(parents=True, exist_ok=True)

    schema = """
    CREATE TABLE IF NOT EXISTS users (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        name TEXT NOT NULL,
        email TEXT UNIQUE NOT NULL,
        password_hash TEXT NOT NULL,
        role TEXT NOT NULL CHECK(role IN ('Admin', 'Employee')),
        reset_token TEXT,
        reset_expires TEXT,
        created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
    );
    CREATE TABLE IF NOT EXISTS customers (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        name TEXT NOT NULL,
        email TEXT,
        phone TEXT,
        address TEXT,
        gstin TEXT,
        created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
    );
    CREATE TABLE IF NOT EXISTS products (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        name TEXT NOT NULL,
        category TEXT NOT NULL,
        barcode TEXT,
        price REAL NOT NULL,
        tax_rate REAL NOT NULL DEFAULT 18,
        stock INTEGER NOT NULL DEFAULT 0,
        low_stock_threshold INTEGER NOT NULL DEFAULT 5,
        created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
    );
    CREATE TABLE IF NOT EXISTS bills (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        bill_number TEXT UNIQUE NOT NULL,
        customer_id INTEGER,
        user_id INTEGER,
        subtotal REAL NOT NULL,
        tax_total REAL NOT NULL,
        discount REAL NOT NULL,
        grand_total REAL NOT NULL,
        payment_method TEXT NOT NULL,
        payment_status TEXT NOT NULL DEFAULT 'Paid',
        payment_reference TEXT,
        paid_at TEXT,
        created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
        FOREIGN KEY(customer_id) REFERENCES customers(id) ON DELETE SET NULL,
        FOREIGN KEY(user_id) REFERENCES users(id) ON DELETE SET NULL
    );
    CREATE TABLE IF NOT EXISTS bill_items (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        bill_id INTEGER NOT NULL,
        product_id INTEGER,
        product_name TEXT NOT NULL,
        quantity INTEGER NOT NULL,
        unit_price REAL NOT NULL,
        tax_rate REAL NOT NULL,
        line_total REAL NOT NULL,
        FOREIGN KEY(bill_id) REFERENCES bills(id) ON DELETE CASCADE,
        FOREIGN KEY(product_id) REFERENCES products(id) ON DELETE SET NULL
    );
    CREATE TABLE IF NOT EXISTS payments (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        bill_id INTEGER NOT NULL,
        method TEXT NOT NULL,
        amount REAL NOT NULL,
        reference TEXT,
        paid_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
        FOREIGN KEY(bill_id) REFERENCES bills(id) ON DELETE CASCADE
    );
    CREATE TABLE IF NOT EXISTS inventory (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        product_id INTEGER NOT NULL,
        change_qty INTEGER NOT NULL,
        reason TEXT NOT NULL,
        reference TEXT,
        created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
        FOREIGN KEY(product_id) REFERENCES products(id) ON DELETE CASCADE
    );
    CREATE TABLE IF NOT EXISTS audit_logs (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER,
        action TEXT NOT NULL,
        entity TEXT NOT NULL,
        entity_id INTEGER,
        details TEXT,
        created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
        FOREIGN KEY(user_id) REFERENCES users(id) ON DELETE SET NULL
    );
    """
    db = get_db()
    db.executescript(schema)
    ensure_column("bills", "payment_status", "TEXT NOT NULL DEFAULT 'Paid'")
    ensure_column("bills", "payment_reference", "TEXT")
    ensure_column("bills", "paid_at", "TEXT")
    ensure_column("payments", "reference", "TEXT")
    if not query_one("SELECT id FROM users WHERE email = ?", ("admin@example.com",)):
        db.execute(
            "INSERT INTO users (name, email, password_hash, role) VALUES (?, ?, ?, ?)",
            ("System Admin", "admin@example.com", generate_password_hash("admin123"), "Admin"),
        )
    db.commit()


def ensure_column(table: str, column: str, definition: str):
    columns = [row["name"] for row in get_db().execute(f"PRAGMA table_info({table})").fetchall()]
    if column not in columns:
        get_db().execute(f"ALTER TABLE {table} ADD COLUMN {column} {definition}")


@app.before_request
def before_request():
    init_db()
    if "csrf_token" not in session:
        session["csrf_token"] = secrets.token_urlsafe(32)


@app.context_processor
def inject_globals():
    return {
        "csrf_token": session.get("csrf_token", ""),
        "current_user": get_current_user(),
        "company": app.config["COMPANY"],
    }


def get_current_user():
    user_id = session.get("user_id")
    if not user_id:
        return None
    return query_one("SELECT id, name, email, role FROM users WHERE id = ?", (user_id,))


def validate_csrf():
    token = request.form.get("csrf_token") or request.headers.get("X-CSRF-Token")
    if request.method in {"POST", "PUT", "PATCH", "DELETE"} and token != session.get("csrf_token"):
        flash("Security token expired. Please try again.", "danger")
        return False
    return True


def login_required(view):
    @wraps(view)
    def wrapper(*args, **kwargs):
        if not session.get("user_id"):
            return redirect(url_for("login"))
        return view(*args, **kwargs)

    return wrapper


def role_required(*roles):
    def decorator(view):
        @wraps(view)
        def wrapper(*args, **kwargs):
            user = get_current_user()
            if not user or user["role"] not in roles:
                flash("You do not have permission to perform that action.", "warning")
                return redirect(url_for("dashboard"))
            return view(*args, **kwargs)

        return wrapper

    return decorator


def audit(action: str, entity: str, entity_id: int | None = None, details: str = ""):
    execute(
        "INSERT INTO audit_logs (user_id, action, entity, entity_id, details) VALUES (?, ?, ?, ?, ?)",
        (session.get("user_id"), action, entity, entity_id, details),
    )


@app.before_request
def csrf_guard():
    if request.endpoint == "static":
        return None
    if not validate_csrf():
        return redirect(request.referrer or url_for("dashboard"))
    return None


@app.route("/")
def index():
    return redirect(url_for("dashboard" if session.get("user_id") else "login"))


@app.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "POST":
        name = request.form.get("name", "").strip()
        email = request.form.get("email", "").lower().strip()
        password = request.form.get("password", "")
        role = request.form.get("role", "Employee")
        if not name or not email or len(password) < 6 or role not in {"Admin", "Employee"}:
            flash("Please enter valid registration details. Password must be at least 6 characters.", "danger")
        else:
            try:
                execute(
                    "INSERT INTO users (name, email, password_hash, role) VALUES (?, ?, ?, ?)",
                    (name, email, generate_password_hash(password), role),
                )
                flash("Account created. Please sign in.", "success")
                return redirect(url_for("login"))
            except sqlite3.IntegrityError:
                flash("An account already exists for that email.", "danger")
    return render_template("register.html")


@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        email = request.form.get("email", "").lower().strip()
        password = request.form.get("password", "")
        user = query_one("SELECT * FROM users WHERE email = ?", (email,))
        if user and check_password_hash(user["password_hash"], password):
            session.clear()
            session["user_id"] = user["id"]
            session["csrf_token"] = secrets.token_urlsafe(32)
            audit("login", "users", user["id"], "User logged in")
            return redirect(url_for("dashboard"))
        flash("Invalid email or password.", "danger")
    return render_template("login.html")


@app.route("/logout")
def logout():
    audit("logout", "users", session.get("user_id"), "User logged out")
    session.clear()
    flash("Logged out successfully.", "info")
    return redirect(url_for("login"))


@app.route("/forgot-password", methods=["GET", "POST"])
def forgot_password():
    token = None
    if request.method == "POST":
        email = request.form.get("email", "").lower().strip()
        user = query_one("SELECT id FROM users WHERE email = ?", (email,))
        if user:
            token = secrets.token_urlsafe(24)
            expires = (datetime.now() + timedelta(hours=1)).isoformat()
            execute("UPDATE users SET reset_token = ?, reset_expires = ? WHERE id = ?", (token, expires, user["id"]))
        flash("If the email exists, a reset link has been prepared.", "info")
    return render_template("login.html", forgot=True, reset_token=token)


@app.route("/reset-password/<token>", methods=["GET", "POST"])
def reset_password(token):
    user = query_one("SELECT * FROM users WHERE reset_token = ?", (token,))
    if not user or datetime.fromisoformat(user["reset_expires"]) < datetime.now():
        flash("Reset link is invalid or expired.", "danger")
        return redirect(url_for("login"))
    if request.method == "POST":
        password = request.form.get("password", "")
        if len(password) < 6:
            flash("Password must be at least 6 characters.", "danger")
        else:
            execute(
                "UPDATE users SET password_hash = ?, reset_token = NULL, reset_expires = NULL WHERE id = ?",
                (generate_password_hash(password), user["id"]),
            )
            flash("Password updated. Please sign in.", "success")
            return redirect(url_for("login"))
    return render_template("login.html", reset=True, token=token)


@app.route("/dashboard")
@login_required
def dashboard():
    today = date.today().isoformat()
    month_start = date.today().replace(day=1).isoformat()
    stats = {
        "bill_count": query_one("SELECT COUNT(*) c FROM bills")["c"],
        "today_sales": query_one("SELECT COALESCE(SUM(grand_total),0) s FROM bills WHERE date(created_at)=?", (today,))["s"],
        "monthly_revenue": query_one("SELECT COALESCE(SUM(grand_total),0) s FROM bills WHERE date(created_at)>=?", (month_start,))["s"],
        "low_stock": query_one("SELECT COUNT(*) c FROM products WHERE stock <= low_stock_threshold")["c"],
    }
    recent = query_all("SELECT b.* FROM bills b ORDER BY b.created_at DESC LIMIT 8")
    chart_rows = query_all(
        """SELECT date(created_at) d, SUM(grand_total) total FROM bills
           WHERE date(created_at) >= date('now','-6 day')
           GROUP BY date(created_at) ORDER BY d"""
    )
    return render_template("dashboard.html", stats=stats, recent=recent, chart_rows=chart_rows)


@app.route("/products", methods=["GET", "POST"])
@login_required
def products():
    if request.method == "POST":
        pid = request.form.get("id")
        stock = int(request.form.get("stock") or 0)
        data = (
            request.form.get("name", "").strip(),
            request.form.get("category", "").strip() or "General",
            request.form.get("barcode", "").strip(),
            float(request.form.get("price") or 0),
            float(request.form.get("tax_rate") or 0),
            stock,
            int(request.form.get("low_stock_threshold") or 5),
        )
        if not data[0] or data[3] < 0:
            flash("Product name and valid price are required.", "danger")
        elif pid:
            old = query_one("SELECT stock FROM products WHERE id=?", (pid,))
            execute(
                "UPDATE products SET name=?, category=?, barcode=?, price=?, tax_rate=?, stock=?, low_stock_threshold=? WHERE id=?",
                (*data, pid),
            )
            if old and old["stock"] != stock:
                execute(
                    "INSERT INTO inventory (product_id, change_qty, reason, reference) VALUES (?, ?, ?, ?)",
                    (pid, stock - old["stock"], "Stock update", "Manual adjustment"),
                )
            audit("update", "products", int(pid), data[0])
            flash("Product updated.", "success")
        else:
            cur = execute(
                "INSERT INTO products (name, category, barcode, price, tax_rate, stock, low_stock_threshold) VALUES (?, ?, ?, ?, ?, ?, ?)",
                data,
            )
            execute(
                "INSERT INTO inventory (product_id, change_qty, reason, reference) VALUES (?, ?, ?, ?)",
                (cur.lastrowid, stock, "Opening stock", "Product creation"),
            )
            audit("create", "products", cur.lastrowid, data[0])
            flash("Product added.", "success")
        return redirect(url_for("products"))
    search = request.args.get("q", "").strip()
    if search:
        rows = query_all(
            "SELECT * FROM products WHERE name LIKE ? OR category LIKE ? OR barcode LIKE ? ORDER BY name",
            tuple([f"%{search}%"] * 3),
        )
    else:
        rows = query_all("SELECT * FROM products ORDER BY created_at DESC")
    inventory = query_all(
        """SELECT i.*, p.name product_name FROM inventory i
           JOIN products p ON p.id=i.product_id ORDER BY i.created_at DESC LIMIT 20"""
    )
    return render_template("products.html", products=rows, inventory=inventory, search=search)


@app.route("/products/<int:product_id>/delete", methods=["POST"])
@login_required
@role_required("Admin")
def delete_product(product_id):
    execute("DELETE FROM products WHERE id = ?", (product_id,))
    audit("delete", "products", product_id)
    flash("Product deleted.", "info")
    return redirect(url_for("products"))


def next_bill_number() -> str:
    prefix = datetime.now().strftime("BILL%Y%m")
    row = query_one("SELECT COUNT(*) c FROM bills WHERE bill_number LIKE ?", (f"{prefix}%",))
    return f"{prefix}{row['c'] + 1:04d}"


@app.route("/billing", methods=["GET", "POST"])
@login_required
def billing():
    if request.method == "POST":
        product_ids = request.form.getlist("product_id[]")
        quantities = request.form.getlist("quantity[]")
        discount_percent = min(max(float(request.form.get("discount") or 0), 0), 100)
        payment_method = "Pending"
        subtotal = tax_total = grand_total = 0.0
        items = []
        for product_id, qty_raw in zip(product_ids, quantities):
            if not product_id or not qty_raw:
                continue
            qty = int(qty_raw)
            product = query_one("SELECT * FROM products WHERE id = ?", (product_id,))
            if not product or qty <= 0:
                continue
            if product["stock"] < qty:
                flash(f"Insufficient stock for {product['name']}.", "danger")
                return redirect(url_for("billing"))
            line_subtotal = product["price"] * qty
            line_tax = line_subtotal * product["tax_rate"] / 100
            line_total = line_subtotal + line_tax
            subtotal += line_subtotal
            tax_total += line_tax
            grand_total += line_total
            items.append((product, qty, line_total))
        if not items:
            flash("Add at least one product to create a bill.", "danger")
            return redirect(url_for("billing"))
        discount = grand_total * discount_percent / 100
        grand_total = max(grand_total - discount, 0)
        bill_number = next_bill_number()
        db = get_db()
        cur = db.execute(
            """INSERT INTO bills
               (bill_number, customer_id, user_id, subtotal, tax_total, discount, grand_total, payment_method)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
            (bill_number, None, session["user_id"], subtotal, tax_total, discount, grand_total, payment_method),
        )
        bill_id = cur.lastrowid
        for product, qty, line_total in items:
            db.execute(
                """INSERT INTO bill_items
                   (bill_id, product_id, product_name, quantity, unit_price, tax_rate, line_total)
                   VALUES (?, ?, ?, ?, ?, ?, ?)""",
                (bill_id, product["id"], product["name"], qty, product["price"], product["tax_rate"], line_total),
            )
            db.execute("UPDATE products SET stock = stock - ? WHERE id = ?", (qty, product["id"]))
            db.execute(
                "INSERT INTO inventory (product_id, change_qty, reason, reference) VALUES (?, ?, ?, ?)",
                (product["id"], -qty, "Sale", bill_number),
            )
        db.commit()
        audit("create", "bills", bill_id, bill_number)
        flash("Bill prepared. Confirm payment to generate the final invoice.", "success")
        return redirect(url_for("payment", bill_id=bill_id))
    return render_template(
        "billing.html",
        bill_number=next_bill_number(),
        products=query_all("SELECT * FROM products WHERE stock > 0 ORDER BY name"),
    )


def invoice_context(bill_id: int):
    bill = query_one(
        """SELECT b.*, u.name cashier
           FROM bills b
           LEFT JOIN users u ON u.id=b.user_id WHERE b.id=?""",
        (bill_id,),
    )
    items = query_all("SELECT * FROM bill_items WHERE bill_id = ?", (bill_id,))
    return bill, items


@app.route("/payment/<int:bill_id>", methods=["GET", "POST"])
@login_required
def payment(bill_id):
    bill, items = invoice_context(bill_id)
    if not bill:
        flash("Bill not found.", "danger")
        return redirect(url_for("billing"))
    if request.method == "POST":
        method = request.form.get("payment_method", "Cash")
        reference = request.form.get("payment_reference", "").strip()
        if method not in {"Cash", "UPI", "Card"}:
            flash("Choose a valid payment method.", "danger")
            return redirect(url_for("payment", bill_id=bill_id))
        if method in {"UPI", "Card"} and not reference:
            flash("Transaction reference is required for UPI and card payments.", "danger")
            return redirect(url_for("payment", bill_id=bill_id))
        paid_at = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        db = get_db()
        db.execute(
            """UPDATE bills
               SET payment_method=?, payment_status='Paid', payment_reference=?, paid_at=?
               WHERE id=?""",
            (method, reference, paid_at, bill_id),
        )
        db.execute(
            "INSERT INTO payments (bill_id, method, amount, reference, paid_at) VALUES (?, ?, ?, ?, ?)",
            (bill_id, method, bill["grand_total"], reference, paid_at),
        )
        db.commit()
        audit("payment", "bills", bill_id, f"{method} payment confirmed")
        flash("Payment confirmed. Invoice is ready.", "success")
        return redirect(url_for("invoice", bill_id=bill_id))
    return render_template("payment.html", bill=bill, items=items)


@app.route("/invoice/<int:bill_id>")
@login_required
def invoice(bill_id):
    bill, items = invoice_context(bill_id)
    if not bill:
        flash("Invoice not found.", "danger")
        return redirect(url_for("billing"))
    return render_template("invoice.html", bill=bill, items=items)


@app.route("/invoice/<int:bill_id>/pdf")
@login_required
def invoice_pdf(bill_id):
    if SimpleDocTemplate is None:
        flash("Install reportlab to export PDFs.", "warning")
        return redirect(url_for("invoice", bill_id=bill_id))
    bill, items = invoice_context(bill_id)
    buffer = io.BytesIO()
    doc = SimpleDocTemplate(buffer, pagesize=A4)
    styles = getSampleStyleSheet()
    data = [["Product", "Qty", "Unit", "GST %", "Total"]]
    data += [[i["product_name"], i["quantity"], f"{i['unit_price']:.2f}", f"{i['tax_rate']:.1f}", f"{i['line_total']:.2f}"] for i in items]
    story = [
        Paragraph(app.config["COMPANY"]["name"], styles["Title"]),
        Paragraph(f"Invoice {bill['bill_number']} | {bill['created_at']}", styles["Normal"]),
        Spacer(1, 12),
        Table(data, repeatRows=1, style=TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#203864")),
            ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
            ("GRID", (0, 0), (-1, -1), 0.4, colors.grey),
            ("PADDING", (0, 0), (-1, -1), 8),
        ])),
        Spacer(1, 12),
        Paragraph(f"Grand Total: {bill['grand_total']:.2f}", styles["Heading2"]),
    ]
    doc.build(story)
    buffer.seek(0)
    return send_file(buffer, as_attachment=True, download_name=f"{bill['bill_number']}.pdf", mimetype="application/pdf")


@app.route("/invoice/<int:bill_id>/email", methods=["POST"])
@login_required
def email_invoice(bill_id):
    bill, _items = invoice_context(bill_id)
    audit("email", "bills", bill_id, f"Invoice queued for {bill['email'] if bill else 'customer'}")
    flash("Email invoice feature is ready for SMTP configuration; invoice was logged for sending.", "info")
    return redirect(url_for("invoice", bill_id=bill_id))


@app.route("/reports")
@login_required
def reports():
    start = request.args.get("start", date.today().replace(day=1).isoformat())
    end = request.args.get("end", date.today().isoformat())
    method = request.args.get("method", "")
    params = [start, end]
    method_sql = ""
    if method:
        method_sql = " AND payment_method = ?"
        params.append(method)
    sales = query_all(
        f"""SELECT b.* FROM bills b
            WHERE date(b.created_at) BETWEEN ? AND ? {method_sql}
            ORDER BY b.created_at DESC""",
        tuple(params),
    )
    by_product = query_all(
        """SELECT product_name, SUM(quantity) qty, SUM(line_total) revenue
           FROM bill_items GROUP BY product_name ORDER BY revenue DESC LIMIT 10"""
    )
    return render_template("reports.html", sales=sales, by_product=by_product, start=start, end=end, method=method)


@app.route("/reports/export/<fmt>")
@login_required
def export_reports(fmt):
    rows = query_all("SELECT bill_number, created_at, payment_method, grand_total FROM bills ORDER BY created_at DESC")
    if fmt == "excel":
        if Workbook is None:
            flash("Install openpyxl to export Excel files.", "warning")
            return redirect(url_for("reports"))
        wb = Workbook()
        ws = wb.active
        ws.title = "Sales"
        ws.append(["Bill Number", "Date", "Payment", "Grand Total"])
        for row in rows:
            ws.append([row["bill_number"], row["created_at"], row["payment_method"], row["grand_total"]])
        buffer = io.BytesIO()
        wb.save(buffer)
        buffer.seek(0)
        return send_file(buffer, as_attachment=True, download_name="sales-report.xlsx")
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(["Bill Number", "Date", "Payment", "Grand Total"])
    writer.writerows([[r["bill_number"], r["created_at"], r["payment_method"], r["grand_total"]] for r in rows])
    return Response(output.getvalue(), mimetype="text/csv", headers={"Content-Disposition": "attachment; filename=sales-report.csv"})


@app.route("/backup", methods=["POST"])
@login_required
@role_required("Admin")
def backup_database():
    backup_name = f"billing-backup-{datetime.now().strftime('%Y%m%d-%H%M%S')}.db"
    destination = BACKUP_DIR / backup_name
    shutil.copy2(DB_PATH, destination)
    audit("backup", "database", None, backup_name)
    return send_file(destination, as_attachment=True)


@app.route("/restore", methods=["POST"])
@login_required
@role_required("Admin")
def restore_database():
    file = request.files.get("database")
    if not file or not file.filename.endswith(".db"):
        flash("Upload a valid .db backup.", "danger")
        return redirect(url_for("reports"))
    filename = secure_filename(file.filename)
    temp_path = BACKUP_DIR / f"restore-{filename}"
    file.save(temp_path)
    shutil.copy2(temp_path, DB_PATH)
    audit("restore", "database", None, filename)
    flash("Database restored. Please restart the app if data looks stale.", "success")
    return redirect(url_for("dashboard"))


@app.route("/api/products/<int:product_id>")
@login_required
def product_api(product_id):
    product = query_one("SELECT * FROM products WHERE id = ?", (product_id,))
    return jsonify(dict(product) if product else {})


@app.route("/api/qr/<int:bill_id>")
@login_required
def qr_api(bill_id):
    bill = query_one("SELECT bill_number, grand_total FROM bills WHERE id=?", (bill_id,))
    if not bill or qrcode is None:
        return Response(status=404)
    img = qrcode.make(f"upi://pay?pa={app.config['UPI_ID']}&pn={app.config['COMPANY']['name']}&am={bill['grand_total']:.2f}&tn={bill['bill_number']}")
    buffer = io.BytesIO()
    img.save(buffer, format="PNG")
    buffer.seek(0)
    return send_file(buffer, mimetype="image/png")


if __name__ == "__main__":
    app.run(debug=True)
