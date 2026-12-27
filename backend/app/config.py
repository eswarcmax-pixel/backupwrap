import os

DATABASE_URL = os.environ["DATABASE_URL"]
APP_URL = os.environ.get("APP_URL", "http://localhost:3100").rstrip("/")
STATIC_DIR = os.environ.get("STATIC_DIR", "static")
HISTORY_DAYS = 365
SECURE_COOKIES = APP_URL.startswith("https://")

# Scheduled reports. Delivery stays off until a host and sender are set.
SMTP_HOST = os.environ.get("SMTP_HOST", "")
SMTP_PORT = int(os.environ.get("SMTP_PORT", "587"))
SMTP_USER = os.environ.get("SMTP_USER", "")
SMTP_PASSWORD = os.environ.get("SMTP_PASSWORD", "")
SMTP_FROM = os.environ.get("SMTP_FROM", "")
SMTP_SECURITY = os.environ.get("SMTP_SECURITY", "starttls")  # or "tls"
