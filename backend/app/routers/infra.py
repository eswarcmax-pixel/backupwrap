"""Infrastructure inventory, storage capacity, incidents and maintenance windows."""

import csv
import io
from datetime import datetime, timedelta, timezone
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from psycopg.types.json import Jsonb
from pydantic import BaseModel, Field, model_validator

from backupwrap import commvault_admin, component_ops

from .. import db
from ..audit import audit
from ..deps import admin, tenant
from ..iam import access, approvals
from ..forecast import daily, forecast
from ..incidents import evaluate, history, settings
from ..operations import OPEN, record
from ..security import new_id
from .jobs import cell

router = APIRouter(prefix="/api")
STALE_MINUTES = 15


FROM = ("from component c join agent a on a.id = c.agent_id left join site s on s.id = a.site_id "
        "where c.org_id = %s and c.present")
PICK = ("select c.*, a.name as agent, s.name as site, c.last_seen < now() - make_interval(mins => %s) "
        "or a.last_seen < now() - interval '3 minutes' as stale ")
# what the list may be sorted by; nothing a caller sends ever reaches the query as text
SORTS = {"name": "lower(c.name)", "type": "c.type", "vendor": "c.source", "agent": "a.name", "site": "s.name",
         "status": "array_position(array['offline','degraded','unknown','maintenance','online'], c.status)",
         "vendorType": "c.meta->>'vendorType'", "seen": "c.last_seen"}
EXPORT_LIMIT = 100_000


def components(org_id, where="", params=(), tail="order by c.type, lower(c.name)"):
    rows = db.all_rows(f"{PICK}{FROM}{where} {tail}", STALE_MINUTES, org_id, *params)
    for row in rows:
        row.pop("org_id")
    return rows


class Filters(BaseModel):
    q: str = Field(default="", max_length=200)
    vendor: str = Field(default="", max_length=20)
    site: str = Field(default="", max_length=80)
    type: str = Field(default="", max_length=200)  # one, or several separated by commas
    status: str = Field(default="", max_length=20)
    agent_id: str = Field(default="", max_length=64)


