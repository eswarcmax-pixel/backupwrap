"""Dashboard, Job Center, operations, saved views, audit, history and reports."""

import csv
import io
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Response
from psycopg.types.json import Jsonb
from pydantic import BaseModel, Field

from .. import db
from ..audit import audit
from ..config import HISTORY_DAYS
from ..deps import admin, tenant
from ..security import new_id
from ..operations import OPEN, expire, record
from .agents import STATES, agents

router = APIRouter(prefix="/api")

SINCE = "at > now() - make_interval(days => %s)"


ActionName = Literal["start", "stop", "retry", "enable", "disable"]


class Target(BaseModel):
    agent_id: str = Field(max_length=64)
    source: Literal["veeam", "commvault"]
    job_id: str = Field(max_length=200)


class Action(Target):
    action: ActionName


class Bulk(BaseModel):
    action: ActionName
    jobs: list[Target] = Field(min_length=1, max_length=100)


# A job's data is stale when the agent is quiet or its last successful read is old.
JOBS = ("select j.agent_id, a.name as agent, a.actions_allowed, site.name as site, j.source, j.job_id, j.name, j.type, "
        "j.state, j.raw_status, j.last_run, j.next_run, j.actions, j.run_id, j.progress, j.message, j.repository_id, "
        "w.name as workload, sv.last_success as synced_at, a.last_seen is null "
        "or a.last_seen < now() - interval '3 minutes' or sv.last_success is null "
        "or sv.last_success < now() - interval '5 minutes' as stale from job j join agent a on a.id = j.agent_id "
        "left join site on site.id = a.site_id left join server sv on sv.agent_id = j.agent_id and sv.source = j.source "
        "left join workload w on w.agent_id = j.agent_id and w.source = j.source and w.workload_id = j.workload_id "
        "where j.org_id = %s")


def job_rows(t):
    org = t["org_id"]
    jobs = db.all_rows(JOBS, org)
    jobs.sort(key=lambda j: (STATES.index(j["state"]), j["name"].lower()))
    recent = {}
    for row in db.all_rows(
            "select agent_id, source, job_id, state, at from (select agent_id, source, job_id, state, at, id, "
            "row_number() over (partition by agent_id, source, job_id order by at desc, id desc) as n "
            "from job_event where org_id = %s and state in ('success', 'warning', 'failed') "
            "and at > now() - interval '30 days') latest where n <= 10 order by at, id", org):
        key = (row["agent_id"], row["source"], row["job_id"])
        recent.setdefault(key, []).append({"state": row["state"], "at": row["at"]})
    current = {(r["agent_id"], r["source"], r["job_id"]): r for r in db.all_rows(
        "select agent_id, source, job_id, action, status from action_request where org_id = %s "
        "and status = any(%s) order by created_at", org, list(OPEN))}
    for job in jobs:
        key = (job["agent_id"], job["source"], job["job_id"])
        job["recent"] = recent.get(key, [])
        operation = current.get(key)
        job["operation"] = operation and {"action": operation["action"], "status": operation["status"]}
        # No operations on stale data: what the job offers may no longer be true.
        if not (t["is_admin"] and job.pop("actions_allowed") and not job["stale"]):
            job["actions"] = []
        job.pop("actions_allowed", None)
    return jobs


def broken_sources(org):
    return db.all_rows("select a.name as agent, s.source, s.error, s.error_kind from server s join agent a "
                       "on a.id = s.agent_id where a.org_id = %s and not s.ok", org)


@router.get("/dashboard")
def dashboard(t=Depends(tenant)):
    org = t["org_id"]
    trend = db.all_rows(
        "select to_char(d, 'YYYY-MM-DD') as day, "
        "count(e.id) filter (where e.state = 'success') as success, "
        "count(e.id) filter (where e.state = 'warning') as warning, "
        "count(e.id) filter (where e.state = 'failed') as failed "
        "from generate_series((now() at time zone 'utc')::date - 13, (now() at time zone 'utc')::date, "
        "interval '1 day') d left join job_event e on e.org_id = %s and (e.at at time zone 'utc')::date = d::date "
        "and e.at > now() - make_interval(days => %s) group by d order by d", org, HISTORY_DAYS)
    incidents = db.all_rows("select id, severity, kind, title, opened_at, agent_id from incident where org_id = %s "
                            "and resolved_at is null order by severity, opened_at desc limit 8", org)
    infrastructure = db.one(
        "select count(*) as components, count(*) filter (where status = 'offline') as offline, "
        "count(*) filter (where status = 'degraded') as degraded from component where org_id = %s and present", org)
    infrastructure["capacity"] = db.one(
        "select count(*) as resources, coalesce(sum(total_bytes), 0)::bigint as total, "
        "coalesce(sum(total_bytes - free_bytes), 0)::bigint as used from component where org_id = %s and present "
        "and type = 'repository' and total_bytes is not null", org)
    return {"jobs": job_rows(t), "agents": agents(t)["agents"], "broken": broken_sources(org), "trend": trend,
            "incidents": incidents, "infrastructure": infrastructure}


