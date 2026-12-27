"""Vendor credentials for direct connections, encrypted with a key that is not in the database.

BACKUPWRAP_CREDENTIAL_KEY (or the file named by BACKUPWRAP_CREDENTIAL_KEY_FILE) holds 32 random bytes in
base64. Without it the server stores no vendor credential. Losing it makes the stored ones unreadable.
"""

import base64
import json
import os
import secrets
from pathlib import Path

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from backupwrap.common import SourceError

from . import db


def _load():
    value = os.environ.get("BACKUPWRAP_CREDENTIAL_KEY", "")
    path = os.environ.get("BACKUPWRAP_CREDENTIAL_KEY_FILE", "")
    if not value and path:
        value = Path(path).read_text(encoding="ascii")
    if not value.strip():
        return None
    key = base64.b64decode(value.strip(), validate=True)
    if len(key) != 32:
        raise RuntimeError("BACKUPWRAP_CREDENTIAL_KEY must be 32 bytes in base64")
    return AESGCM(key)


KEY = _load()


def enabled():
    return KEY is not None


def _bound(connection_id, origin, method):
    """A sealed value opens only for the connection, address and sign-in method it was entered for."""
    return "\n".join((connection_id, origin, method)).encode()


def seal(connection_id, origin, method, value):
    nonce = secrets.token_bytes(12)
    return nonce + KEY.encrypt(nonce, json.dumps(value).encode(), _bound(connection_id, origin, method))


def unseal(connection_id, origin, method, sealed):
    if not KEY:
        raise SourceError("the server has no credential key, so stored credentials cannot be read", kind="auth")
    try:
        return json.loads(KEY.decrypt(bytes(sealed[:12]), bytes(sealed[12:]), _bound(connection_id, origin, method)))
    except InvalidTag:
        raise SourceError("the stored credential cannot be opened with this key; enter it again", kind="auth") from None


class Store:
    """The same interface as the agent's credential file, for one connection."""

    def __init__(self, connection_id, extra):
        self.connection_id, self.extra = connection_id, extra  # extra: what the server adds (guard, TLS rule)

    def modified(self):
        row = db.one("select updated_at from connection_credential where connection_id = %s", self.connection_id)
        return row["updated_at"] if row else 0

    def get(self, key):
        row = db.one("select * from connection_credential where connection_id = %s", key)
        if not row:
            return None
        value = unseal(key, row["origin"], row["method"], row["sealed"])
        return {"origin": row["origin"], "method": row["method"], "username": row["username"],
                "ca_data": row["ca_pem"] or None, **value, **self.extra}

    def put(self, key, entry):
        sealed = seal(key, entry["origin"], entry["method"], {"secrets": entry["secrets"]})
        db.run("insert into connection_credential (connection_id, origin, method, username, ca_pem, sealed) "
               "values (%s, %s, %s, %s, %s, %s) on conflict (connection_id) do update set origin = excluded.origin, "
               "method = excluded.method, username = excluded.username, ca_pem = excluded.ca_pem, "
               "sealed = excluded.sealed, updated_at = now()",
               key, entry["origin"], entry["method"], entry.get("username") or "", entry.get("ca_data") or "", sealed)
