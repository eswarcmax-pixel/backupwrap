"""The protocol spoken by backupwrap.agent, and management of agents."""

import json
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from psycopg.types.json import Jsonb
from pydantic import BaseModel, Field

from backupwrap import component_ops

from .. import db
from ..alerts import send_alerts
from ..audit import audit
from ..terms import REGISTRY
from ..iam import access
from ..config import APP_URL, HISTORY_DAYS
from ..connections import CREDENTIAL_STATES, for_agent, log_sync, store_test
from ..deps import admin, tenant
from ..incidents import evaluate
from ..inventory import store as store_inventory
from ..operations import expire, move, reconcile
from ..protection import evaluate as classify_assets
from ..protection import store as store_protection
from ..security import digest, limit, new_id, secrets, address_of

router = APIRouter(prefix="/api")

STATES = ("failed", "warning", "unknown", "running", "success", "idle", "disabled")
ACTIONS = ("start", "stop", "retry", "enable", "disable", "full", "suspend", "resume", "clone")  # "create" is never offered on a job
SOURCES = ("veeam", "commvault")
MAX_BODY = 128_000_000  # a large server's whole inventory; read only for a known agent
MAX_JOBS = 200_000  # a server's jobs replace what is stored, so none may be dropped on the way


def vendor_fields(value):
    """Only fields the terminology registry knows, so each can be shown under its own name."""
    if not isinstance(value, dict):
        return {}
    return {k: text(v, 200) for k, v in value.items() if k in REGISTRY["entities"] and v}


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
    limit(f"pair:{address_of(request)}", 30, 300)
    # Deleting first makes the code single-use even if two agents race.
    row = db.one("delete from pairing_code where code_hash = %s and expires_at > now() returning org_id",
                 digest(body.code))
    if not row:
        raise HTTPException(403, "invalid or expired pairing code")
    agent_id, token = new_id(), secrets.token_urlsafe(32)
    db.run("insert into agent (id, org_id, name, token_hash) values (%s, %s, %s, %s)",
           agent_id, row["org_id"], body.name.strip()[:80] or "agent", digest(token))
    audit(row["org_id"], "agent", "agent.paired", body.name.strip()[:80])
    return {"agentId": agent_id, "token": token}


def stable_ids(conn, agent_id, source, rows):
    """Earlier releases numbered a Commvault job after its latest run. Move its history to the subclient id."""
    if source != "commvault":
        return
    known = {r["job_id"] for r in conn.execute("select job_id from job where agent_id = %s and source = %s",
                                               (agent_id, source))}
    for job_id, name in rows:
        if job_id.startswith("cv:") and job_id not in known:
            conn.execute("update job_event set job_id = %s where agent_id = %s and source = %s and name = %s "
                         "and job_id !~ '^cv:'", (job_id, agent_id, source, name))


def number(value):
    return max(0, min(int(value), 100)) if isinstance(value, (int, float)) and not isinstance(value, bool) else None


def store_runs(conn, agent, source, job_id, runs):
    for run in as_list(runs, 50):
        run_id = text(run.get("run_id"), 100)
        if not run_id:
            continue
        state = run.get("state") if run.get("state") in STATES else "unknown"
        logs = [{k: text(v, 1000) for k, v in line.items()} for line in as_list(run.get("logs"), 100)]
        items = [{k: text(v, 1000) for k, v in line.items()} for line in as_list(run.get("items"), 200)]
        conn.execute(
            "insert into execution (agent_id, org_id, source, job_id, run_id, state, raw_status, started, ended, "
            "progress, message, logs, items) values (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s) "
            "on conflict (agent_id, source, job_id, run_id) do update set state = excluded.state, "
            "raw_status = excluded.raw_status, ended = excluded.ended, progress = excluded.progress, "
            "message = excluded.message, updated_at = now(), "
            # Logs are only read for runs that need attention, so an empty list must not erase them.
            "logs = case when excluded.logs = '[]' then execution.logs else excluded.logs end, "
            "items = case when excluded.items = '[]' then execution.items else excluded.items end",
            (agent["id"], agent["org_id"], source, job_id, run_id, state, text(run.get("raw_status"), 200),
             when(run.get("started")), when(run.get("ended")), number(run.get("progress")),
             text(run.get("message"), 1000) or None, Jsonb(logs), Jsonb(items)))


