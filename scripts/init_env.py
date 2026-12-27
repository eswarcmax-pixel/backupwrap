"""Add any missing secret to .env. Values already there are kept; none is ever printed."""

import base64
import secrets
from pathlib import Path

path = Path(__file__).parent.parent / ".env"
text = path.read_text(encoding="utf-8") if path.exists() else ""
have = {line.split("=", 1)[0].strip() for line in text.splitlines() if "=" in line}
wanted = {name: secrets.token_hex(24) for name in (
    "POSTGRES_PASSWORD", "BW_MIGRATOR_PASSWORD", "BW_APP_PASSWORD", "BW_WORKER_PASSWORD", "BW_BACKUP_PASSWORD")}
wanted["BACKUPWRAP_CREDENTIAL_KEY"] = base64.b64encode(secrets.token_bytes(32)).decode()
added = [name for name in wanted if name not in have]
if added:
    with path.open("a", encoding="utf-8", newline="\n") as out:
        out.write(("" if not text or text.endswith("\n") else "\n") + "".join(f"{n}={wanted[n]}\n" for n in added))
print("Added to .env: " + (", ".join(added) if added else "nothing, all present"))
