"""Passwords, tokens, TOTP, rate limiting and the caller's address."""

import base64
import hashlib
import hmac
import secrets
import struct
import time
from urllib.parse import quote

from fastapi import HTTPException

from . import db, security_log
from .net import client_address

SCRYPT = {"n": 2**15, "r": 8, "p": 1, "maxmem": 2**26, "dklen": 32}


def address_of(request):
    return client_address(request.client.host if request.client else "", request.headers.get("x-forwarded-for", ""))


def new_id():
    return secrets.token_hex(12)


def digest(value):
    """For high-entropy secrets only (tokens, codes). Passwords use hash_password."""
    return hashlib.sha256(value.encode()).hexdigest()


def hash_password(password):
    salt = secrets.token_bytes(16)
    key = hashlib.scrypt(password.encode(), salt=salt, **SCRYPT)
    return f"{salt.hex()}${key.hex()}"


def check_password(password, stored):
    salt, key = stored.split("$")
    actual = hashlib.scrypt(password.encode(), salt=bytes.fromhex(salt), **SCRYPT)
    return hmac.compare_digest(actual.hex(), key)


# Compared against when the account does not exist, so timing does not reveal it.
DUMMY_HASH = hash_password(secrets.token_hex(16))


def new_totp_secret():
    return base64.b32encode(secrets.token_bytes(20)).decode()


def totp_uri(secret, email):
    return f"otpauth://totp/BackupWrap:{quote(email)}?secret={secret}&issuer=BackupWrap"


def totp_counter(secret, code, after=0, now=None):
    """The time step a code matches, or None. Steps already used (<= after) are refused."""
    current = int(now if now is not None else time.time()) // 30
    key = base64.b32decode(secret)
    for step in (current - 1, current, current + 1):
        mac = hmac.new(key, struct.pack(">Q", step), hashlib.sha1).digest()
        offset = mac[-1] & 15
        number = struct.unpack(">I", mac[offset:offset + 4])[0] & 0x7FFFFFFF
        if step > after and hmac.compare_digest(f"{number % 1_000_000:06d}", code):
            return step
    return None


def limit(key, attempts, seconds):
    """At most `attempts` per `seconds` for this key, counted in the database."""
    with db.transaction() as conn:
        conn.execute("select pg_advisory_xact_lock(hashtextextended(%s, 7))", (key,))  # no racing past the count
        conn.execute("delete from rate_limit where (key = %s and at <= now() - make_interval(secs => %s)) "
                     "or at < now() - interval '1 day'", (key, seconds))
        full = conn.execute("select count(*) as n from rate_limit where key = %s", (key,)).fetchone()["n"] >= attempts
        if not full:
            conn.execute("insert into rate_limit (key) values (%s)", (key,))
    if full:
        security_log.event("rate_limited", key=key)
        raise HTTPException(429, "Too many attempts. Wait a few minutes and try again.")
