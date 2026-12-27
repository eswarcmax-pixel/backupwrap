"""Registration, organization creation and outbound limits (audit finding H1). Run against an install with
sign-up closed, in the web container:

    docker compose exec -T web python - < backend/tests/security_test.py
"""

import http.cookiejar
import json
import secrets
import urllib.error
import urllib.request

from app import db, direct
from app.alerts import post_webhook

BASE, ORIGIN = "http://localhost:3000", "http://localhost:3100"
RUN = secrets.token_hex(4)
failed = 0


def check(name, ok, detail=""):
    global failed
    failed += not ok
    print("PASS" if ok else f"FAIL {detail}", name)


class Client:
    def __init__(self):
        self.opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))

    def call(self, path, body=None, method=None):
        request = urllib.request.Request(BASE + path, json.dumps(body).encode() if body is not None else None,
                                         {"Content-Type": "application/json", "Origin": ORIGIN}, method=method)
        try:
            with self.opener.open(request, timeout=60) as response:
                return response.status, json.loads(response.read())
        except urllib.error.HTTPError as err:
            return err.code, json.loads(err.read())


def account(invitation="", email=None):
    client = Client()
    client.email = email or f"sec-{secrets.token_hex(4)}@e2e.test"
    client.status, client.reply = client.call("/api/auth/sign-up", {"name": "sec", "email": client.email,
                                              "password": secrets.token_urlsafe(16), "invitation": invitation})
    return client


db.pool.open(wait=True)
system = getattr(db, "system", None)  # named work that spans organizations
with (system() if system else __import__("contextlib").nullcontext()):
    stranger = account()
    check("a stranger cannot register", stranger.status == 403, f"{stranger.status} {stranger.reply}")

    org, token, invited = f"e2e-{RUN}", secrets.token_urlsafe(24), f"invited-{RUN}@e2e.test"
    db.run("insert into org (id, name) values (%s, %s)", org, f"e2e security {RUN}")
    db.run("insert into invitation values (%s, %s, %s, 'admin', now() + interval '1 day')", token, org, invited)
    check("an invitation is for its address only", account(token, f"other-{RUN}@e2e.test").status == 403)
    check("a made-up invitation does nothing", account("nope", invited).status == 403)
    guest = account(token, invited)
    check("the invited person can register", guest.status == 200, f"{guest.status} {guest.reply}")
    check("and join", guest.call(f"/api/team/invitations/{token}/accept", {})[0] == 200)
    check("but cannot create an organization of their own", guest.call("/api/org", {"name": "e2e mine"})[0] == 403)

    listing = guest.call("/api/connections")[1]
    check("an administrator of an organization is not a platform administrator", listing.get("platform_admin") is False)
    probe = {"vendor": "veeam", "name": "probe", "host": "commvault", "port": 8443, "auth_method": "password",
             "credential": {"username": "x", "secret": "x"}}
    for path in ("/api/connections/validate", "/api/connections"):
        status, reply = guest.call(path, probe)
        check(f"so cannot probe the network through {path}", status == 403, f"{status} {reply}")
    check("the refusal is recorded", db.one("select 1 from audit_event where org_id = %s and action = 'connection.denied'", org) is not None)

    check("an unapproved port is refused", direct.refusal("backup.example", 5432) is not None)
    check("an approved one is not", direct.refusal("backup.example", 9419) is None)
    for url in ("https://hooks.slack.com.evil.test/x", "http://hooks.slack.com/x", "https://db:5432/x"):
        check(f"no webhook to {url}", post_webhook(url, "x") is False)

    db.run("delete from org where id = %s", org)
    db.run("delete from users where email like %s", f"%-{RUN}@e2e.test")
db.pool.close()
print("All checks passed." if not failed else f"{failed} failed.")
raise SystemExit(bool(failed))
