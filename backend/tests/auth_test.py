"""Sign-in limits, backup codes and account recovery (audit finding M3). Needs sign-up open.

    docker compose exec -T web python - < backend/tests/auth_test.py
"""

import http.cookiejar
import json
import secrets
import urllib.error
import urllib.request

from app import db
from app.reset_access import reset
from app.security import totp_counter

BASE, ORIGIN = "http://localhost:3000", "http://localhost:3100"
failed = 0


def check(name, ok):
    global failed
    failed += not ok
    print("PASS" if ok else "FAIL", name)


class Client:
    def __init__(self):
        self.opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))

    def call(self, path, body=None, forwarded=None):
        headers = {"Content-Type": "application/json", "Origin": ORIGIN}
        if forwarded:
            headers["X-Forwarded-For"] = forwarded
        request = urllib.request.Request(BASE + path, json.dumps(body).encode() if body is not None else None, headers)
        try:
            with self.opener.open(request, timeout=30) as response:
                return response.status, json.loads(response.read())
        except urllib.error.HTTPError as err:
            return err.code, json.loads(err.read())


def code(secret):
    import base64, hashlib, hmac, struct, time
    mac = hmac.new(base64.b32decode(secret), struct.pack(">Q", int(time.time()) // 30), hashlib.sha1).digest()
    offset = mac[-1] & 15
    return f"{(struct.unpack('>I', mac[offset:offset + 4])[0] & 0x7FFFFFFF) % 1000000:06d}"


db.pool.open(wait=True)
email, password = f"auth-{secrets.token_hex(4)}@e2e.test", secrets.token_urlsafe(16)
person = Client()
check("an account is created", person.call("/api/auth/sign-up", {"name": "a", "email": email, "password": password})[0] == 200)

setup = person.call("/api/auth/2fa/setup", {"password": password})[1]
secret = setup["uri"].split("secret=")[1].split("&")[0]
check("a second factor is turned on", person.call("/api/auth/2fa/enable", {"code": code(secret)})[0] == 200)
fresh = person.call("/api/auth/2fa/backup-codes", {"password": password})[1]["backup_codes"]
check("backup codes can be replaced", len(fresh) == 8 and not set(fresh) & set(setup["backup_codes"]))
other = Client()
other.call("/api/auth/sign-in", {"email": email, "password": password})
check("an old backup code is dead", other.call("/api/auth/2fa/verify", {"code": setup["backup_codes"][0]})[0] == 401)
check("a new one works", other.call("/api/auth/2fa/verify", {"code": fresh[0]})[0] == 200)

temporary = reset(email, password=True, two_factor=True)
check("recovery ends every sign-in", person.call("/api/auth/me")[0] == 401 and other.call("/api/auth/me")[0] == 401)
status, reply = Client().call("/api/auth/sign-in", {"email": email, "password": temporary})
check("the temporary password works without the lost factor", status == 200 and reply["two_factor"] is False)

statuses = [Client().call("/api/auth/sign-in", {"email": email, "password": "wrong-password"},
                          forwarded=f"198.51.100.{n}")[0] for n in range(12)]
check("guessing is stopped, and a made-up forwarding address does not help", 429 in statuses and statuses[0] == 401)
check("the count is in the database", db.one("select count(*) as n from rate_limit where key like %s",
                                             f"signin:{email}:%")["n"] == 10)
with db.system():
    db.run("delete from rate_limit")
db.pool.close()
print("All checks passed." if not failed else f"{failed} failed.")
raise SystemExit(bool(failed))
