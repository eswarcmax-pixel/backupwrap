"""The protocol spoken by backupwrap.agent, and management of agents."""

import json
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel, Field

from .. import db
from ..alerts import send_alerts
from ..config import APP_URL
from ..deps import admin, tenant
from ..security import digest, limit, new_id, secrets

router = APIRouter(prefix="/api")

STATES = ("failed", "warning", "unknown", "running", "success", "idle", "disabled")
ACTIONS = ("start", "stop", "retry")
SOURCES = ("veeam", "commvault")
MAX_BODY = 4_000_000


def text(value, size=500):
    return value[:size] if isinstance(value, str) else ""


def when(value):
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except (AttributeError, ValueError):
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)


def as_list(value, size):
    return [v for v in value[:size] if isinstance(v, dict)] if isinstance(value, list) else []


class Pair(BaseModel):
    code: str = Field(max_length=100)
    name: str = Field(default="", max_length=200)


@router.post("/agent/pair")
def pair(body: Pair, request: Request):
    limit(f"pair:{request.client.host if request.client else '?'}", 30, 300)
    # Deleting first makes the code single-use even if two agents race.
    row = db.one("delete from pairing_code where code_hash = %s and expires_at > now() returning org_id",
                 digest(body.code))
    if not row:
        raise HTTPException(403, "invalid or expired pairing code")
    agent_id, token = new_id(), secrets.token_urlsafe(32)
    db.run("insert into agent (id, org_id, name, token_hash) values (%s, %s, %s, %s)",
           agent_id, row["org_id"], body.name.strip()[:80] or "agent", digest(token))
    return {"agentId": agent_id, "token": token}


def expire_actions(org_id):
    db.run("update action_request set status = 'expired', detail = 'The agent did not pick this up in time.' "
           "where org_id = %s and status = 'queued' and expires_at < now()", org_id)
    db.run("update action_request set status = 'unknown', detail = 'No result received. Check the backup server.' "
           "where org_id = %s and status = 'sent' and expires_at < now()", org_id)


def identity(source, job_id, name):
    """What makes it the same job between syncs. Commvault reports runs, each with a new id, so use the name."""
    return name if source == "commvault" else job_id


def store_source(agent, source, incoming):
    """Replace one product's jobs and record what changed. Returns new states for alerting."""
    rows = {}
    for job in incoming:
        job_id = text(job.get("id"), 200)
        if job.get("source") != source or job.get("state") not in STATES or not job_id:
            continue
        actions = job.get("actions") if isinstance(job.get("actions"), list) else []
        rows[job_id] = (agent["id"], agent["org_id"], source, job_id, text(job.get("name"), 300),
                        text(job.get("type"), 80), job["state"], text(job.get("raw_status"), 200),
                        when(job.get("last_run")), [a for a in ACTIONS if a in actions])
    changes = []
    with db.transaction() as conn:
        # Locking the agent row keeps two syncs from the same agent from interleaving.
        conn.execute("select 1 from agent where id = %s for update", (agent["id"],))
        known = {identity(source, r["job_id"], r["name"]): r for r in conn.execute(
            "select job_id, name, state, last_run from job where agent_id = %s and source = %s",
            (agent["id"], source))}
        conn.execute("delete from job where agent_id = %s and source = %s", (agent["id"], source))
        for job_id, row in rows.items():
            conn.execute("insert into job values (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)", row)
            name, state, last_run = row[4], row[6], row[8]
            before = known.get(identity(source, job_id, name))
            if before and before["state"] == state and before["last_run"] == last_run:
                continue
            conn.execute("insert into job_event (org_id, agent_id, source, job_id, name, state, last_run) "
                         "values (%s, %s, %s, %s, %s, %s, %s)",
                         (agent["org_id"], agent["id"], source, job_id, name, state, last_run))
            if not before or before["state"] != state:
                changes.append({"name": name, "source": source, "state": state})
    return changes


def sync(token, body):
    agent = db.one("select * from agent where token_hash = %s", digest(token))
    if not agent:
        return None
    allowed = body.get("actions_allowed") is True
    db.run("update agent set last_seen = now(), actions_allowed = %s where id = %s", allowed, agent["id"])
    for result in as_list(body.get("results"), 100):
        db.run("update action_request set status = %s, detail = %s where id = %s and agent_id = %s "
               "and status in ('sent', 'unknown')", "done" if result.get("ok") is True else "failed",
               text(result.get("detail")), text(result.get("id"), 64), agent["id"])
    changes, incoming = [], as_list(body.get("jobs"), 5000)
    sources = body.get("sources") if isinstance(body.get("sources"), dict) else {}
    for source in SOURCES:
        status = sources.get(source)
        if not isinstance(status, dict):
            continue
        ok = status.get("ok") is True
        db.run("insert into source_status values (%s, %s, %s, %s) on conflict (agent_id, source) "
               "do update set ok = excluded.ok, error = excluded.error",
               agent["id"], source, ok, None if ok else text(status.get("error")))
        if ok:  # otherwise keep the last known jobs; the dashboard shows the error
            changes += store_source(agent, source, incoming)
    send_alerts(agent["org_id"], agent["name"], changes)
    expire_actions(agent["org_id"])
    if not allowed:
        return {"actions": []}
    # Marking as sent in one statement means each action is handed out only once.
    due = db.all_rows("update action_request set status = 'sent' where agent_id = %s and status = 'queued' "
                      "and expires_at > now() returning id, source, job_id, action", agent["id"])
    return {"actions": due}


@router.post("/agent/sync")
async def agent_sync(request: Request):
    token = request.headers.get("authorization", "").removeprefix("Bearer ")
    if not token:
        raise HTTPException(401, "unauthorized")
    raw = bytearray()
    async for chunk in request.stream():
        raw += chunk
        if len(raw) > MAX_BODY:
            raise HTTPException(413, "too large")
    try:
        body = json.loads(bytes(raw))
        if not isinstance(body, dict):
            raise ValueError
    except ValueError:
        raise HTTPException(400, "bad request") from None
    reply = await run_in_threadpool(sync, token, body)
    if reply is None:
        raise HTTPException(401, "unauthorized")
    return reply


@router.get("/agents")
def agents(t=Depends(tenant)):
    rows = db.all_rows("select id, name, actions_allowed, last_seen from agent where org_id = %s "
                       "order by created_at", t["org_id"])
    now = datetime.now(timezone.utc)
    for row in rows:
        row["online"] = bool(row["last_seen"]) and now - row["last_seen"] < timedelta(minutes=3)
    return {"agents": rows}


@router.post("/agents/pairing-code")
def pairing_code(t=Depends(admin)):
    code = secrets.token_hex(10)
    db.run("insert into pairing_code values (%s, %s, now() + interval '15 minutes')", digest(code), t["org_id"])
    return {"code": code, "url": APP_URL}


@router.delete("/agents/{agent_id}")
def remove_agent(agent_id: str, t=Depends(admin)):
    if not db.run("delete from agent where id = %s and org_id = %s", agent_id, t["org_id"]):
        raise HTTPException(404, "Agent not found.")
    return {"ok": True}
