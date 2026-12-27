"""Dashboard, Job Center, operations, saved views, audit, history and reports."""

import csv
import io
from typing import Literal, get_args

from fastapi import APIRouter, Depends, HTTPException, Response
from psycopg.types.json import Jsonb
from pydantic import BaseModel, Field

from .. import db
from ..audit import audit, job_resource
from ..config import HISTORY_DAYS
from ..deps import admin, tenant
from ..iam import access, approvals
from ..terms import action_label
from ..security import new_id
from ..operations import OPEN, expire, record
from .agents import STATES, agents

router = APIRouter(prefix="/api")

SINCE = "at > now() - make_interval(days => %s)"


ActionName = Literal["start", "stop", "retry", "enable", "disable", "full", "suspend", "resume", "clone"]
OPERATE = {f"jobs.{name}" for name in get_args(ActionName)}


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
        "j.state, j.raw_status, j.last_run, j.next_run, j.actions, j.run_id, j.progress, j.message, j.repository_id, j.native, "
        "w.name as workload, sv.last_success as synced_at, a.last_seen is null "
        "or a.last_seen < now() - interval '3 minutes' or sv.last_success is null "
        "or sv.last_success < now() - interval '5 minutes' as stale from job j join agent a on a.id = j.agent_id "
        "left join site on site.id = a.site_id left join server sv on sv.agent_id = j.agent_id and sv.source = j.source "
        "left join workload w on w.agent_id = j.agent_id and w.source = j.source and w.workload_id = j.workload_id "
        "where j.org_id = %s")


def may_operate(t, action, resource, cache):
    key = (action, resource and resource["resource.server"])
    if key not in cache:
        cache[key] = bool(resource) and t["principal"].can(f"jobs.{action}", resource)
    return cache[key]


def job_rows(t, only=None):
    """The jobs this person may see; `only` = (agent_id, source, job_id) reads just that one."""
    org = t["org_id"]
    one = " and {0}agent_id = %s and {0}source = %s and {0}job_id = %s" if only else ""
    key_values = only or ()
    jobs = db.all_rows(JOBS + one.format("j."), org, *key_values)
    with db.unscoped():
        known, checked = access.servers(org), {}
    jobs.sort(key=lambda j: (STATES.index(j["state"]), j["name"].lower()))
    recent = {}
    for row in db.all_rows(
            "select agent_id, source, job_id, state, at from (select agent_id, source, job_id, state, at, id, "
            "row_number() over (partition by agent_id, source, job_id order by at desc, id desc) as n "
            "from job_event where org_id = %s and state in ('success', 'warning', 'failed') "
            "and at > now() - interval '30 days'" + one.format("") + ") latest where n <= 10 order by at, id",
            org, *key_values):
        key = (row["agent_id"], row["source"], row["job_id"])
        recent.setdefault(key, []).append({"state": row["state"], "at": row["at"]})
    current = {(r["agent_id"], r["source"], r["job_id"]): r for r in db.all_rows(
        "select agent_id, source, job_id, action, status from action_request where org_id = %s "
        "and status = any(%s)" + one.format("") + " order by created_at", org, list(OPEN), *key_values)}
    for job in jobs:
        key = (job["agent_id"], job["source"], job["job_id"])
        job["recent"] = recent.get(key, [])
        operation = current.get(key)
        job["operation"] = operation and {"action": operation["action"], "status": operation["status"]}
        # No operations on stale data: what the job offers may no longer be true.
        if not job.pop("actions_allowed") or job["stale"]:
            job["actions"] = []
        resource = known.get(f"{job['agent_id']}:{job['source']}")
        job["actions"] = [x for x in job["actions"] if may_operate(t, x, resource, checked)]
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
    # a server can be readable while one kind of resource on it is not
    failed = db.all_rows(
        "select a.name as agent, r.source, r.category, r.error from resource_sync r join agent a on a.id = r.agent_id "
        "join server s on s.agent_id = r.agent_id and s.source = r.source where r.org_id = %s and s.ok and not r.ok "
        "order by a.name, r.category", org)
    return {"jobs": job_rows(t), "agents": agents(t)["agents"], "broken": broken_sources(org), "failed_categories": failed,
            "trend": trend,
            "incidents": incidents, "infrastructure": infrastructure}


@router.get("/jobs")
def jobs(t=Depends(tenant)):
    expire(t["org_id"])
    servers = db.all_rows("select agent_id, source, capabilities from server where org_id = %s", t["org_id"])
    return {"jobs": job_rows(t), "broken": broken_sources(t["org_id"]), "servers": servers,
            "can_operate": bool(set(t["principal"].held()) & OPERATE)}