def matching(f):
    where, params = "", []
    for column, value in (("c.source", f.vendor), ("s.name", f.site), ("c.status", f.status), ("c.agent_id", f.agent_id)):
        if value:
            where += f" and {column} = %s"
            params.append(value)
    if f.type:
        where += " and c.type = any(%s)"
        params.append(f.type.split(","))
    if f.q:
        where += (" and concat_ws(' ', c.name, c.meta->>'host', c.meta->>'vendorType', c.component_id) ilike %s")
        params.append("%" + f.q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%")
    return where, params


def order(sort):
    """'status,-name' is by health, then by name backwards."""
    found = [f"{SORTS[key.lstrip('-')]} {'desc' if key.startswith('-') else 'asc'}"
             for key in sort.split(",")[:4] if key.lstrip("-") in SORTS]
    return "order by " + ", ".join(found + ["c.agent_id", "c.source", "c.component_id"])


def related_names(org_id, rows):
    """Name what each row links to, so that a page of rows reads alone."""
    wanted = {link["to"] for row in rows for link in row["links"]}
    if not wanted:
        return rows
    known = {(r["agent_id"], r["source"], r["component_id"]): r for r in db.all_rows(
        "select agent_id, source, component_id, type, name from component where org_id = %s and present "
        "and component_id = any(%s)", org_id, list(wanted))}
    for row in rows:
        row["related"] = [{**link, "component": target} for link in row["links"]  # target has agent_id and source too
                          if (target := known.get((row["agent_id"], row["source"], link["to"])))]
    return rows


@router.get("/infrastructure/list")
def component_list(f: Filters = Depends(), sort: str = "status,name", page: int = Query(0, ge=0, le=100_000),
                   size: int = Query(50, ge=1, le=500), t=Depends(tenant)):
    where, params = matching(f)
    total = db.one(f"select count(*) as n {FROM}{where}", t["org_id"], *params)["n"]
    rows = components(t["org_id"], where, [*params, size, page * size], f"{order(sort)} limit %s offset %s")
    return {"rows": related_names(t["org_id"], rows), "total": total}


@router.get("/infrastructure/export.csv")
def component_export(f: Filters = Depends(), sort: str = "type,name", t=Depends(tenant)):
    where, params = matching(f)
    rows = components(t["org_id"], where, [*params, EXPORT_LIMIT], f"{order(sort)} limit %s")
    out = io.StringIO()
    writer = csv.writer(out, quoting=csv.QUOTE_ALL)
    writer.writerow(["name", "health", "type", "vendor type", "vendor", "backup server", "site", "vendor status",
                     "last read"])
    for r in rows:
        writer.writerow([cell(v) for v in (r["name"], r["status"], r["type"], r["meta"].get("vendorType"), r["source"],
                                           r["agent"], r["site"], r["raw_status"], r["last_seen"])])
    if len(rows) == EXPORT_LIMIT:
        writer.writerow([f"Only the first {EXPORT_LIMIT} rows are exported. Filter to get the rest."])
    return Response(out.getvalue(), media_type="text/csv",
                    headers={"Content-Disposition": 'attachment; filename="infrastructure.csv"'})


@router.get("/infrastructure")
def infrastructure(t=Depends(tenant)):
    org = t["org_id"]
    servers = db.all_rows(
        "select s.agent_id, s.source, s.ok, s.error, s.api_version, s.capabilities, s.last_success, a.name as agent, "
        "site.name as site, s.last_success is null or s.last_success < now() - make_interval(mins => %s) as stale "
        "from server s join agent a on a.id = s.agent_id left join site on site.id = a.site_id "
        "where s.org_id = %s order by a.name, s.source", STALE_MINUTES, org)
    syncs = db.all_rows("select distinct on (agent_id, source) agent_id, source, ok, components, problems, at "
                        "from inventory_sync where org_id = %s order by agent_id, source, at desc", org)
    categories = db.all_rows(
        "select agent_id, source, category, ok, complete, found, added, removed, seconds, requests, error, error_kind, "
        "at, last_success, parents_read, parents_total from resource_sync where org_id = %s order by category", org)
    summary = db.all_rows(f"select c.agent_id, a.name as agent, s.name as site, c.source, c.type, c.status, "
                          f"count(*) as n {FROM} group by 1, 2, 3, 4, 5, 6", org)
    return {"servers": servers, "summary": summary, "syncs": syncs, "categories": categories}


class Operation(BaseModel):
    agent_id: str
    source: str
    component_id: str = Field(max_length=200)
    operation: str = Field(max_length=40)
    name: str = Field(default="", max_length=80)  # Instant Recovery: the new machine's name
    scan: bool = False
    power_on: bool = False
    paths: list[str] = Field(default=[], max_length=100)  # a new subclient's content
    policy: str = Field(default="", max_length=200)
    plan: str = Field(default="", max_length=200)
    reason: str = Field(default="", max_length=200)


def find_target(org, agent_id, source, component_id):
    """A component, or a restore point of a workload on that server."""
    if component_id.startswith("restorepoint:"):
        return db.one("select 'restorepoint' as type, a.name || ' at ' || to_char(p.created, 'YYYY-MM-DD HH24:MI') as name, "
                      "coalesce(p.malware, '') as status, '' as raw_status, p.operations, '{}'::jsonb as meta from recovery_point p "
                      "join asset a on a.id = p.asset_id where p.org_id = %s and a.agent_id = %s and a.source = %s "
                      "and p.point_id = %s limit 1", org, agent_id, source, component_id.split(":", 1)[1])
    return db.one("select type, name, status, raw_status, meta from component where org_id = %s and agent_id = %s and "
                  "source = %s and component_id = %s and present", org, agent_id, source, component_id)


def operable(org, agent_id, source, component_id):
    """The operations this component offers now, and why none if none."""
    found = find_target(org, agent_id, source, component_id)
    if not found:
        raise HTTPException(404, "Component not found.")
    offered = [name for name, kind in component_ops.OPERATIONS.items() if kind == found["type"]] if source == "veeam" else []
    if source == "commvault":
        offered = commvault_admin.offered(found["type"], found["meta"] or {})
    if found["type"] == "proxy" and source == "veeam":
        offered = ["proxy_enable" if found["status"] == "maintenance" else "proxy_disable"]
    if found["type"] == "replica":
        state = found["raw_status"]
        offered = {"Ready": ["failover_now", "failover_planned"],
                   "Failover": ["failover_undo", "failover_permanent", "failback_start"],
                   "ReadyToSwitch": ["failback_switch", "failback_undo"],
                   "Failback": ["failback_commit", "failback_undo"]}.get(state, [])
    if found["type"] == "restorepoint" and "StartViVMInstantRecovery" not in found["operations"]:
        offered = []
    connection = db.one("select c.access_mode, c.allow_configuration, c.allow_infrastructure, c.allow_recovery, c.allow_failover, c.paused, a.actions_allowed, s.capabilities "
                        "from connection c join agent a on a.id = c.data_agent_id left join server s on s.agent_id = "
                        "c.data_agent_id and s.source = c.vendor where c.org_id = %s and c.data_agent_id = %s and "
                        "c.vendor = %s", org, agent_id, source)
    if connection and not connection["allow_configuration"]:  # leave out what this connection may not change
        offered = [n for n in offered if component_ops.MODE[n] != "allow_configuration"] or offered
    capability = ((connection or {}).get("capabilities") or {}).get(offered[0] if offered else "") or {}
    reason = (
        "No operations are available for this kind of component." if not offered else
        "Connect this server in BackupWrap to operate its infrastructure." if not connection else
        "Not validated on a real server yet, so nothing is sent." if capability.get("status") != "available" else
        "That kind of operation is not allowed on this connection." if connection["access_mode"] != "operations"
        or (component_ops.MODE[offered[0]] and not connection[component_ops.MODE[offered[0]]]) else
        "The connection is paused." if connection["paused"] else
        "Operations are turned off where this connection runs." if not connection["actions_allowed"] else "")
    return found, offered, reason


@router.get("/infrastructure/operations")
def operations(agent_id: str, source: str, component_id: str, t=Depends(tenant)):
    org = t["org_id"]
    found, offered, reason = operable(org, agent_id, source, component_id)
    jobs = []
    if found["type"] in ("repository", "scaleout"):  # what the settings say would be affected
        jobs = [r["name"] for r in db.all_rows(
            "select name from job_config where org_id = %s and agent_id = %s and config->>'repository_id' = %s "
            "order by name", org, agent_id, component_id.split(":", 1)[1])]
    history = db.all_rows("select action, status, detail, requested_by, approved_by, created_at from action_request "
                          "where org_id = %s and agent_id = %s and source = %s and job_id = %s order by created_at desc "
                          "limit 20", org, agent_id, source, component_id)
    policies = [r["name"] for r in db.all_rows(
        "select name from component where org_id = %s and agent_id = %s and source = %s and type = 'storagepolicy' "
        "and present order by lower(name)", org, agent_id, source)] if "cv_create_subclient" in offered else []
    plans = [r["name"] for r in db.all_rows(
        "select name from component where org_id = %s and agent_id = %s and source = %s and type = 'plan' "
        "and present order by lower(name)", org, agent_id, source)] if "cv_assign_plan" in offered else []
    return {"offered": offered, "reason": reason, "jobs": jobs, "history": history, "policies": policies, "plans": plans,
            "approval": [name for name in offered if name in component_ops.DISRUPTIVE]}


def request_operation(t, body):
    org, email = t["org_id"], t["user"]["email"]
    found, offered, reason = operable(org, body["agent_id"], body["source"], body["component_id"])
    if reason:
        raise HTTPException(409, reason)
    name = body["operation"]
    if name not in offered:
        raise HTTPException(409, "That operation is not available for this component now.")
    if name == "cv_assign_plan" and not body["plan"]:
        raise HTTPException(400, "Choose a plan.")
    if name in commvault_admin.CONFIGURES:
        if name in commvault_admin.CREATES and not body["name"].strip():
            raise HTTPException(400, "Give it a name.")
        if name == "cv_create_subclient" and (not body["paths"] or not body["policy"]):
            raise HTTPException(400, "A subclient needs content and a storage policy.")
        if not db.one("select 1 from connection where org_id = %s and data_agent_id = %s and vendor = 'commvault' "
                      "and allow_configuration", org, body["agent_id"]):
            raise HTTPException(409, "Changing configuration is not allowed on this connection.")
    if name == "instant_recovery":
        if not body["name"].strip():
            raise HTTPException(400, "Give the recovered machine a new name.")
        if found["status"] not in ("", "Clean") and not body["scan"]:
            raise HTTPException(400, f"This point is marked {found['status']}: it can only be published with a scan.")
    resource = access.resource_for(org, body["agent_id"], body["source"])
    permission = component_ops.PERMISSION[name]
    if t.get("approved_by"):
        if not t["principal"].can(permission, resource):
            raise HTTPException(403, "The requester may no longer do this.")
    else:
        approvals.authorize(t, permission, resource, "infrastructure", body,
                            f"{name.replace('_', ' ')}: {found['name']}",
                            minimum=1 if name in component_ops.DISRUPTIVE else 0)
    key = (body["agent_id"], body["source"], body["component_id"])
    with db.transaction() as conn:
        conn.execute("select 1 from agent where id = %s for update", (body["agent_id"],))
        if conn.execute("select 1 from action_request where agent_id = %s and source = %s and job_id = %s and "
                        "status = any(%s)", (*key, list(OPEN))).fetchone():
            raise HTTPException(409, "Another operation on this component is still in progress.")
        action_id = new_id()
        conn.execute(
            "insert into action_request (id, org_id, agent_id, source, job_id, job_name, action, requested_by, status, "
            "expires_at, requester_type, requester_id, approved_by, requester_context, payload) values "
            "(%s, %s, %s, %s, %s, %s, %s, %s, 'queued', now() + interval '5 minutes', %s, %s, %s, %s, %s)",
            (action_id, org, *key, found["name"], name, email, t["kind"], t["user"]["id"], t.get("approved_by", ""),
             Jsonb({k: v for k, v in t["context"].items() if k in ("context.network", "context.mfa")}),
             Jsonb({**{k: body[k] for k in ("name", "scan", "power_on", "reason", "paths", "policy", "plan")},
                    # names come from what was read, never from the request
                    **({"target": {**found["meta"], "name": found["name"]}}
                       if name in (*commvault_admin.CREATES, "cv_aux_copy") else {})})))
        record(conn, action_id, "requested", f"Requested by {email}.")
        record(conn, action_id, "queued", "Waiting to be sent to the backup server.")
        if body.get("request_id"):  # from an onboarding draft, which now shows this operation's outcome
            conn.execute("update onboarding_request set submitted = true, action_id = %s, updated_at = now() "
                         "where id = %s and org_id = %s", (action_id, body["request_id"], org))
    audit(org, email, f"operation.{name}", found["name"], "ok", "queued")
    return f"Operation on “{found['name']}” queued."


@router.post("/infrastructure/operations")
def operate(body: Operation, t=Depends(tenant)):
    return {"message": request_operation(t, body.model_dump())}


@approvals.handler("infrastructure")
def approved(t, payload):
    return request_operation(t, payload)


@router.get("/recovery/executions")
def executions(t=Depends(tenant)):
    """Recoveries and failovers asked for, with what each request went through."""
    org = t["org_id"]
    rows = db.all_rows(
        "select r.id, r.action, r.status, r.detail, r.job_name, r.job_id, r.agent_id, r.source, r.requested_by, "
        "r.approved_by, r.created_at, r.updated_at, r.payload, a.name as server from action_request r join agent a "
        "on a.id = r.agent_id where r.org_id = %s and r.action = any(%s) order by r.created_at desc limit 200", org,
        [n for n, p in component_ops.PERMISSION.items() if p in ("recovery.execute", "dr.failover")])
    return {"executions": rows}


class Check(BaseModel):
    result: str = Field(pattern="^(application_verified|recovered|failed|not_tested)$")
    note: str = Field(default="", max_length=500)


@router.post("/recovery/executions/{request_id}/check")
def record_check(request_id: str, body: Check, t=Depends(tenant)):
    """What a person found afterwards. A mounted machine is not proof that the application works."""
    row = db.one("select agent_id, source, job_name from action_request where id = %s and org_id = %s and action = any(%s)",
                 request_id, t["org_id"], ["instant_recovery", "failover_now"])
    if not row:
        raise HTTPException(404, "Recovery not found.")
    if not t["principal"].can("recovery.execute", access.resource_for(t["org_id"], row["agent_id"], row["source"])):
        raise HTTPException(403, "You may not record results for this server.")
    check = {**body.model_dump(), "by": t["user"]["email"], "at": datetime.now(timezone.utc).isoformat()}
    db.run("update action_request set payload = payload || %s where id = %s", Jsonb({"check": check}), request_id)
    audit(t["org_id"], t["user"]["email"], "recovery.check", row["job_name"], "ok", body.result)
    return {"ok": True}


@router.get("/infrastructure/component")
def component(agent_id: str, source: str, component_id: str, t=Depends(tenant)):
    org, here = t["org_id"], " and c.agent_id = %s and c.source = %s"
    one = components(org, here + " and c.component_id = %s", (agent_id, source, component_id))
    found = one[0] if one else None
    if not found:
        raise HTTPException(404, "Component not found.")
    linked = components(org, here + " and c.component_id = any(%s)",
                        (agent_id, source, [link["to"] for link in found["links"]]))
    pointing = components(org, here + " and c.links @> %s", (agent_id, source, Jsonb([{"to": component_id}])))
    by_id = {c["component_id"]: c for c in linked}
    related = [{"direction": "to", "kind": link["kind"], "component": by_id[link["to"]]}
               for link in found["links"] if link["to"] in by_id]
    related += [{"direction": "from", "kind": link["kind"], "component": other}
                for other in pointing for link in other["links"] if link["to"] == component_id]
    key = (t["org_id"], agent_id, source, component_id)
    events = db.all_rows("select status, raw_status, at from health_event where org_id = %s and agent_id = %s "
                         "and source = %s and component_id = %s order by at desc limit 50", *key)
    open_incidents = db.all_rows("select id, severity, title, detail, opened_at, resolved_at from incident "
                                 "where org_id = %s and agent_id = %s and source = %s and component_id = %s "
                                 "order by opened_at desc limit 20", *key)
    vendor_id = component_id.split(":", 1)[-1]
    column = "workload_id" if found["type"] == "client" else "repository_id"
    if found["type"] == "replica":  # a replica names the job that makes it
        column, vendor_id = "job_id", str(found["meta"].get("job") or "")
    jobs = db.all_rows(f"select job_id, name, state from job where org_id = %s and agent_id = %s and source = %s "
                       f"and {column} = %s order by lower(name)", t["org_id"], agent_id, source, vendor_id)
    points = history(t["org_id"], 365).get((agent_id, source, component_id), [])
    return {"component": found, "related": related, "health": events, "incidents": open_incidents, "jobs": jobs,
            "capacity": [{"day": day.isoformat(), "used": used} for day, used in daily(points)],
            "thresholds": settings(t["org_id"]), "forecast": forecast(points, found["total_bytes"]) if found["total_bytes"] else None}


def resources(org_id):
    series = history(org_id)
    rows = []
    for c in components(org_id, " and c.type in ('repository', 'scaleout')"):
        points = series.get((c["agent_id"], c["source"], c["component_id"]), [])
        used = c["total_bytes"] - c["free_bytes"] if c["total_bytes"] else None
        rows.append({**c, "used_bytes": used, "percent": round(100 * used / c["total_bytes"], 1) if c["total_bytes"] else None,
                     # A scale-out repository is the sum of its extents, so counting it too would double them.
                     "counted": c["type"] == "repository" and bool(c["total_bytes"]),
                     "forecast": forecast(points, c["total_bytes"]) if c["total_bytes"] else None})
    return rows, series


@router.get("/storage")
def storage(t=Depends(tenant)):
    rows, series = resources(t["org_id"])
    counted = {(r["agent_id"], r["source"], r["component_id"]): r for r in rows if r["counted"]}
    # Total used per day; a resource with no reading that day carries its last one forward.
    by_day = {key: dict(daily(series.get(key, []))) for key in counted}
    days = sorted({day for values in by_day.values() for day in values})
    trend, last = [], {}
    for day in days:
        for key, values in by_day.items():
            if day in values:
                last[key] = values[day]
        trend.append({"day": day.isoformat(), "used": sum(last.values()), "resources": len(last)})
    return {"resources": rows, "trend": trend, "settings": settings(t["org_id"])}


@router.get("/storage/export.csv")
def export(t=Depends(tenant)):
    rows, _ = resources(t["org_id"])
    out = io.StringIO()
    writer = csv.writer(out, quoting=csv.QUOTE_ALL)
    writer.writerow(["name", "vendor", "site", "agent", "type", "status", "total_bytes", "used_bytes",
                     "free_bytes", "percent_used", "counted_in_totals", "last_read"])
    for r in rows:
        writer.writerow([cell(v) for v in (r["name"], r["source"], r["site"], r["agent"], r["meta"].get("vendorType")
                        or r["type"], r["status"], r["total_bytes"], r["used_bytes"], r["free_bytes"], r["percent"],
                        r["counted"], r["last_seen"])])
    return Response(out.getvalue(), media_type="text/csv",
                    headers={"Content-Disposition": 'attachment; filename="storage-report.csv"'})


class Settings(BaseModel):
    warning_percent: int = Field(ge=1, le=99)
    critical_percent: int = Field(ge=2, le=100)
    forecast_days: int = Field(ge=1, le=365)
    escalate_hours: int = Field(ge=1, le=168)

    @model_validator(mode="after")
    def order(self):
        if self.warning_percent >= self.critical_percent:
            raise ValueError("the warning level must be below the critical level")
        return self


@router.put("/storage/settings")
def save_settings(body: Settings, t=Depends(admin)):
    db.run("insert into storage_setting values (%s, %s, %s, %s, %s) on conflict (org_id) do update set "
           "warning_percent = excluded.warning_percent, critical_percent = excluded.critical_percent, "
           "forecast_days = excluded.forecast_days, escalate_hours = excluded.escalate_hours",
           t["org_id"], body.warning_percent, body.critical_percent, body.forecast_days, body.escalate_hours)
    audit(t["org_id"], t["user"]["email"], "storage.thresholds", detail=str(body.model_dump()))
    evaluate(t["org_id"])
    return {"ok": True}


@router.get("/incidents")
def incidents(t=Depends(tenant)):
    evaluate(t["org_id"])
    rows = db.all_rows("select id, kind, severity, title, detail, agent_id, source, component_id, opened_at, "
                       "last_seen, acknowledged_at, acknowledged_by, resolved_at, resolved_by, escalated_at "
                       "from incident where org_id = %s order by resolved_at is not null, severity, opened_at desc "
                       "limit 300", t["org_id"])
    windows = db.all_rows("select w.id, w.agent_id, a.name as agent, w.component_id, w.starts_at, w.ends_at, w.reason, "
                          "w.created_by from maintenance_window w left join agent a on a.id = w.agent_id "
                          "where w.org_id = %s and w.ends_at > now() order by w.starts_at", t["org_id"])
    return {"incidents": rows, "windows": windows}


def _close(t, incident_id, sql, verb):
    row = db.one(sql, t["user"]["email"], incident_id, t["org_id"])
    if not row:
        raise HTTPException(404, "Alert not found, or already dealt with.")
    audit(t["org_id"], t["user"]["email"], f"incident.{verb}", row["title"])
    return {"ok": True}


@router.post("/incidents/{incident_id}/acknowledge")
def acknowledge(incident_id: str, t=Depends(admin)):
    return _close(t, incident_id, "update incident set acknowledged_at = now(), acknowledged_by = %s where id = %s "
                  "and org_id = %s and acknowledged_at is null and resolved_at is null returning title", "acknowledge")


@router.post("/incidents/{incident_id}/resolve")
def resolve(incident_id: str, t=Depends(admin)):
    return _close(t, incident_id, "update incident set resolved_at = now(), resolved_by = %s where id = %s "
                  "and org_id = %s and resolved_at is null returning title", "resolve")


class Window(BaseModel):
    agent_id: Optional[str] = Field(default=None, max_length=64)
    hours: int = Field(ge=1, le=168)
    reason: str = Field(min_length=1, max_length=200)


@router.post("/maintenance")
def open_window(body: Window, t=Depends(admin)):
    if not body.agent_id and not t["principal"].can("incidents.manage"):
        raise HTTPException(403, "A window for every site needs organization-wide permission.")
    if body.agent_id and not db.one("select 1 from agent where id = %s and org_id = %s", body.agent_id, t["org_id"]):
        raise HTTPException(404, "Agent not found.")
    now = datetime.now(timezone.utc)
    db.run("insert into maintenance_window (id, org_id, agent_id, starts_at, ends_at, reason, created_by) "
           "values (%s, %s, %s, %s, %s, %s, %s)", new_id(), t["org_id"], body.agent_id, now,
           now + timedelta(hours=body.hours), body.reason.strip(), t["user"]["email"])
    audit(t["org_id"], t["user"]["email"], "maintenance.start", body.reason.strip(), detail=f"{body.hours} hours")
    return {"ok": True}


@router.delete("/maintenance/{window_id}")
def close_window(window_id: str, t=Depends(admin)):
    if not db.run("delete from maintenance_window where id = %s and org_id = %s", window_id, t["org_id"]):
        raise HTTPException(404, "Maintenance window not found.")
    audit(t["org_id"], t["user"]["email"], "maintenance.end", window_id)
    return {"ok": True}