def store_source(agent, source, incoming):
    """Replace one product's jobs and record what changed. Returns new states for alerting."""
    rows = {}
    for job in incoming:
        job_id = text(job.get("id"), 200)
        if job.get("source") != source or job.get("state") not in STATES or not job_id:
            continue
        actions = job.get("actions") if isinstance(job.get("actions"), list) else []
        workload = job.get("workload") if isinstance(job.get("workload"), dict) else {}
        rows[job_id] = {
            "name": text(job.get("name"), 300), "type": text(job.get("type"), 80), "state": job["state"],
            "raw_status": text(job.get("raw_status"), 200), "last_run": when(job.get("last_run")),
            "next_run": when(job.get("next_run")), "actions": [a for a in ACTIONS if a in actions],
            "run_id": text(job.get("run_id"), 100) or None, "progress": number(job.get("progress")),
            "message": text(job.get("message"), 1000) or None,
            "workload_id": text(workload.get("id"), 200) or None, "workload": text(workload.get("name"), 300),
            "repository_id": text(job.get("repository_id"), 100) or None, "runs": job.get("runs"),
            "native": vendor_fields(job.get("native"))}
    changes = []
    with db.transaction() as conn:
        # Locking the agent row keeps two syncs from the same agent from interleaving.
        conn.execute("select 1 from agent where id = %s for update", (agent["id"],))
        stable_ids(conn, agent["id"], source, [(job_id, row["name"]) for job_id, row in rows.items()])
        known = {r["job_id"]: r for r in conn.execute(
            "select job_id, state, last_run from job where agent_id = %s and source = %s", (agent["id"], source))}
        conn.execute("delete from job where agent_id = %s and source = %s", (agent["id"], source))
        for job_id, row in rows.items():
            conn.execute(
                "insert into job (agent_id, org_id, source, job_id, name, type, state, raw_status, last_run, actions, "
                "next_run, run_id, progress, message, workload_id, repository_id, native, synced_at) "
                "values (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, now())",
                (agent["id"], agent["org_id"], source, job_id, row["name"], row["type"], row["state"],
                 row["raw_status"], row["last_run"], row["actions"], row["next_run"], row["run_id"],
                 row["progress"], row["message"], row["workload_id"], row["repository_id"], Jsonb(row["native"])))
            if row["workload_id"]:
                conn.execute("insert into workload (agent_id, org_id, source, workload_id, name) "
                             "values (%s, %s, %s, %s, %s) on conflict (agent_id, source, workload_id) do update "
                             "set name = excluded.name, last_seen = now()",
                             (agent["id"], agent["org_id"], source, row["workload_id"], row["workload"]))
            store_runs(conn, agent, source, job_id, row["runs"])
            before = known.get(job_id)
            if before and before["state"] == row["state"] and before["last_run"] == row["last_run"]:
                continue
            conn.execute("insert into job_event (org_id, agent_id, source, job_id, name, state, last_run) "
                         "values (%s, %s, %s, %s, %s, %s, %s)", (agent["org_id"], agent["id"], source, job_id,
                                                                 row["name"], row["state"], row["last_run"]))
            if not before or before["state"] != row["state"]:
                changes.append({"name": row["name"], "source": source, "state": row["state"]})
        conn.execute("delete from execution where agent_id = %s and updated_at < now() - make_interval(days => %s)",
                     (agent["id"], HISTORY_DAYS))
        reconcile(conn, agent["id"], source)
    return changes


def store_server(agent, source, status, ok):
    capabilities = status.get("capabilities") if isinstance(status.get("capabilities"), dict) else {}
    capabilities = {text(k, 40): {kk: text(vv, 300) for kk, vv in v.items()}
                    for k, v in list(capabilities.items())[:40] if isinstance(v, dict)}
    found = status.get("certificate")
    certificate = Jsonb({k: text(found.get(k), 200) for k in ("subject", "issuer", "expires")}) \
        if isinstance(found, dict) else None
    db.run("insert into server (agent_id, org_id, source, ok, error, error_kind, api_version, capabilities, "
           "last_attempt, last_success, simulator, certificate) "
           "values (%s, %s, %s, %s, %s, %s, %s, %s, now(), case when %s then now() end, %s, %s) "
           "on conflict (agent_id, source) do update set ok = excluded.ok, error = excluded.error, "
           "error_kind = excluded.error_kind, last_attempt = now(), "
           "api_version = coalesce(excluded.api_version, server.api_version), "
           "capabilities = case when excluded.capabilities = '{}' then server.capabilities else excluded.capabilities end, "
           "last_success = coalesce(excluded.last_success, server.last_success), "
           # A failed read gets no answer to tell from, so the last known value stays.
           "simulator = case when excluded.ok then excluded.simulator else server.simulator end, "
           # A failure to connect presents nothing, so the last certificate seen is kept.
           "certificate = coalesce(excluded.certificate, server.certificate)",
           agent["id"], agent["org_id"], source, ok, None if ok else text(status.get("error")),
           None if ok else text(status.get("error_kind"), 40) or "error", text(status.get("api_version"), 20) or None,
           Jsonb(capabilities), ok, status.get("simulator") is True, certificate)


