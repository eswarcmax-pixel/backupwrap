"""The two halves of an OpenID Connect sign-in. See app/oidc.py for what is trusted."""

import secrets

from fastapi import APIRouter, Request
from fastapi.responses import RedirectResponse

from .. import db, oidc, security_log
from ..audit import audit
from ..config import APP_URL, OIDC_NAME, SECURE_COOKIES
from ..deps import memberships, start_session
from ..security import address_of, limit

router = APIRouter(prefix="/api/auth/sso")
COOKIE = "bw_sso"
PATH = "/api/auth/sso"


def back(where):
    response = RedirectResponse(f"{APP_URL}{where}", status_code=303)
    response.delete_cookie(COOKIE, path=PATH)
    return response


@router.get("")
def available():
    return {"enabled": oidc.enabled(), "name": OIDC_NAME}


@router.get("/start")
def start(request: Request):
    limit(f"sso:{address_of(request)}", 30, 300)
    if not oidc.enabled():
        return back("/sign-in")
    state, nonce, verifier = (secrets.token_urlsafe(32) for _ in range(3))
    try:
        response = RedirectResponse(oidc.authorization_url(state, nonce, verifier), status_code=303)
    except oidc.SsoError as err:
        security_log.event("sso_failed", reason=str(err))
        return back("/sign-in?sso=failed")
    # this browser must be the one that comes back
    response.set_cookie(COOKIE, f"{state}.{nonce}.{verifier}", max_age=600, httponly=True, samesite="lax",
                        secure=SECURE_COOKIES, path=PATH)
    return response


@router.get("/callback")
def callback(request: Request, code: str = "", state: str = ""):
    limit(f"sso:{address_of(request)}", 30, 300)
    kept = request.cookies.get(COOKIE, "").split(".")
    if not oidc.enabled() or len(kept) != 3 or not code or not secrets.compare_digest(kept[0].encode(), state.encode()):
        return back("/sign-in?sso=failed")
    try:
        email, used_mfa = oidc.exchange(code, kept[2], kept[1])
    except oidc.SsoError as err:
        security_log.event("sso_failed", reason=str(err), address=address_of(request))
        return back("/sign-in?sso=failed")
    user = db.one("select * from users where email = %s", email)
    if not user:
        security_log.event("sso_failed", reason="no account", email=email)
        return back("/sign-in?sso=no_account")
    # a second factor the provider did not do is still asked for here
    pending = bool(user["totp_secret"]) and not used_mfa
    response = back("/two-factor" if pending else "/app")
    start_session(response, user["id"], mfa_pending=pending, request=request, mfa=used_mfa)
    if not pending:
        for member in memberships(user["id"]):
            audit(member["org_id"], email, "auth.sign_in_sso", email)
    return response
