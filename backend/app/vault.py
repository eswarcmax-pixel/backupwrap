"""Secrets the database holds encrypted: vendor credentials, second-factor secrets and webhook addresses.

BACKUPWRAP_CREDENTIAL_KEY (or the file named by BACKUPWRAP_CREDENTIAL_KEY_FILE) holds the current key, 32
random bytes in base64. BACKUPWRAP_CREDENTIAL_KEY_PREVIOUS lists retired keys, comma separated, which can
still open old values until `python -m app.rotate_keys` has sealed them again. Each value records which key
sealed it. Without a current key nothing new is stored.
"""

import base64
import hashlib
import json
import os
import secrets
from pathlib import Path

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from backupwrap.common import SourceError

from . import db

VERSION = b"BW1"  # followed by 4 bytes naming the key, then the nonce
TEXT = "enc:"


def _key(value):
    raw = base64.b64decode(value.strip(), validate=True)
    if len(raw) != 32:
        raise RuntimeError("An encryption key must be 32 bytes in base64")
    return hashlib.sha256(raw).digest()[:4], AESGCM(raw)


def _load():
    value = os.environ.get("BACKUPWRAP_CREDENTIAL_KEY", "")
    path = os.environ.get("BACKUPWRAP_CREDENTIAL_KEY_FILE", "")
    if not value and path:
        value = Path(path).read_text(encoding="ascii")
    old = os.environ.get("BACKUPWRAP_CREDENTIAL_KEY_PREVIOUS", "").split(",")
    return _key(value) if value.strip() else None, [_key(v) for v in old if v.strip()]


CURRENT, PREVIOUS = _load()


def enabled():
    return CURRENT is not None


def _encrypt(data, bound):
    if not CURRENT:
        raise RuntimeError("no encryption key is configured")
    name, key = CURRENT
    nonce = secrets.token_bytes(12)
    return VERSION + name + nonce + key.encrypt(nonce, data, bound)


def _decrypt(sealed, bound):
    sealed = bytes(sealed)
    keys = ([CURRENT] if CURRENT else []) + PREVIOUS
    if sealed.startswith(VERSION):
        candidates = [(key, sealed[7:]) for name, key in keys if name == sealed[3:7]]
    else:  # sealed before keys were versioned
        candidates = [(key, sealed) for _, key in keys]
    for key, body in candidates:
        try:
            return key.decrypt(body[:12], body[12:], bound)
        except InvalidTag:
            pass
    raise InvalidTag


def current(sealed):
    """Whether a value is sealed with the key in use now."""
    return bool(CURRENT) and bytes(sealed).startswith(VERSION + CURRENT[0])


def _bound(connection_id, origin, method):
    """A sealed value opens only for the connection, address and sign-in method it was entered for."""
    return "\n".join((connection_id, origin, method)).encode()


def seal(connection_id, origin, method, value):
    return _encrypt(json.dumps(value).encode(), _bound(connection_id, origin, method))


def unseal(connection_id, origin, method, sealed):
    if not CURRENT:
        raise SourceError("the server has no credential key, so stored credentials cannot be read", kind="auth")
    try:
        return json.loads(_decrypt(sealed, _bound(connection_id, origin, method)))
    except InvalidTag:
        raise SourceError("the stored credential cannot be opened with this key; enter it again", kind="auth") from None


def protect(kind, owner, text):
    """A short secret for a text column, usable only for the same kind of thing and the same owner."""
    return TEXT + base64.b64encode(_encrypt(text.encode(), f"{kind}\n{owner}".encode())).decode()


def reveal(kind, owner, stored):
    """The secret, or None if it cannot be opened. A value without the prefix predates encryption."""
    if not stored or not stored.startswith(TEXT):
        return stored
    try:
        return _decrypt(base64.b64decode(stored[len(TEXT):]), f"{kind}\n{owner}".encode()).decode()
    except InvalidTag:
        return None


# every secret kept in a text column: kind, table, the column naming its owner, the columns holding it
TEXT_SECRETS = (("totp", "users", "id", ("totp_secret", "totp_pending")),
                ("webhook", "alert_setting", "org_id", ("webhook_url",)))


def reseal():
    """Encrypt anything still in the clear and move everything to the current key. Returns how many changed."""
    changed, unreadable = 0, 0
    with db.system(), db.transaction() as conn:
        for kind, table, owner, columns in TEXT_SECRETS:
            for column in columns:
                for row in conn.execute(f"select {owner} as owner, {column} as value from {table} "
                                        f"where coalesce({column}, '') <> ''").fetchall():
                    value = row["value"]
                    if value.startswith(TEXT) and current(base64.b64decode(value[len(TEXT):])):
                        continue
                    plain = reveal(kind, row["owner"], value)
                    if plain is None:
                        unreadable += 1
                        continue
                    conn.execute(f"update {table} set {column} = %s where {owner} = %s",
                                 (protect(kind, row["owner"], plain), row["owner"]))
                    changed += 1
        for row in conn.execute("select connection_id, origin, method, sealed from connection_credential").fetchall():
            if current(row["sealed"]):
                continue
            bound = _bound(row["connection_id"], row["origin"], row["method"])
            try:
                plain = _decrypt(row["sealed"], bound)
            except InvalidTag:
                unreadable += 1
                continue
            conn.execute("update connection_credential set sealed = %s where connection_id = %s",
                         (_encrypt(plain, bound), row["connection_id"]))
            changed += 1
    return changed, unreadable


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
