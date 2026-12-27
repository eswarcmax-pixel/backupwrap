"""Passwords, tokens, TOTP and rate limiting, on the standard library."""

import base64
import hashlib
import hmac
import secrets
import struct
import threading
import time
from collections import defaultdict, deque
from urllib.parse import quote

from fastapi import HTTPException

from . import security_log

SCRYPT = {"n": 2**15, "r": 8, "p": 1, "maxmem": 2**26, "dklen": 32}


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


_hits = defaultdict(deque)
_lock = threading.Lock()


def limit(key, attempts, seconds):
    """In-memory limit; correct for a single server process."""
    now = time.monotonic()
    with _lock:
        hits = _hits[key]
        while hits and hits[0] <= now - seconds:
            hits.popleft()
        if len(hits) >= attempts:
            security_log.event("rate_limited", key=key)
            raise HTTPException(429, "Too many attempts. Wait a few minutes and try again.")
        hits.append(now)