@router.get("/jobs/detail")
def job_detail(agent_id: str, source: str, job_id: str, run_id: str = "", t=Depends(tenant)):
    expire(t["org_id"])
    job = next(iter(job_rows(t, (agent_id, source, job_id))), None)
    if not job:
        raise HTTPException(404, "Job not found.")
    key = (t["org_id"], agent_id, source, job_id)
    where = "where org_id = %s and agent_id = %s and source = %s and job_id = %s"
    runs = db.all_rows(f"select run_id, state, raw_status, started, ended, progress, message, logs, items "
                       f"from execution {where} order by started desc nulls last limit 50", *key)
    if run_id and not any(r["run_id"] == run_id for r in runs):  # an older run asked for by id
        runs += db.all_rows(f"select run_id, state, raw_status, started, ended, progress, message, logs, items "
                            f"from execution {where} and run_id = %s", *key, run_id)
    operations = db.all_rows(f"select id, action, status, detail, requested_by, approved_by, created_at, run_id "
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
    if not db.one("select 1 from job where org_id = %s and agent_id = %s and source = %s and job_id = %s",
                  org, target.agent_id, target.source, target.job_id):
        raise HTTPException(404, "Job not found.")
    # Role, policies and approval, before anything is written. An approved request has passed the last.
    server = f"{target.agent_id}:{target.source}"
    resource = access.resource_for(org, target.agent_id, target.source)
    if t.get("approved_by"):
        decision = t["principal"].decide(f"jobs.{action}", resource)
        if not decision["allowed"]:
            raise HTTPException(403, decision["reason"])
    else:
        approvals.authorize(t, f"jobs.{action}", resource, "job_action",
                            {"server": server, "agent_id": target.agent_id, "source": target.source,
                             "job_id": target.job_id, "action": action},
                            f"{action_label(action, target.source)}: {target.source.title()} job {target.job_id}")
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
                         "requested_by, status, expires_at, requester_type, requester_id, approved_by, requester_context) "
                         "values (%s, %s, %s, %s, %s, %s, %s, %s, 'queued', now() + interval '5 minutes', %s, %s, %s, %s)",
                         (request_id, org, *key, name, action, email, t["kind"], t["user"]["id"],
                          t.get("approved_by", ""), Jsonb({k: v for k, v in t["context"].items()
                                                            if k in ("context.network", "context.mfa")})))
            record(conn, request_id, "requested", f"Requested by {email}.")
            record(conn, request_id, "authorized", "Role, agent permission and job capability checked.")
            record(conn, request_id, "queued", "Waiting for the site agent.")
    audit(org, email, f"operation.{action}", name, "denied" if refusal else "ok", refusal or "queued",
          job_resource(target.agent_id, target.source, target.job_id))
    if refusal:
        raise HTTPException(409, refusal)
    return name


@approvals.handler("job_action")
def approved_action(t, payload):
    name = request_action(t, Target(**{k: payload[k] for k in ("agent_id", "source", "job_id")}), payload["action"])
    return f"{action_label(payload['action'], payload['source'])} queued for “{name}”."


@router.post("/actions")
def queue_action(body: Action, t=Depends(tenant)):
    name = request_action(t, body, body.action)
    return {"message": f"{action_label(body.action, body.source)} queued for “{name}”."}


@router.post("/actions/bulk")
def bulk_action(body: Bulk, t=Depends(tenant)):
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
    return {"actions": db.all_rows("select id, created_at, requested_by, source, action, job_name, status, detail "
                                   "from action_request where org_id = %s order by created_at desc limit 300",
                                   t["org_id"])}


@router.get("/audit")
def audit_log(resource: str = "", name: str = "", t=Depends(admin)):
    """The latest entries, or those about one thing. `name` also finds entries written before ids were kept."""
    where, params = "org_id = %s", [t["org_id"]]
    if resource:
        where += (" and (resource = %s or (resource = '' and action like 'operation.%%' "
                  "and (target = %s or split_part(target, ' ', 1) in ('start', 'stop', 'retry', 'enable', 'disable') "
                  "and substr(target, strpos(target, ' ') + 1) = %s)) "
                  "or (resource = '' and action like 'connection.%%' and target = %s))")
        params += [resource, name, name, name]
    return {"events": db.all_rows(f"select at, actor, action, target, outcome, detail from audit_event "
                                  f"where {where} order by id desc limit 500", *params)}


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
