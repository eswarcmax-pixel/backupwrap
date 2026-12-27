"""Organizations, team, invitations, alerts and plans."""

from datetime import datetime, timedelta, timezone
from typing import Literal
from urllib.parse import urlparse

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field

from .. import db, vault
from ..alerts import post_webhook, valid_webhook
from ..audit import audit
from ..config import APP_URL, OPEN_SIGNUP
from ..deps import admin, current_user, switch_org, tenant
from ..security import limit, new_id, secrets
from ..iam.permissions import ADMIN
from .auth import EMAIL
from .iam import may_grant, revoke_access

router = APIRouter(prefix="/api")


class Org(BaseModel):
    name: str = Field(min_length=1, max_length=80)


class Invite(BaseModel):
    email: str = Field(pattern=EMAIL, max_length=200)
    role: Literal["admin", "member", "none"]


class Alerts(BaseModel):
    url: str = Field(max_length=500)
    on_failed: bool = True
    on_warning: bool = False
    test: bool = False


@router.post("/org")
def create_org(body: Org, request: Request, user=Depends(current_user)):
    limit(f"org:{user['id']}", 10, 3600)
    if not body.name.strip():
        raise HTTPException(422, "Give the organization a name.")
    org_id = new_id()
    with db.transaction() as conn:
        conn.execute("select pg_advisory_xact_lock(724002)")
        if not (OPEN_SIGNUP or not conn.execute("select 1 from org limit 1").fetchone() or conn.execute(
                "select 1 from member where user_id = %s and role = 'owner'", (user["id"],)).fetchone()):
            raise HTTPException(403, "Only an owner can create another organization.")
        conn.execute("insert into org (id, name) values (%s, %s)", (org_id, body.name.strip()))
        conn.execute("insert into member (id, org_id, user_id, role) values (%s, %s, %s, 'owner')",
                     (new_id(), org_id, user["id"]))
    switch_org(request, org_id)
    return {"ok": True}


@router.get("/team")
def team(t=Depends(tenant)):
    members = db.all_rows(
        "select m.id, m.role, u.name, u.email, u.totp_secret is not null as two_factor "
        "from member m join users u on u.id = m.user_id where m.org_id = %s order by m.created_at", t["org_id"])
    for m in members:
        m["removable"] = t["principal"].can("users.manage") and m["role"] != "owner" and m["email"] != t["user"]["email"]
    return {"members": members}


@router.post("/team/invitations")
def invite(body: Invite, t=Depends(admin)):
    if body.role == "admin":  # nobody invites someone with more than they hold
        may_grant(t, ADMIN, "admin")
    token = secrets.token_urlsafe(24)
    db.run("delete from invitation where org_id = %s and email = %s", t["org_id"], body.email.lower())
    db.run("insert into invitation values (%s, %s, %s, %s, %s)", token, t["org_id"], body.email.lower(),
           body.role, datetime.now(timezone.utc) + timedelta(days=7))
    audit(t["org_id"], t["user"]["email"], "team.invite", body.email.lower(), detail=body.role)
    return {"link": f"{APP_URL}/accept?id={token}"}


@router.post("/team/invitations/{token}/accept")
def accept(token: str, request: Request, user=Depends(current_user)):
    with db.transaction() as conn:
        # Deleting first makes the invitation single-use.
        found = conn.execute("delete from invitation where id = %s and email = %s and expires_at > now() "
                             "returning org_id, role", (token, user["email"])).fetchone()
        if not found:
            raise HTTPException(403, "This invitation is invalid, expired or for another email address.")
        conn.execute("insert into member (id, org_id, user_id, role) values (%s, %s, %s, %s) "
                     "on conflict (org_id, user_id) do nothing", (new_id(), found["org_id"], user["id"], found["role"]))
    audit(found["org_id"], user["email"], "team.join", user["email"], detail=found["role"])
    switch_org(request, found["org_id"])
    return {"ok": True}


@router.delete("/team/members/{member_id}")
def remove_member(member_id: str, t=Depends(admin)):
    row = db.one("select m.user_id, u.email from member m join users u on u.id = m.user_id where m.id = %s "
                 "and m.org_id = %s and m.role <> 'owner' and m.user_id <> %s", member_id, t["org_id"], t["user"]["id"])
    if not row:
        raise HTTPException(404, "That member cannot be removed.")
    revoke_access(t["org_id"], row["user_id"], row["email"], "The requester was removed.")
    db.run("delete from role_assignment where org_id = %s and principal_type = 'user' and principal_id = %s",
           t["org_id"], member_id)
    db.run("delete from member where id = %s", member_id)
    audit(t["org_id"], t["user"]["email"], "team.remove", row["email"])
    return {"ok": True}


@router.get("/alerts")
def get_alerts(t=Depends(admin)):
    row = db.one("select webhook_url, on_failed, on_warning from alert_setting where org_id = %s", t["org_id"])
    if not row:
        return {"webhook_url": "", "on_failed": True, "on_warning": False}
    # The address is a secret: enough of it is shown to recognise it, never enough to use it.
    return {**row, "webhook_url": mask(vault.reveal("webhook", t["org_id"], row["webhook_url"]))}


def mask(url):
    return f"https://{urlparse(url).hostname}/…{url[-4:]}" if url else "https://unreadable/…enter it again"


@router.put("/alerts")
def save_alerts(body: Alerts, t=Depends(admin)):
    url = body.url.strip()
    kept = db.one("select webhook_url from alert_setting where org_id = %s", t["org_id"])
    if kept and "…" in url:  # the masked form came back unchanged
        url = vault.reveal("webhook", t["org_id"], kept["webhook_url"]) or ""
    if not url:
        db.run("delete from alert_setting where org_id = %s", t["org_id"])
        audit(t["org_id"], t["user"]["email"], "alerts.off")
        return {"message": "Alerts turned off."}
    if not valid_webhook(url):
        raise HTTPException(422, "Use an https Slack or Microsoft Teams webhook URL.")
    if not vault.enabled():
        raise HTTPException(409, "This server has no encryption key, so it cannot store a webhook address.")
    db.run("insert into alert_setting values (%s, %s, %s, %s) on conflict (org_id) do update set "
           "webhook_url = excluded.webhook_url, on_failed = excluded.on_failed, on_warning = excluded.on_warning",
           t["org_id"], vault.protect("webhook", t["org_id"], url), body.on_failed, body.on_warning)
    audit(t["org_id"], t["user"]["email"], "alerts.save")  # the webhook address is a secret
    if not body.test:
        return {"message": "Saved."}
    sent = post_webhook(url, "Test alert from BackupWrap")
    return {"message": "Saved. Test sent." if sent else "Saved, but the test failed."}
