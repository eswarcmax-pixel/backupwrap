"""Report center: templates, preview, export, saved configurations and schedules."""

from datetime import date, datetime, timedelta, timezone
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Response
from psycopg.types.json import Jsonb
from pydantic import BaseModel, Field

from .. import dataset, db, delivery, export, reports
from ..audit import audit
from ..deps import admin, tenant
from ..periods import next_run, zone
from ..security import limit, new_id

router = APIRouter(prefix="/api")
FILTERS = dataset.FILTERS


class Request(BaseModel):
    template: str = Field(max_length=40)
    first: date
    last: date
    tz: str = Field(default="UTC", max_length=64)
    filters: dict[str, str] = {}


def build(t, body):
    if body.last < body.first or body.last - body.first > timedelta(days=366):
        raise HTTPException(400, "Choose a period of at most a year.")
    filters = {k: v[:120] for k, v in body.filters.items() if k in FILTERS and v}
    try:
        return reports.build(t["org_id"], t["org_name"], body.template, body.first, body.last, body.tz, filters)
    except ValueError as err:
        raise HTTPException(400, str(err)) from None


@router.get("/report-center")
def report_center(t=Depends(tenant)):
    org = t["org_id"]
    return {
        "templates": [{"key": k, "group": g, "title": title} for k, g, title in reports.TEMPLATES],
        "saved": db.all_rows("select id, name, settings from report_config where org_id = %s and user_id = %s "
                             "order by name", org, t["user"]["id"]),
        "schedules": db.all_rows("select id, name, template, frequency, hour, day, timezone, format, recipients, "
                                 "enabled, next_run, filters from report_schedule where org_id = %s order by name",
                                 org) if t["principal"].can("reports.schedule") else [],
        "deliveries": db.all_rows("select d.id, s.name, d.period, d.status, d.attempts, d.error, d.created_at, "
                                  "d.sent_at from report_delivery d join report_schedule s on s.id = d.schedule_id "
                                  "where d.org_id = %s order by d.created_at desc limit 100", org) if t["principal"].can("reports.schedule") else [],
        "members": sorted(delivery.members(org)) if t["principal"].can("reports.schedule") else [],
        "email_configured": delivery.configured(),
    }


@router.post("/report-center/preview")
def preview(body: Request, t=Depends(tenant)):
    report = build(t, body)
    return {**report, "total": len(report["rows"]), "rows": report["rows"][:200]}


@router.post("/report-center/export")
def download(body: Request, format: Literal["csv", "xlsx", "pdf"] = "csv", t=Depends(tenant)):
    limit(f"export:{t['user']['id']}", 30, 300)
    content = export.render(build(t, body), format)
    audit(t["org_id"], t["user"]["email"], "report.export", body.template, detail=f"{format}, {body.first} to {body.last}")
    return Response(content, media_type=export.TYPES[format], headers={
        "Content-Disposition": f'attachment; filename="backupwrap-{body.template}-{body.first}.{format}"'})


class Saved(BaseModel):
    name: str = Field(min_length=1, max_length=60)
    settings: dict[str, str]


@router.post("/report-center/saved")
def save(body: Saved, t=Depends(tenant)):
    settings = {k[:40]: v[:120] for k, v in list(body.settings.items())[:12]}
    db.run("insert into report_config (id, org_id, user_id, name, settings) values (%s, %s, %s, %s, %s) "
           "on conflict (org_id, user_id, name) do update set settings = excluded.settings",
           new_id(), t["org_id"], t["user"]["id"], body.name.strip(), Jsonb(settings))
    return {"ok": True}


@router.delete("/report-center/saved/{config_id}")
def forget(config_id: str, t=Depends(tenant)):
    db.run("delete from report_config where id = %s and org_id = %s and user_id = %s",
           config_id, t["org_id"], t["user"]["id"])
    return {"ok": True}


class Schedule(BaseModel):
    name: str = Field(min_length=1, max_length=60)
    template: str = Field(max_length=40)
    frequency: Literal["daily", "weekly", "monthly", "custom"]
    hour: int = Field(ge=0, le=23)
    day: int = Field(default=0, ge=0, le=365)  # weekday, day of month, or every n days
    timezone: str = Field(max_length=64)
    format: Literal["csv", "xlsx", "pdf"]
    recipients: list[str] = Field(min_length=1, max_length=20)
    filters: dict[str, str] = {}


@router.post("/report-center/schedules")
def add_schedule(body: Schedule, t=Depends(admin)):
    org = t["org_id"]
    if body.template not in reports.TITLES:
        raise HTTPException(400, "Unknown report template.")
    recipients = sorted({r.strip().lower() for r in body.recipients if r.strip()})
    outside = [r for r in recipients if r not in delivery.members(org)]
    if outside or not recipients:
        raise HTTPException(400, "Reports are only sent to members of this organization. Add them under Users & Roles first.")
    if body.frequency == "custom" and body.day < 1:
        raise HTTPException(400, "Say every how many days.")
    try:
        zone(body.timezone)
        first_run = next_run(datetime.now(timezone.utc), body.frequency, body.hour, body.day, body.timezone)
    except ValueError as err:
        raise HTTPException(400, str(err)) from None
    db.run("insert into report_schedule (id, org_id, name, template, filters, frequency, hour, day, timezone, format, "
           "recipients, next_run, created_by) values (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)",
           new_id(), org, body.name.strip(), body.template,
           Jsonb({k: v[:120] for k, v in body.filters.items() if k in FILTERS and v}), body.frequency, body.hour,
           body.day, body.timezone, body.format, recipients, first_run, t["user"]["email"])
    audit(org, t["user"]["email"], "report.schedule", body.name, detail=", ".join(recipients))
    return {"next_run": first_run}


@router.delete("/report-center/schedules/{schedule_id}")
def remove_schedule(schedule_id: str, t=Depends(admin)):
    row = db.one("delete from report_schedule where id = %s and org_id = %s returning name", schedule_id, t["org_id"])
    if not row:
        raise HTTPException(404, "Schedule not found.")
    audit(t["org_id"], t["user"]["email"], "report.unschedule", row["name"])
    return {"ok": True}


@router.post("/report-center/schedules/{schedule_id}/send")
def send_now(schedule_id: str, t=Depends(admin)):
    """Queue the last complete period now, for checking that delivery works."""
    org = t["org_id"]
    if not db.run("update report_schedule set next_run = now() where id = %s and org_id = %s", schedule_id, org):
        raise HTTPException(404, "Schedule not found.")
    db.run("delete from report_delivery where schedule_id = %s and org_id = %s and status in ('failed', 'not_sent')",
           schedule_id, org)
    delivery.run()
    return {"ok": True}
