import segno
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from psycopg.errors import UniqueViolation
from pydantic import BaseModel, Field

from ..config import OPEN_SIGNUP
from .. import db, security_log, vault
from ..audit import audit
from ..iam import access
from ..deps import COOKIE, current_user, membership, memberships, session_user, start_session, switch_org
from ..security import (DUMMY_HASH, address_of, check_password, digest, hash_password, limit, new_id,
                        new_totp_secret, secrets, totp_counter, totp_uri)

router = APIRouter(prefix="/api/auth")
EMAIL = r"^[^@\s]+@[^@\s]+\.[^@\s]+$"


def totp(user, column):
    secret = vault.reveal("totp", user["id"], user[column])
    if secret is None:
        raise HTTPException(409, "Your second factor cannot be read with this server's key. Use a backup code.")
    return secret


class SignUp(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    email: str = Field(pattern=EMAIL, max_length=200)
    password: str = Field(min_length=12, max_length=200)
    invitation: str = Field(default="", max_length=100)


class SignIn(BaseModel):
    email: str = Field(max_length=200)
    password: str = Field(max_length=200)


class Password(BaseModel):
    password: str = Field(max_length=200)


class Switch(BaseModel):
    org_id: str = Field(max_length=64)


class StepUp(BaseModel):
    value: str = Field(max_length=200)  # the authenticator code when two-factor is on, else the password


class Code(BaseModel):
    code: str = Field(max_length=40)


@router.post("/sign-up")
def sign_up(body: SignUp, request: Request, response: Response):
    limit(f"signup:{address_of(request)}", 20, 600)
    user_id = new_id()
    password_hash = hash_password(body.password)
    try:
        with db.transaction() as conn:
            conn.execute("select pg_advisory_xact_lock(724002)")  # only one account can be the first
            if not (OPEN_SIGNUP or not conn.execute("select 1 from users limit 1").fetchone() or conn.execute(
                    "select 1 from invitation where id = %s and email = %s and expires_at > now()",
                    (body.invitation, body.email.lower())).fetchone()):
                raise HTTPException(403, "Accounts are by invitation. Ask an administrator for an invitation link.")
            # The first account runs the install.
            conn.execute("insert into users (id, email, name, password_hash, platform_admin) "
                         "select %s, %s, %s, %s, not exists (select 1 from users)",
                         (user_id, body.email.lower(), body.name.strip(), password_hash))
    except UniqueViolation:
        raise HTTPException(409, "That email address is already registered.") from None
    start_session(response, user_id, request=request)
    return {"ok": True}


@router.post("/sign-in")
def sign_in(body: SignIn, request: Request, response: Response):
    email = body.email.strip().lower()
    # Guessing is stopped per caller. The count per account alone is far higher, so that someone else cannot
    # easily lock a person out, while guessing spread over many addresses still ends.
    address = address_of(request)
    limit(f"signin:{address}", 30, 300)
    limit(f"signin:{email}:{address}", 10, 300)
    limit(f"signin:{email}", 100, 3600)
    user = db.one("select * from users where email = %s", email)
    if not check_password(body.password, user["password_hash"] if user else DUMMY_HASH) or not user:
        security_log.event("sign_in_failed", email=email, address=address_of(request), known=bool(user))
        for member in memberships(user["id"]) if user else []:
            audit(member["org_id"], email, "auth.sign_in", email, "denied")
        raise HTTPException(401, "Invalid email or password.")
    two_factor = bool(user["totp_secret"])
    start_session(response, user["id"], mfa_pending=two_factor, request=request)
    if not two_factor:
        for member in memberships(user["id"]):
            audit(member["org_id"], email, "auth.sign_in", email)
    return {"two_factor": two_factor}


@router.post("/sign-out")
def sign_out(request: Request, response: Response):
    token = request.cookies.get(COOKIE)
    if token:
        db.run("delete from session where token_hash = %s", digest(token))
    response.delete_cookie(COOKIE, path="/")
    return {"ok": True}


@router.get("/me")
def me(user=Depends(current_user)):
    member = membership(user)
    org = member and {"id": member["org_id"], "name": member["org_name"], "role": member["role"]}
    if org:
        principal = access.Principal(member["org_id"], "user", user["id"])
        org["can"] = principal.held()
        org["is_admin"] = bool(principal.org_wide() & {"users.manage", "agents.manage"})
    orgs = [{"id": m["org_id"], "name": m["org_name"], "role": m["role"]} for m in memberships(user["id"])]
    orgs.sort(key=lambda o: o["name"].lower())
    return {"name": user["name"], "email": user["email"], "two_factor": bool(user["totp_secret"]),
            "org": org, "orgs": orgs}


@router.post("/switch-org")
def switch(body: Switch, request: Request, user=Depends(current_user)):
    if not any(m["org_id"] == body.org_id for m in memberships(user["id"])):
        raise HTTPException(404, "You are not a member of that organization.")
    switch_org(request, body.org_id)
    return {"ok": True}


@router.post("/2fa/verify")
def verify_second_factor(body: Code, request: Request, response: Response):
    user = session_user(request, mfa_pending=True)
    limit(f"2fa:{user['id']}", 6, 300)
    code = body.code.strip()
    step = totp_counter(totp(user, "totp_secret"), code, user["totp_counter"])
    if step:
        # Conditional update: the same code cannot be used by two requests at once.
        used = db.run("update users set totp_counter = %s where id = %s and totp_counter < %s",
                      step, user["id"], step)
    else:
        used = db.run("update users set backup_codes = array_remove(backup_codes, %s) "
                      "where id = %s and %s = any(backup_codes)", digest(code), user["id"], digest(code))
    if not used:
        security_log.event("second_factor_failed", email=user["email"], address=address_of(request))
        raise HTTPException(401, "That code did not work.")
    db.run("delete from session where token_hash = %s", digest(request.cookies[COOKIE]))
    start_session(response, user["id"], request=request, mfa=True)
    for member in memberships(user["id"]):
        audit(member["org_id"], user["email"], "auth.sign_in", user["email"], detail="two-factor")
    return {"ok": True}


@router.post("/2fa/setup")
def setup_second_factor(body: Password, user=Depends(current_user)):
    limit(f"2fa-setup:{user['id']}", 6, 300)
    if user["totp_secret"]:
        raise HTTPException(409, "Two-factor sign-in is already on.")
    if not check_password(body.password, user["password_hash"]):
        raise HTTPException(401, "Wrong password.")
    if not vault.enabled():
        raise HTTPException(409, "This server has no encryption key, so it cannot store a second factor.")
    secret = new_totp_secret()
    codes = [secrets.token_hex(5) for _ in range(8)]
    db.run("update users set totp_pending = %s, backup_codes = %s where id = %s",
           vault.protect("totp", user["id"], secret), [digest(c) for c in codes], user["id"])
    uri = totp_uri(secret, user["email"])
    return {"uri": uri, "qr": segno.make(uri).svg_data_uri(scale=5, border=2, light="#fff"), "backup_codes": codes}


@router.post("/2fa/enable")
def enable_second_factor(body: Code, user=Depends(current_user)):
    limit(f"2fa:{user['id']}", 6, 300)
    step = user["totp_pending"] and totp_counter(totp(user, "totp_pending"), body.code.strip())
    if not step:
        raise HTTPException(401, "That code did not work.")
    db.run("update users set totp_secret = totp_pending, totp_pending = null, totp_counter = %s where id = %s",
           step, user["id"])
    for member in memberships(user["id"]):
        audit(member["org_id"], user["email"], "auth.two_factor_on", user["email"])
    return {"ok": True}


@router.post("/step-up")
def step_up(body: StepUp, request: Request, user=Depends(current_user)):
    """Prove it is still you before a sensitive change."""
    limit(f"stepup:{user['id']}", 8, 300)
    if user["totp_secret"]:
        step = totp_counter(totp(user, "totp_secret"), body.value.strip(), user["totp_counter"])
        ok = bool(step) and db.run("update users set totp_counter = %s where id = %s and totp_counter < %s",
                                   step, user["id"], step)
    else:
        ok = check_password(body.value, user["password_hash"])
    if not ok:
        raise HTTPException(403, "That did not work.")
    db.run("update session set auth_at = now(), mfa = mfa or %s where token_hash = %s",
           bool(user["totp_secret"]), digest(request.cookies[COOKIE]))
    return {"ok": True}


class NewPassword(BaseModel):
    current: str = Field(max_length=200)
    password: str = Field(min_length=12, max_length=200)


@router.post("/password")
def change_password(body: NewPassword, request: Request, user=Depends(current_user)):
    """A new password ends every other sign-in of this account."""
    limit(f"password:{user['id']}", 6, 300)
    if not check_password(body.current, user["password_hash"]):
        security_log.event("password_change_failed", email=user["email"], address=address_of(request))
        raise HTTPException(401, "Your current password is wrong.")
    if body.password == body.current:
        raise HTTPException(422, "Choose a password you are not using now.")
    db.run("update users set password_hash = %s where id = %s", hash_password(body.password), user["id"])
    db.run("delete from session where user_id = %s and token_hash <> %s", user["id"], digest(request.cookies[COOKIE]))
    security_log.event("password_changed", email=user["email"], address=address_of(request))
    for member in memberships(user["id"]):
        with db.for_org(member["org_id"]):
            audit(member["org_id"], user["email"], "auth.password_changed", user["email"])
    return {"ok": True}


@router.post("/2fa/backup-codes")
def new_backup_codes(body: Password, request: Request, user=Depends(current_user)):
    """Replace the backup codes; the old ones stop working."""
    limit(f"2fa-setup:{user['id']}", 6, 300)
    if not user["totp_secret"]:
        raise HTTPException(409, "Two-factor sign-in is not on.")
    if not check_password(body.password, user["password_hash"]):
        raise HTTPException(401, "Wrong password.")
    codes = [secrets.token_hex(5) for _ in range(8)]
    db.run("update users set backup_codes = %s where id = %s", [digest(c) for c in codes], user["id"])
    security_log.event("backup_codes_replaced", email=user["email"], address=address_of(request))
    for member in memberships(user["id"]):
        with db.for_org(member["org_id"]):
            audit(member["org_id"], user["email"], "auth.backup_codes_replaced", user["email"])
    return {"backup_codes": codes}
