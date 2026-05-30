import os


class Config:
    SECRET_KEY = os.environ.get("SECRET_KEY", "change-this-secret-key-in-production")
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"
    PERMANENT_SESSION_LIFETIME = 3600
    COMPANY = {
        "name": "XE Stores",
        "address": "Main Market Road, Bengaluru",
        "phone": "+91 98765 43210",
        "email": "billing@example.com",
        "gstin": "29ABCDE1234F1Z5",
    }
    UPI_ID = os.environ.get("UPI_ID", "xestores@upi")