@router.get("/jobs")
def jobs(t=Depends(tenant)):
    expire(t["org_id"])
    servers = db.all_rows("select agent_id, source, capabilities from server where org_id = %s", t["org_id"])
    return {"jobs": job_rows(t), "broken": broken_sources(t["org_id"]), "servers": servers,
            "can_operate": t["is_admin"]}


@router.get("/jobs/detail")
def job_detail(agent_id: str, source: str, job_id: str, t=Depends(tenant)):
    expire(t["org_id"])
    job = next((j for j in job_rows(t) if (j["agent_id"], j["source"], j["job_id"]) == (agent_id, source, job_id)), None)
    if not job:
        raise HTTPException(404, "Job not found.")
    key = (t["org_id"], agent_id, source, job_id)
    where = "where org_id = %s and agent_id = %s and source = %s and job_id = %s"
    runs = db.all_rows(f"select run_id, state, raw_status, started, ended, progress, message, logs, items "
                       f"from execution {where} order by started desc nulls last limit 50", *key)
    operations = db.all_rows(f"select id, action, status, detail, requested_by, created_at, run_id "
                             f"from action_request {where} order by created_at desc limit 20", *key)
    events = db.all_rows("select request_id, status, detail, at from operation_event where request_id = any(%s) "
                         "order by id", [op["id"] for op in operations])
    for op in operations:
        op["events"] = [e for e in events if e["request_id"] == op["id"]]
    server = db.one("select capabilities, api_version, last_success, error from server where org_id = %s "
                    "and agent_id = %s and source = %s", t["org_id"], agent_id, source)
    return {"job": job, "runs": runs, "operations": operations, "server": server}


def request_action(t, target, action):
    """Authorize and queue one operation. Refusals are audited too."""
    org, email = t["org_id"], t["user"]["email"]
    expire(org)
    name, refusal = target.job_id, None
    with db.transaction() as conn:
        # Locking the agent row stops two admins queueing the same action at once.
        agent = conn.execute("select actions_allowed, last_seen > now() - interval '3 minutes' as online "
                             "from agent where id = %s and org_id = %s for update", (target.agent_id, org)).fetchone()
        job = agent and conn.execute("select name, actions from job where agent_id = %s and source = %s "
                                     "and job_id = %s", (target.agent_id, target.source, target.job_id)).fetchone()
        if not job:
            raise HTTPException(404, "Job not found.")
        name = job["name"]
        key = (target.agent_id, target.source, target.job_id)
        busy = conn.execute(
            "select 1 from action_request where agent_id = %s and source = %s and job_id = %s and "
            # Stopping must stay possible while a start is running.
            + ("action = 'stop' and status = any(%s)" if action == "stop" else
               "(status in ('queued', 'dispatched') or (action = %s and status = any(%s)))"),
            (*key, list(OPEN)) if action == "stop" else (*key, action, list(OPEN))).fetchone()
        if not agent["actions_allowed"]:
            refusal = "Actions are turned off on this agent."
        elif not agent["online"]:
            refusal = "The agent is offline, so the job's current state is not known."
        elif action not in job["actions"]:
            refusal = "That action is not available for this job."
        elif busy:
            refusal = "An action for this job is already in progress."
        else:
            request_id = new_id()
            conn.execute("insert into action_request (id, org_id, agent_id, source, job_id, job_name, action, "
                         "requested_by, status, expires_at) values (%s, %s, %s, %s, %s, %s, %s, %s, 'queued', "
                         "now() + interval '5 minutes')", (request_id, org, *key, name, action, email))
            record(conn, request_id, "requested", f"Requested by {email}.")
            record(conn, request_id, "authorized", "Role, agent permission and job capability checked.")
            record(conn, request_id, "queued", "Waiting for the site agent.")
    audit(org, email, f"operation.{action}", name, "denied" if refusal else "ok", refusal or "queued")
    if refusal:
        raise HTTPException(409, refusal)
    return name


