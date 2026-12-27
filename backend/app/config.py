import os

DATABASE_URL = os.environ["DATABASE_URL"]
APP_URL = os.environ.get("APP_URL", "http://localhost:3100").rstrip("/")
STATIC_DIR = os.environ.get("STATIC_DIR", "static")
HISTORY_DAYS = 365
SECURE_COOKIES = APP_URL.startswith("https://")
# Email addresses (wildcards allowed) that may decide what this server connects to, besides the first account.
PLATFORM_ADMINS = [p.strip().lower() for p in os.environ.get("BACKUPWRAP_PLATFORM_ADMINS", "").split(",") if p.strip()]
# Off: the first account sets the install up, everyone after it needs an invitation.
OPEN_SIGNUP = os.environ.get("BACKUPWRAP_OPEN_SIGNUP", "").lower() == "true"
# A sign-in nothing has used for this long is over, whatever its expiry says.
IDLE_MINUTES = max(5, int(os.environ.get("BACKUPWRAP_IDLE_MINUTES", "720")))

# Scheduled reports. Delivery stays off until a host and sender are set.
SMTP_HOST = os.environ.get("SMTP_HOST", "")
SMTP_PORT = int(os.environ.get("SMTP_PORT", "587"))
SMTP_USER = os.environ.get("SMTP_USER", "")
SMTP_PASSWORD = os.environ.get("SMTP_PASSWORD", "")
SMTP_FROM = os.environ.get("SMTP_FROM", "")
SMTP_SECURITY = os.environ.get("SMTP_SECURITY", "starttls")  # or "tls"
