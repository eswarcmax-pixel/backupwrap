"""Who is calling, which organization, and whether they may do this. Every signed-in route goes through here."""

from datetime import datetime, timedelta, timezone

from fastapi import HTTPException, Request, Response
from starlette.concurrency import run_in_threadpool

from . import db
from .audit import audit
from .config import SECURE_COOKIES, IDLE_MINUTES
from .iam import access
from .iam.routes import ROUTES
from .security import digest, limit, secrets

COOKIE = "bw_session"
SERVICE_PREFIX = "bwsa_"


def client_ip(request):
    return request.client.host if request.client else ""


def start_session(response: Response, user_id, mfa_pending=False, request=None, mfa=False):
    token = secrets.token_urlsafe(32)
    life = timedelta(minutes=10) if mfa_pending else timedelta(days=7)
    db.run("delete from session where expires_at < now()")
    db.run("insert into session (token_hash, user_id, mfa_pending, expires_at, mfa, ip, agent) "
           "values (%s, %s, %s, %s, %s, %s, %s)", digest(token), user_id, mfa_pending,
           datetime.now(timezone.utc) + life, mfa, client_ip(request) if request else "",
           request.headers.get("user-agent", "")[:200] if request else "")
    response.set_cookie(COOKIE, token, max_age=int(life.total_seconds()), httponly=True,
                        samesite="lax", secure=SECURE_COOKIES, path="/")


def session_user(request: Request, mfa_pending=False):
    token = request.cookies.get(COOKIE)
    user = token and db.one(
        "select u.*, s.org_id as active_org, s.id as session_id, s.mfa as session_mfa, s.auth_at, "
        "s.created_at as session_started from session s join users u on u.id = s.user_id "
        "where s.token_hash = %s and s.mfa_pending = %s and s.expires_at > now() "
        "and s.last_seen > now() - make_interval(mins => %s)", digest(token), mfa_pending, IDLE_MINUTES)
    if not user:
        raise HTTPException(401, "Sign in first.")
    db.run("update session set last_seen = now() where token_hash = %s and last_seen < now() - interval '1 minute'",
           digest(token))
    return user


def current_user(request: Request):
    return session_user(request)


def memberships(user_id):
    with db.system():  # a person's own memberships, across organizations
        return db.all_rows("select m.org_id, m.role, o.name as org_name from member m join org o on o.id = m.org_id "
                           "where m.user_id = %s and m.status = 'active' order by m.created_at desc", user_id)


def membership(user):
    """The chosen organization while still a member of it, otherwise the newest one."""
    mine = memberships(user["id"])
    return next((m for m in mine if m["org_id"] == user.get("active_org")), mine[0] if mine else None)


def switch_org(request: Request, org_id):
    db.run("update session set org_id = %s where token_hash = %s", org_id, digest(request.cookies[COOKIE]))


def _service(request, token):
    row = db.one("select a.*, o.name as org_name from service_account a join org o on o.id = a.org_id "
                 "where a.token_hash = %s and a.revoked_at is null and (a.expires_at is null or a.expires_at > now())",
                 digest(token))
    if not row:
        raise HTTPException(401, "That credential is not valid.")
    limit(f"service:{row['id']}", 120, 60)
    db.run("update service_account set last_used = now(), last_ip = %s where id = %s", client_ip(request), row["id"])
    return {"org_id": row["org_id"], "org_name": row["org_name"], "role": "service", "kind": "service",
            "user": {"id": row["id"], "email": f"service:{row['name']}", "name": row["name"]}}


def _person(request):
    user = session_user(request)
    member = membership(user)
    if not member:
        raise HTTPException(409, "Create or join an organization first.")
    settings = db.one("select * from org_security where org_id = %s", member["org_id"])
    if settings:
        if user["session_started"] < datetime.now(timezone.utc) - timedelta(hours=settings["session_hours"]):
            db.run("delete from session where id = %s", user["session_id"])
            raise HTTPException(401, "Your session has expired. Sign in again.")
        if settings["require_mfa"] and not user["totp_secret"]:
            raise HTTPException(403, "This organization requires two-factor sign-in. Turn it on under Settings.")
    return {**member, "kind": "user", "user": user}


def _authorize(request):
    header = request.headers.get("authorization", "")
    token = header.removeprefix("Bearer ")
    with db.system():  # which organization this is comes from the token or the session
        t = _service(request, token) if header.startswith("Bearer " + SERVICE_PREFIX) else _person(request)
    with db.for_org(t["org_id"]):
        return _decide(request, t)


def _decide(request, t):
    method = "GET" if request.method == "HEAD" else request.method
    rule = ROUTES.get((method, request.scope["route"].path))
    if rule is None:  # default deny: a route nobody classified is a route nobody may call
        raise HTTPException(403, "Not permitted.")
    permission, whole = rule
    alternatives = permission if isinstance(permission, tuple) else None
    context = {"context.network": client_ip(request)}
    if t["kind"] == "user":
        context["context.mfa"] = bool(t["user"]["session_mfa"])
        context["context.auth_age_minutes"] = (datetime.now(timezone.utc) - t["user"]["auth_at"]).total_seconds() / 60
    else:
        context["context.mfa"] = False
    principal = access.Principal(t["org_id"], t["kind"], t["user"]["id"], context)
    t.update(principal=principal, context=context, permission=permission)
    t["is_admin"] = bool(principal.org_wide() & {"users.manage", "agents.manage"})
    limits = None
    if alternatives:
        permission = next((p for p in alternatives if principal.can(p)), alternatives[0])
        t["permission"] = permission
    if permission is None:
        if t["kind"] == "service":
            raise HTTPException(403, "Service accounts cannot use this.")
    else:
        decision = principal.decide(permission)
        allowed = decision["allowed"] if whole else access.reaches(principal, permission)
        if allowed and not whole:
            limits = access.visible(principal, permission)
        if not allowed:
            if method != "GET" or permission.split(".")[0] in ("audit", "access", "users", "service_accounts"):
                audit(t["org_id"], t["user"]["email"], "access.denied", request.url.path, "denied",
                      f"{permission}: {decision['reason']}")
            raise HTTPException(403, "You do not have permission for this." if not decision["matched"]
                                else decision["reason"])
    return t, limits


async def tenant(request: Request):
    """The signed-in principal and organization. Every data query must filter on org_id; restrictions within
    the organization are applied to the database session here."""
    t, limits = await run_in_threadpool(_authorize, request)
    db.scope.set(limits)  # set in the request's own context, which the route handler inherits
    db.organization.set(t["org_id"])
    return t


# Kept as a second name: routes that used it are classified in iam/routes.py like all others.
admin = tenant