def ingest(target, sources, jobs, inventory):
    """Store what was read from the servers whose data lives under `target`. Returns new job states."""
    changes = []
    for source in SOURCES:
        status = sources.get(source)
        if not isinstance(status, dict):
            continue
        ok = status.get("ok") is True
        store_server(target, source, status, ok)
        if ok:  # otherwise keep the last known jobs; they are shown as stale
            changes += store_source(target, source, jobs)
    for source in SOURCES:
        if isinstance(inventory.get(source), dict):
            with db.transaction() as conn:
                conn.execute("select 1 from agent where id = %s for update", (target["id"],))
                store_inventory(conn, target, source, inventory[source])
                store_protection(conn, target, source, inventory[source].get("protection"))
    return changes


def ingest_connection(agent, allowed, report):
    """One app-managed connection's report. Only this agent's connections are accepted."""
    row = db.one("select * from connection where id = %s and agent_id = %s", text(report.get("id"), 64), agent["id"])
    if not row:
        return []
    credential = report.get("credential") if report.get("credential") in CREDENTIAL_STATES else "missing"
    simulator = report.get("simulator") is True if "simulator" in report else row["simulator"]
    db.run("update connection set credential = %s, simulator = %s where id = %s", credential, simulator, row["id"])
    if isinstance(report.get("test"), list):
        store_test(row["id"], report["test"])
    status = report.get("status")
    if row["paused"] or not isinstance(status, dict):
        return []
    ok = status.get("ok") is True
    log_sync(row["id"], ok, "" if ok else text(status.get("error"), 300))
    inventory = report.get("inventory") if isinstance(report.get("inventory"), dict) else None
    target = {"id": row["data_agent_id"], "org_id": agent["org_id"]}
    jobs = as_list(report.get("jobs"), MAX_JOBS)
    return ingest(target, {row["vendor"]: status}, jobs, {row["vendor"]: inventory} if inventory else {})


def permission_for(action):
    return component_ops.PERMISSION.get(action) or f"jobs.{action}"


def still_allowed(org_id, request):
    """Permission is checked again at the moment a queued operation is about to leave."""
    if not request["requester_id"]:  # queued before requester ids were recorded
        return True
    principal = access.Principal(org_id, request["requester_type"], request["requester_id"],
                                 request["requester_context"])
    resource = access.resource_for(org_id, request["agent_id"], request["source"])
    decision = principal.decide(permission_for(request["action"]), resource)
    return decision["allowed"] and (not decision["approvals"] or bool(request["approved_by"]))


def claim_actions(org_id, where, params, detail):
    """Mark due operations as dispatched, once, and return those still permitted."""
    with db.transaction() as conn:
        due = move(conn, f"{where} and status = 'queued' and expires_at > now()", params, "dispatched", detail)
    permitted = []
    for row in due:
        if still_allowed(org_id, row):
            permitted.append(row)
            continue
        with db.transaction() as conn:
            move(conn, "id = %s", (row["id"],), "failed", "No longer permitted when it was due to be sent.")
        audit(org_id, row["requested_by"], "access.denied", row["job_name"], "denied", f"{permission_for(row['action'])} at dispatch")
    return permitted


def sync(token, body):
    agent = db.one("select * from agent where token_hash = %s", digest(token))
    if not agent:
        return None
    with db.for_org(agent["org_id"]):
        return _sync(agent, body)