@router.post("/actions")
def queue_action(body: Action, t=Depends(tenant)):
    if not t["is_admin"]:
        audit(t["org_id"], t["user"]["email"], f"operation.{body.action}", body.job_id, "denied", "role")
        raise HTTPException(403, "Only owners and admins can do this.")
    name = request_action(t, body, body.action)
    return {"message": f"{body.action.title()} queued for “{name}”."}


@router.post("/actions/bulk")
def bulk_action(body: Bulk, t=Depends(admin)):
    results = []
    for target in body.jobs:
        try:
            request_action(t, target, body.action)
            results.append({"job_id": target.job_id, "ok": True})
        except HTTPException as err:
            results.append({"job_id": target.job_id, "ok": False, "error": err.detail})
    return {"results": results}


@router.get("/activity")
def activity(t=Depends(tenant)):
    expire(t["org_id"])
    return {"actions": db.all_rows("select id, created_at, requested_by, action, job_name, status, detail "
                                   "from action_request where org_id = %s order by created_at desc limit 300",
                                   t["org_id"])}


@router.get("/audit")
def audit_log(t=Depends(admin)):
    return {"events": db.all_rows("select at, actor, action, target, outcome, detail from audit_event "
                                  "where org_id = %s order by id desc limit 500", t["org_id"])}


class View(BaseModel):
    name: str = Field(min_length=1, max_length=60)
    settings: dict


@router.get("/views")
def views(t=Depends(tenant)):
    return {"views": db.all_rows("select id, name, settings from saved_view where org_id = %s and user_id = %s "
                                 "order by lower(name)", t["org_id"], t["user"]["id"])}


@router.post("/views")
def save_view(body: View, t=Depends(tenant)):
    if len(str(body.settings)) > 4000 or not body.name.strip():
        raise HTTPException(422, "That view cannot be saved.")
    db.run("insert into saved_view (id, org_id, user_id, name, settings) values (%s, %s, %s, %s, %s) "
           "on conflict (org_id, user_id, name) do update set settings = excluded.settings",
           new_id(), t["org_id"], t["user"]["id"], body.name.strip(), Jsonb(body.settings))
    return {"ok": True}


@router.delete("/views/{view_id}")
def delete_view(view_id: str, t=Depends(tenant)):
    if not db.run("delete from saved_view where id = %s and org_id = %s and user_id = %s",
                  view_id, t["org_id"], t["user"]["id"]):
        raise HTTPException(404, "View not found.")
    return {"ok": True}


@router.get("/history")
def history(t=Depends(tenant)):
    days = HISTORY_DAYS
    events = db.all_rows(f"select id, at, source, name, state, last_run from job_event where org_id = %s "
                         f"and {SINCE} order by id desc limit 500", t["org_id"], days)
    return {"days": days, "events": events}


@router.get("/reports")
def reports(t=Depends(tenant)):
    days = HISTORY_DAYS
    rows = db.all_rows(f"select source, count(*) as results, count(*) filter (where state <> 'failed') as good "
                       f"from job_event where org_id = %s and state in ('success', 'warning', 'failed') "
                       f"and {SINCE} group by source", t["org_id"], days)
    return {"days": days, "sources": rows}


def cell(value):
    text = value.isoformat() if hasattr(value, "isoformat") else str(value if value is not None else "")
    # A leading =, +, - or @ would be run as a formula by spreadsheet programs.
    return "'" + text if text.startswith(("=", "+", "-", "@", "\t", "\r")) else text


@router.get("/reports/export.csv")
def export(t=Depends(tenant)):
    rows = db.all_rows(f"select at, source, name, state, last_run from job_event where org_id = %s and {SINCE} "
                       f"order by id desc limit 50000", t["org_id"], HISTORY_DAYS)
    out = io.StringIO()
    writer = csv.writer(out, quoting=csv.QUOTE_ALL)
    writer.writerow(["recorded", "product", "job", "status", "run_started"])
    writer.writerows([cell(v) for v in row.values()] for row in rows)
    return Response(out.getvalue(), media_type="text/csv",
                    headers={"Content-Disposition": 'attachment; filename="backup-report.csv"'})
