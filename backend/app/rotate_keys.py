"""Seal every stored secret with the current key. Set the new key, list the old one in
BACKUPWRAP_CREDENTIAL_KEY_PREVIOUS, restart, then run in the web container:

    python -m app.rotate_keys
"""

from . import db, vault

if __name__ == "__main__":
    if not vault.enabled():
        raise SystemExit("No current key is configured.")
    db.start()
    changed, unreadable = vault.reseal()
    db.pool.close()
    print(f"{changed} secrets sealed with the current key.")
    if unreadable:
        raise SystemExit(f"{unreadable} could not be opened with any configured key; keep the old key and check.")