def _sync(agent, body):
    allowed = body.get("actions_allowed") is True
    db.run("update agent set last_seen = now(), actions_allowed = %s where id = %s", allowed, agent["id"])
    db.run("update agent a set last_seen = now(), actions_allowed = %s and c.access_mode = 'operations' "
           "from connection c where c.data_agent_id = a.id and a.parent_id = %s", allowed, agent["id"])
    mine = "agent_id in (select id from agent where id = %s or parent_id = %s)"
    for result in as_list(body.get("results"), 100):
        ok, detail = result.get("ok") is True, text(result.get("detail"))
        with db.transaction() as conn:
            rows = move(conn, f"id = %s and {mine} and status in ('dispatched', 'unknown')",
                        (text(result.get("id"), 64), agent["id"], agent["id"]), "accepted" if ok else "failed", detail)
            if rows and ok and result.get("run_id"):
                conn.execute("update action_request set run_id = %s where id = %s",
                             (text(result["run_id"], 100), rows[0]["id"]))
    sources = body.get("sources") if isinstance(body.get("sources"), dict) else {}
    inventory = body.get("inventory") if isinstance(body.get("inventory"), dict) else {}
    changes = ingest(agent, sources, as_list(body.get("jobs"), MAX_JOBS), inventory)
    for report in as_list(body.get("connections"), 100):
        changes += ingest_connection(agent, allowed, report)
    send_alerts(agent["org_id"], agent["name"], changes)
    expire(agent["org_id"])
    classify_assets(agent["org_id"])
    evaluate(agent["org_id"])
    connections = for_agent(agent["id"])
    if not allowed:
        return {"actions": [], "connections": connections}
    managed = {(r["data_agent_id"], r["vendor"]): r for r in db.all_rows(
        "select id, data_agent_id, vendor, access_mode, paused, credential from connection where agent_id = %s", agent["id"])}
    # One statement marks and returns them, so each request is handed out only once.
    actions = []
    for row in claim_actions(agent["org_id"], mine, (agent["id"], agent["id"]), "Sent to the site agent."):
        connection = managed.get((row["agent_id"], row["source"]))
        if connection and connection["credential"] != "present":
            connection = None  # an adopted server still read from the agent's file
        actions.append({**{k: row[k] for k in ("id", "source", "job_id", "action")},
                        **({"payload": row["payload"]} if row["action"] in ("create", "edit", *component_ops.WITH_REQUEST) else {}),
                        **({"connection": connection["id"]} if connection else {})})
    return {"actions": actions, "connections": connections}


@router.post("/agent/sync")
async def agent_sync(request: Request):
    token = request.headers.get("authorization", "").removeprefix("Bearer ")
    if not token:
        raise HTTPException(401, "unauthorized")
    if not await run_in_threadpool(db.one, "select 1 from agent where token_hash = %s", digest(token)):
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
    rows = db.all_rows("select a.id, a.name, a.parent_id, a.direct, a.actions_allowed, a.last_seen, a.site_id, s.name as site from agent a "
                       "left join site s on s.id = a.site_id where a.org_id = %s order by a.created_at", t["org_id"])
    servers = db.all_rows("select agent_id, source, ok, error, error_kind, api_version, last_success, "
                          "last_success is null or last_success < now() - interval '5 minutes' as stale "
                          "from server where org_id = %s order by source", t["org_id"])
    now = datetime.now(timezone.utc)
    for row in rows:
        row["online"] = bool(row["last_seen"]) and now - row["last_seen"] < timedelta(minutes=3)
        row["servers"] = [server for server in servers if server["agent_id"] == row["id"]]
        row["health"] = ("offline" if not row["online"] else
                         "degraded" if any(not s["ok"] or s["stale"] for s in row["servers"]) else "online")
    sites = db.all_rows("select id, name from site where org_id = %s order by name", t["org_id"])
    return {"agents": rows, "sites": sites}


class Site(BaseModel):
    site: str = Field(default="", max_length=80)


@router.put("/agents/{agent_id}/site")
def set_site(agent_id: str, body: Site, t=Depends(admin)):
    """Put an agent in a site, creating the site if it is new. An empty name removes it."""
    agent = db.one("select name from agent where id = %s and org_id = %s and parent_id is null and not direct", agent_id, t["org_id"])
    if not agent:
        raise HTTPException(404, "Agent not found.")
    name, site_id = body.site.strip(), None
    if name:
        site_id = db.one("insert into site (id, org_id, name) values (%s, %s, %s) on conflict (org_id, name) "
                         "do update set name = excluded.name returning id", new_id(), t["org_id"], name)["id"]
    db.run("update agent set site_id = %s where id = %s", site_id, agent_id)
    audit(t["org_id"], t["user"]["email"], "agent.site", agent["name"], detail=name or "no site")
    return {"ok": True}


@router.post("/agents/pairing-code")
def pairing_code(t=Depends(admin)):
    code = secrets.token_hex(10)
    db.run("insert into pairing_code values (%s, %s, now() + interval '15 minutes')", digest(code), t["org_id"])
    audit(t["org_id"], t["user"]["email"], "agent.pairing_code")
    return {"code": code, "url": APP_URL}


@router.delete("/agents/{agent_id}")
def remove_agent(agent_id: str, t=Depends(admin)):
    row = db.one("delete from agent where id = %s and org_id = %s and parent_id is null and not direct returning name", agent_id, t["org_id"])
    if not row:
        raise HTTPException(404, "Agent not found.")
    audit(t["org_id"], t["user"]["email"], "agent.remove", row["name"])
    return {"ok": True}
