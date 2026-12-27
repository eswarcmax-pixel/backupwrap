"""Controls added for SOC 2 readiness: password change, idle sign-out, headers, security events.
Needs sign-up open. Run in the web container:

    docker compose exec -T web python - < backend/tests/soc_test.py
"""

import http.cookiejar
import json
import secrets
import urllib.error
import urllib.request

from app import db

BASE, ORIGIN = "http://localhost:3000", "http://localhost:3100"
failed = 0


def check(name, ok):
    global failed
    failed += not ok
    print("PASS" if ok else "FAIL", name)


class Client:
    def __init__(self):
        self.opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
        self.headers = {}

    def call(self, path, body=None):
        request = urllib.request.Request(BASE + path, json.dumps(body).encode() if body is not None else None,
                                         {"Content-Type": "application/json", "Origin": ORIGIN})
        try:
            with self.opener.open(request, timeout=30) as response:
                self.headers = response.headers
                return response.status
        except urllib.error.HTTPError as err:
            self.headers = err.headers
            return err.code


db.pool.open(wait=True)
email, first, second = f"soc-{secrets.token_hex(4)}@e2e.test", secrets.token_urlsafe(16), secrets.token_urlsafe(16)
one, two = Client(), Client()
check("an account is created", one.call("/api/auth/sign-up", {"name": "soc", "email": email, "password": first}) == 200)
check("and signs in twice", two.call("/api/auth/sign-in", {"email": email, "password": first}) == 200)
check("security headers are sent", all(one.headers.get(h) for h in (
    "Content-Security-Policy", "X-Content-Type-Options", "Cross-Origin-Opener-Policy", "Permissions-Policy")))
check("a wrong current password changes nothing",
      one.call("/api/auth/password", {"current": "not-it-at-all", "password": second}) == 401)
check("a short password is refused", one.call("/api/auth/password", {"current": first, "password": "short"}) == 422)
check("the password changes", one.call("/api/auth/password", {"current": first, "password": second}) == 200)
check("this sign-in stays", one.call("/api/auth/me") == 200)
check("the other one is ended", two.call("/api/auth/me") == 401)
check("the old password no longer works", Client().call("/api/auth/sign-in", {"email": email, "password": first}) == 401)
check("the new one does", two.call("/api/auth/sign-in", {"email": email, "password": second}) == 200)
db.run("update session set last_seen = now() - interval '2 days' where user_id = "
       "(select id from users where email = %s)", email)
check("a sign-in left idle is over", one.call("/api/auth/me") == 401)
db.pool.close()
print("All checks passed." if not failed else f"{failed} failed.")
raise SystemExit(bool(failed))
