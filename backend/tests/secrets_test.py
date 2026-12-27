"""Second-factor secrets, webhook addresses and vendor credentials are encrypted, and keys can be changed
(audit findings M1 and M10). Run in the web container:

    docker compose exec -T web python - < backend/tests/secrets_test.py

The rotation check works inside a transaction that is always rolled back.
"""

import base64
import os
import secrets
from contextlib import contextmanager

import psycopg
from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from app import db, vault

failed = 0


def check(name, ok):
    global failed
    failed += not ok
    print("PASS" if ok else "FAIL", name)


db.pool.open(wait=True)
check("this server has a key", vault.enabled())

sealed = vault.protect("totp", "user-1", "JBSWY3DPEHPK3PXP")
check("the stored form does not contain the secret", sealed.startswith("enc:") and "JBSWY3DP" not in sealed)
check("it opens for its owner", vault.reveal("totp", "user-1", sealed) == "JBSWY3DPEHPK3PXP")
check("not for another owner", vault.reveal("totp", "user-2", sealed) is None)
check("nor as another kind of secret", vault.reveal("webhook", "user-1", sealed) is None)
check("sealing twice gives different values", vault.protect("totp", "user-1", "JBSWY3DPEHPK3PXP") != sealed)

# a value sealed before keys were versioned still opens
nonce = secrets.token_bytes(12)
legacy = nonce + vault.CURRENT[1].encrypt(nonce, b'{"secret": "old"}', vault._bound("c", "o", "password"))
check("a credential sealed by the previous release opens", vault.unseal("c", "o", "password", legacy) == {"secret": "old"})

with db.system():
    stored = db.all_rows("select totp_secret as value from users where coalesce(totp_secret, '') <> '' "
                         "union all select totp_pending from users where coalesce(totp_pending, '') <> '' "
                         "union all select webhook_url from alert_setting where webhook_url <> ''")
check(f"none of {len(stored)} stored secrets is in the clear", all(r["value"].startswith("enc:") for r in stored))
with db.system():
    sealed_rows = db.all_rows("select sealed from connection_credential")
check(f"all {len(sealed_rows)} vendor credentials use the current key", all(vault.current(r["sealed"]) for r in sealed_rows))

# rotation: plain and old-key values move to a new key; nothing here is committed
old, previous = vault.CURRENT, vault.PREVIOUS
real_transaction = db.transaction
try:
    with db.system(), real_transaction() as conn:
        @contextmanager
        def same_transaction():
            yield conn

        plain, older = secrets.token_hex(12), secrets.token_hex(12)
        for user, value in ((plain, "PLAINSECRET234567"), (older, vault.protect("totp", older, "OLDKEYSECRET23456"))):
            conn.execute("insert into users (id, email, name, password_hash, totp_secret) values (%s, %s, 't', 'x', %s)",
                         (user, f"{user}@e2e.test", value))
        vault.CURRENT, vault.PREVIOUS = vault._key(base64.b64encode(os.urandom(32)).decode()), [old]
        db.transaction = same_transaction
        changed, unreadable = vault.reseal()
        rows = {r["id"]: r["totp_secret"] for r in conn.execute(
            "select id, totp_secret from users where id in (%s, %s)", (plain, older))}
        vault.PREVIOUS = []  # the old key is gone
        check("a secret left in the clear is encrypted", rows[plain].startswith("enc:")
              and vault.reveal("totp", plain, rows[plain]) == "PLAINSECRET234567")
        check("a secret sealed with the old key opens without it", vault.reveal("totp", older, rows[older]) == "OLDKEYSECRET23456")
        check("nothing was unreadable", changed >= 2 and unreadable == 0)
        raise psycopg.Rollback  # leaving by exception: the connection rolls everything back
except psycopg.Rollback:
    pass
finally:
    db.transaction = real_transaction
    vault.CURRENT, vault.PREVIOUS = old, previous

with db.system():
    check("the rotation check left no trace", not db.one("select 1 from users where id in (%s, %s)", plain, older))
db.pool.close()
print("All checks passed." if not failed else f"{failed} failed.")
raise SystemExit(bool(failed))
