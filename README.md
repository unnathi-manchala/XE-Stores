# XE Stores Bill Management System

Professional billing and inventory management system for small businesses, built with Flask, SQLite, Bootstrap 5, Jinja2, HTML, CSS, and JavaScript.

## Features

- Secure user registration, login, logout, password hashing, sessions, and role-based access.
- Dashboard with total bills, today's sales, monthly revenue, low-stock count, recent transactions, and sales charts.
- Product management with categories, barcode support, stock quantity, pricing, GST rate, and low-stock alerts.
- Billing flow with searchable product catalog, multiple product line items, GST calculation, discount percentage, discount amount, and grand total.
- Separate payment confirmation step before invoice generation.
- Payment methods: Cash, UPI QR, and Card.
- Professional invoice with XE branding, itemized products, tax summary, payment status, transaction reference, print support, PDF export, and QR payment code.
- Reports for sales, revenue, product-wise performance, date filters, payment filters, CSV export, and Excel export.
- Inventory history with stock changes, purchase/opening stock, and sale deductions.
- Dark mode, responsive layout, toast alerts, form validation, and mobile-friendly Bootstrap 5 UI.
- Backup and restore support for the SQLite database.
- Audit logging for important actions.

## Tech Stack

- Backend: Python, Flask
- Database: SQLite
- Frontend: HTML5, CSS3, JavaScript, Bootstrap 5
- Templates: Jinja2
- PDF Export: ReportLab
- Excel Export: OpenPyXL
- QR Code: qrcode

## Project Structure

```text
bill_management/
├── app.py
├── config.py
├── requirements.txt
├── README.md
├── database/
│   └── billing.db
├── models/
│   └── __init__.py
├── static/
│   ├── css/
│   │   └── style.css
│   ├── images/
│   └── js/
│       └── script.js
└── templates/
    ├── base.html
    ├── billing.html
    ├── dashboard.html
    ├── invoice.html
    ├── login.html
    ├── payment.html
    ├── products.html
    ├── register.html
    └── reports.html
```

## Installation

1. Open a terminal in the project folder.

```powershell
cd c:\Users\jana1\OneDrive\Documents\bill_management
```

2. Install dependencies.

```powershell
python -m pip install -r requirements.txt
```

3. Run the application.

```powershell
python app.py
```

4. Open the app in your browser.

```text
http://127.0.0.1:5000/login
```

## Default Login

```text
Email: admin@example.com
Password: admin123
Role: Admin
```

Change the default password before using the system for real business data.

## Main Workflow

1. Log in as admin.
2. Add products from the Products page.
3. Open Billing.
4. Search and add products to the bill.
5. Enter discount percentage if needed.
6. Proceed to payment.
7. Select Cash, UPI QR, or Card.
8. Confirm payment and generate the invoice.
9. Print or download the invoice as PDF.

## Configuration

Company and payment settings are stored in `config.py`.

```python
COMPANY = {
    "name": "XE Stores",
    "address": "Main Market Road, Bengaluru",
    "phone": "+91 98765 43210",
    "email": "billing@example.com",
    "gstin": "29ABCDE1234F1Z5",
}

UPI_ID = "xestores@upi"
```

For production, set a strong secret key using an environment variable:

```powershell
$env:SECRET_KEY="your-secure-secret-key"
```

## Database

The SQLite database is created automatically at:

```text
database/billing.db
```

Tables include:

- users
- customers
- products
- bills
- bill_items
- payments
- inventory
- audit_logs

The customer table may still exist for backward compatibility with earlier database versions, but the current app UI does not use a customer section.

## Security Notes

- Passwords are hashed using Werkzeug security helpers.
- SQL queries use parameterized statements.
- CSRF tokens are checked for form submissions.
- Sessions use HTTP-only cookies.
- Admin-only actions are protected with role checks.

## Development Notes

- Static styling lives in `static/css/style.css`.
- Frontend interactions and billing calculations live in `static/js/script.js`.
- Flask routes, database initialization, and business logic live in `app.py`.
- Templates are stored in `templates/`.

## Useful Commands

Run the app:

```powershell
python app.py
```

Install dependencies:

```powershell
python -m pip install -r requirements.txt
```

Check Python syntax:

```powershell
python -m py_compile app.py config.py
```
