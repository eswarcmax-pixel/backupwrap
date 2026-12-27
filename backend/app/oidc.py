"""OpenID Connect sign-in, for the one identity provider the server's operator configures.

Set in the environment, never by an organization: whoever chooses the provider can sign in as any account it
vouches for. Only existing accounts can sign in this way; nothing is created and no role is granted.
"""

import base64
import hashlib
import json
import ssl
import time
import urllib.error
import urllib.parse
import urllib.request

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import padding, rsa

from .config import (APP_URL, OIDC_CA_FILE, OIDC_CLIENT_ID, OIDC_CLIENT_SECRET, OIDC_ISSUER, OIDC_NAME,
                     OIDC_TRUST_EMAIL)

REDIRECT = f"{APP_URL}/api/auth/sso/callback"


class SsoError(Exception):
    pass


def enabled():
    return bool(OIDC_ISSUER and OIDC_CLIENT_ID and OIDC_CLIENT_SECRET)


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def fetch(url, form=None, headers=None):
    if not url.startswith("https://"):
        raise SsoError("the identity provider gave an address that is not https")
    context = ssl.create_default_context(cafile=OIDC_CA_FILE or None)
    opener = urllib.request.build_opener(_NoRedirect, urllib.request.HTTPSHandler(context=context))
    data = urllib.parse.urlencode(form).encode() if form else None
    try:
        with opener.open(urllib.request.Request(url, data, headers or {}), timeout=15) as response:
            return json.loads(response.read(1_000_000))
    except (urllib.error.URLError, ValueError, OSError) as err:
        raise SsoError(f"the identity provider could not be read: {type(err).__name__}") from None


def discover():
    found = fetch(OIDC_ISSUER.rstrip("/") + "/.well-known/openid-configuration")
    if found.get("issuer") != OIDC_ISSUER:
        raise SsoError("the discovery document names a different issuer")
    return found


def _b64(data):
    return base64.urlsafe_b64decode(data + "=" * (-len(data) % 4))


def encode(data):
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def authorization_url(state, nonce, verifier):
    query = {"response_type": "code", "client_id": OIDC_CLIENT_ID, "redirect_uri": REDIRECT,
             "scope": "openid email profile", "state": state, "nonce": nonce, "code_challenge_method": "S256",
             "code_challenge": encode(hashlib.sha256(verifier.encode()).digest())}
    endpoint = discover()["authorization_endpoint"]
    if not endpoint.startswith("https://"):
        raise SsoError("the identity provider gave an address that is not https")
    return f"{endpoint}{'&' if '?' in endpoint else '?'}{urllib.parse.urlencode(query)}"


def verify(token, keys, nonce, now=None):
    """The claims of an ID token, only if everything about it holds. RS256 and nothing else."""
    now = now or time.time()
    try:
        head, body, signature = token.split(".")
        header, claims = json.loads(_b64(head)), json.loads(_b64(body))
        if header.get("alg") != "RS256":
            raise SsoError("the token is not signed with RS256")
        usable = [k for k in keys if k.get("kty") == "RSA" and k.get("use", "sig") == "sig"
                  and (header.get("kid") is None or k.get("kid") == header["kid"])]
        if len(usable) != 1:
            raise SsoError("no single key of the identity provider matches the token")
        number = lambda name: int.from_bytes(_b64(usable[0][name]), "big")
        rsa.RSAPublicNumbers(number("e"), number("n")).public_key().verify(
            _b64(signature), f"{head}.{body}".encode(), padding.PKCS1v15(), hashes.SHA256())
        audience = claims["aud"] if isinstance(claims["aud"], list) else [claims["aud"]]
        if claims["iss"] != OIDC_ISSUER:
            raise SsoError("the token is from a different issuer")
        if OIDC_CLIENT_ID not in audience or (len(audience) > 1 and claims.get("azp") != OIDC_CLIENT_ID):
            raise SsoError("the token is for a different application")
        if claims["exp"] <= now - 60 or claims["iat"] > now + 60 or claims["iat"] < now - 600:
            raise SsoError("the token is expired or not current")
        if not nonce or claims.get("nonce") != nonce:
            raise SsoError("the token does not belong to this sign-in")
        return claims
    except InvalidSignature:
        raise SsoError("the token signature is wrong") from None
    except (ValueError, KeyError, TypeError) as err:
        raise SsoError(f"the token is not readable: {type(err).__name__}") from None


def exchange(code, verifier, nonce):
    """(email, used_mfa) for the code the provider returned."""
    found = discover()
    basic = base64.b64encode(f"{urllib.parse.quote(OIDC_CLIENT_ID, safe='')}:"
                             f"{urllib.parse.quote(OIDC_CLIENT_SECRET, safe='')}".encode()).decode()
    reply = fetch(found["token_endpoint"], {"grant_type": "authorization_code", "code": code,
                                            "redirect_uri": REDIRECT, "code_verifier": verifier},
                  {"Authorization": f"Basic {basic}"})
    claims = verify(str(reply.get("id_token") or ""), fetch(found["jwks_uri"]).get("keys") or [], nonce)
    email = str(claims.get("email") or "").strip().lower()
    if not email or not (claims.get("email_verified") is True or OIDC_TRUST_EMAIL):
        raise SsoError("the identity provider did not give a verified email address")
    return email, "mfa" in (claims.get("amr") or [])

