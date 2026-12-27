"""Who is calling: session cookie, organization, role."""

from datetime import datetime, timedelta, timezone

from fastapi import Depends, HTTPException, Request, Response

from . import db
from .config import SECURE_COOKIES
from .security import digest, secrets

COOKIE = "bw_session"


def start_session(response: Response, user_id, mfa_pending=False):
    token = secrets.token_urlsafe(32)
    life = timedelta(minutes=10) if mfa_pending else timedelta(days=7)
    db.run("delete from session where expires_at < now()")
    db.run("insert into session (token_hash, user_id, mfa_pending, expires_at) values (%s, %s, %s, %s)",
           digest(token), user_id, mfa_pending, datetime.now(timezone.utc) + life)
    response.set_cookie(COOKIE, token, max_age=int(life.total_seconds()), httponly=True,
                        samesite="lax", secure=SECURE_COOKIES, path="/")


def session_user(request: Request, mfa_pending=False):
    token = request.cookies.get(COOKIE)
    user = token and db.one(
        "select u.*, s.org_id as active_org from session s join users u on u.id = s.user_id "
        "where s.token_hash = %s and s.mfa_pending = %s and s.expires_at > now()", digest(token), mfa_pending)
    if not user:
        raise HTTPException(401, "Sign in first.")
    return user


def current_user(request: Request):
    return session_user(request)


def memberships(user_id):
    return db.all_rows("select m.org_id, m.role, o.name as org_name from member m join org o on o.id = m.org_id "
                       "where m.user_id = %s order by m.created_at desc", user_id)


def membership(user):
    """The chosen organization while still a member of it, otherwise the newest one."""
    mine = memberships(user["id"])
    return next((m for m in mine if m["org_id"] == user.get("active_org")), mine[0] if mine else None)


def switch_org(request: Request, org_id):
    db.run("update session set org_id = %s where token_hash = %s", org_id, digest(request.cookies[COOKIE]))


def tenant(user=Depends(current_user)):
    """The signed-in user and organization. Every data query must filter on org_id."""
    member = membership(user)
    if not member:
        raise HTTPException(409, "Create or join an organization first.")
    return {**member, "user": user, "is_admin": member["role"] in ("owner", "admin")}


def admin(t=Depends(tenant)):
    if not t["is_admin"]:
        raise HTTPException(403, "Only owners and admins can do this.")
    return t
