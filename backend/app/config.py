import os

DATABASE_URL = os.environ["DATABASE_URL"]
APP_URL = os.environ.get("APP_URL", "http://localhost:3100").rstrip("/")
STATIC_DIR = os.environ.get("STATIC_DIR", "static")
HISTORY_DAYS = 365
SECURE_COOKIES = APP_URL.startswith("https://")
