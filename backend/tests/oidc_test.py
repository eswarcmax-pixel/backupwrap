"""Single sign-on: every part of an ID token that must be refused, and who may sign in. Run in the web container
with a made-up identity provider; no network is used."""

import json
import secrets
import time

from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import padding, rsa
from fastapi import Response

from app import db, oidc
from app.routers import sso

failures = []
ISSUER, CLIENT = "https://idp.example", "backupwrap"


def check(label, condition):
    print(("PASS " if condition else "FAIL ") + label)
    if not condition:
        failures.append(label)


private = rsa.generate_private_key(public_exponent=65537, key_size=2048)
numbers = private.public_key().public_numbers()
number = lambda n: oidc.encode(n.to_bytes((n.bit_length() + 7) // 8, "big"))
KEYS = [{"kty": "RSA", "kid": "one", "use": "sig", "n": number(numbers.n), "e": number(numbers.e)}]
oidc.OIDC_ISSUER, oidc.OIDC_CLIENT_ID, oidc.OIDC_CLIENT_SECRET, oidc.OIDC_TRUST_EMAIL = ISSUER, CLIENT, "s", False


def token(key=private, alg="RS256", **change):
    now = int(time.time())
    claims = {"iss": ISSUER, "aud": CLIENT, "exp": now + 300, "iat": now, "nonce": "n1",
              "email": "Someone@Example.test", "email_verified": True, **change}
    head = oidc.encode(json.dumps({"alg": alg, "kid": "one"}).encode())
    body = oidc.encode(json.dumps(claims).encode())
    return f"{head}.{body}." + oidc.encode(key.sign(f"{head}.{body}".encode(), padding.PKCS1v15(), hashes.SHA256()))


def refused(value, nonce="n1"):
    try:
        oidc.verify(value, KEYS, nonce)
        return False
    except oidc.SsoError:
        return True


check("a correct token is accepted", oidc.verify(token(), KEYS, "n1")["iss"] == ISSUER)
check("another key's signature", refused(token(rsa.generate_private_key(public_exponent=65537, key_size=2048))))
check("an unsigned token", refused(token(alg="none")))
check("another issuer", refused(token(iss="https://evil.example")))
check("another application", refused(token(aud="other")))
check("several audiences without naming us", refused(token(aud=[CLIENT, "other"])))
check("an expired token", refused(token(exp=int(time.time()) - 600)))
check("an old token", refused(token(iat=int(time.time()) - 3600)))
check("another sign-in's nonce", refused(token(), "n2"))
check("rubbish", refused("a.b.c"))

# the whole callback, against a provider that answers from memory
given = {}
oidc.fetch = lambda url, form=None, headers=None: (
    {"issuer": ISSUER, "authorization_endpoint": f"{ISSUER}/authorize", "token_endpoint": f"{ISSUER}/token",
     "jwks_uri": f"{ISSUER}/keys"} if url.endswith("openid-configuration")
    else {"keys": KEYS} if url.endswith("/keys") else {"id_token": given["token"]})


class Request:
    def __init__(self, cookies):
        self.cookies, self.headers = cookies, {}
        self.client = type("C", (), {"host": "192.0.2.1"})()


email = f"sso-{secrets.token_hex(4)}@e2e.test"


def come_back(state="s1", cookie="s1.n1.v1", **claims):
    given["token"] = token(email=email, **claims)
    reply = sso.callback(Request({sso.COOKIE: cookie}), code="c", state=state)
    return reply.headers["location"], reply.headers.get("set-cookie", "") + str(reply.raw_headers)


db.start()
db.spanning.set(True)
check("someone without an account is not let in and none is made",
      "sso=no_account" in come_back()[0] and not db.one("select 1 from users where email = %s", email))
db.run("insert into users (id, email, name, password_hash) values (%s, %s, 'sso', 'x')", email[:20], email)
check("a state that does not match is refused", "sso=failed" in come_back(state="other")[0])
check("no cookie is refused", "sso=failed" in come_back(cookie="")[0])
check("an unverified address is refused", "sso=failed" in come_back(email_verified=False)[0])
where, cookies = come_back()
check("an existing account signs in", where.endswith("/app") and "bw_session" in cookies.replace("b'", ""))
db.run("delete from users where email = %s", email)
print("All checks passed." if not failures else f"{len(failures)} checks failed.")
raise SystemExit(1 if failures else 0)
