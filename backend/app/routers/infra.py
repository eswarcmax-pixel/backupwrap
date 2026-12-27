"""Infrastructure inventory, storage capacity, incidents and maintenance windows."""

import csv
import io
from datetime import datetime, timedelta, timezone
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, Field, model_validator

from .. import db
from ..audit import audit
from ..deps import admin, tenant
from ..forecast import daily, forecast
from ..incidents import evaluate, history, settings
from ..security import new_id
from .jobs import cell

router = APIRouter(prefix="/api")
STALE_MINUTES = 15


def components(org_id):
    rows = db.all_rows(
        "select c.*, a.name as agent, s.name as site, c.last_seen < now() - make_interval(mins => %s) "
        "or a.last_seen < now() - interval '3 minutes' as stale from component c join agent a on a.id = c.agent_id "
        "left join site s on s.id = a.site_id where c.org_id = %s and c.present order by c.type, lower(c.name)",
        STALE_MINUTES, org_id)
    for row in rows:
        row.pop("org_id")
    return rows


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
        "at, last_success from resource_sync where org_id = %s order by category", org)
    return {"servers": servers, "components": components(org), "syncs": syncs, "categories": categories}


@router.get("/infrastructure/component")
def component(agent_id: str, source: str, component_id: str, t=Depends(tenant)):
    everything = components(t["org_id"])
    mine = [c for c in everything if c["agent_id"] == agent_id and c["source"] == source]
    found = next((c for c in mine if c["component_id"] == component_id), None)
    if not found:
        raise HTTPException(404, "Component not found.")
    by_id = {c["component_id"]: c for c in mine}
    related = [{"direction": "to", "kind": link["kind"], "component": by_id[link["to"]]}
               for link in found["links"] if link["to"] in by_id]
    related += [{"direction": "from", "kind": link["kind"], "component": other}
                for other in mine for link in other["links"] if link["to"] == component_id]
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
    for c in components(org_id):
        if c["type"] not in ("repository", "scaleout"):
            continue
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
