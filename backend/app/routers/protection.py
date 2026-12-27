"""Protection Center, recovery point inventory, objectives, inventory import and compliance."""

from datetime import date, datetime, timedelta, timezone
from typing import Literal, Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from .. import dataset, db, metrics
from ..audit import audit
from ..deps import admin, tenant
from ..incidents import evaluate as open_incidents
from ..inventory_sources import SOURCES
from ..periods import bounds
from ..protection import ensure_templates, evaluate
from ..security import new_id

router = APIRouter(prefix="/api")
SCOPES = ("default", "site", "kind", "criticality", "asset")


def refresh(org_id):
    """A change to objectives or inventory shows in states and incidents at once, not at the next sync."""
    evaluate(org_id)
    open_incidents(org_id)


def own_asset(org_id, asset_id):
    row = db.one("select * from asset where id = %s and org_id = %s", asset_id, org_id)
    if not row:
        raise HTTPException(404, "Workload not found.")
    return row


@router.get("/protection")
def protection(t=Depends(tenant)):
    org = t["org_id"]
    ensure_templates(org)
    assets = dataset.assets(org)
    return {
        "assets": assets,
        "summary": metrics.summarize(assets),
        "breakdowns": {key: metrics.breakdown(assets, key) for key in ("source", "site", "kind", "criticality")},
        "duplicates": metrics.duplicates(assets),
        "definitions": metrics.DEFINITIONS,
        "objectives": db.all_rows("select id, name, rpo_hours, rto_hours from objective where org_id = %s "
                                  "order by rpo_hours, name", org),
        "rules": db.all_rows("select scope, value, objective_id from objective_rule where org_id = %s "
                             "order by scope, value", org),
        "sites": db.all_rows("select id, name from site where org_id = %s order by name", org),
        "discovery": db.all_rows("select d.source, d.complete, d.problems, d.at, a.name as agent from discovery d "
                                 "join agent a on a.id = d.agent_id where d.org_id = %s order by a.name, d.source", org),
    }


@router.get("/protection/assets/{asset_id}")
def asset(asset_id: str, t=Depends(tenant)):
    org = t["org_id"]
    own_asset(org, asset_id)
    found = next((a for a in dataset.assets(org) if a["id"] == asset_id), None)
    if not found:
        raise HTTPException(404, "The backup server no longer reports this workload.")
    key = (found["agent_id"], found["source"])
    jobs = db.all_rows("select j.job_id, j.name, j.type, j.state, j.raw_status, j.last_run, j.next_run, j.repository_id "
                       "from assignment x join job j on j.job_id = x.job_id and j.agent_id = %s and j.source = %s "
                       "where x.asset_id = %s order by j.name", *key, asset_id)
    job_ids = [j["job_id"] for j in jobs]
    executions = db.all_rows(
        "select e.job_id, e.run_id, e.state, e.raw_status, e.started, e.ended, e.message from execution e "
        "where e.agent_id = %s and e.source = %s and e.job_id = any(%s) order by e.started desc nulls last limit 50",
        *key, job_ids)
    points = db.all_rows("select * from recovery_point where asset_id = %s and org_id = %s order by created desc "
                         "limit 200", asset_id, org)
    repositories = list({p["repository_id"] for p in points if p["repository_id"]} |
                        {j["repository_id"] for j in jobs if j["repository_id"]})
    components = db.all_rows(
        "select component_id, name, type, status from component where org_id = %s and agent_id = %s and source = %s "
        "and present and split_part(component_id, ':', 2) = any(%s)", org, *key, repositories)
    return {
        "asset": found, "jobs": jobs, "executions": executions, "points": points, "infrastructure": components,
        "violations": db.all_rows("select started, ended from violation where asset_id = %s order by started desc "
                                  "limit 50", asset_id),
        "history": db.all_rows("select day, state, rpo_met from protection_day where asset_id = %s "
                               "order by day desc limit 90", asset_id),
        "incidents": db.all_rows("select title, severity, opened_at, resolved_at, acknowledged_by from incident "
                                 "where org_id = %s and component_id = %s order by opened_at desc limit 50",
                                 org, f"asset:{asset_id}"),
        "candidates": db.all_rows(
            "select x.id, x.name, x.source, a.name as agent from asset x join agent a on a.id = x.agent_id where "
            "x.org_id = %s and x.present and lower(x.name) = lower(%s)", org, found["name"]
        ) if not found["agent_id"] else [],
        "audit": db.all_rows("select at, actor, action, outcome, detail from audit_event where org_id = %s and "
                             "target = %s order by at desc limit 50", org, f"workload {asset_id}") if t["principal"].can("audit.view") else [],
    }


class AssetChange(BaseModel):
    criticality: Optional[Literal["critical", "high", "standard", "low"]] = None
    owner: Optional[str] = Field(default=None, max_length=120)
    linked_to: Optional[str] = Field(default=None, max_length=64)


@router.put("/protection/assets/{asset_id}")
def change_asset(asset_id: str, body: AssetChange, t=Depends(admin)):
    org = t["org_id"]
    row = own_asset(org, asset_id)
    sent = body.model_dump(exclude_unset=True)
    if "linked_to" in sent:
        if row["agent_id"]:
            raise HTTPException(400, "Only an imported machine can be linked to a discovered one.")
        if body.linked_to:
            target = own_asset(org, body.linked_to)
            if not target["agent_id"]:
                raise HTTPException(400, "Link to a workload discovered on a backup server.")
            db.run("update asset set criticality = %s, owner = %s where id = %s",
                   row["criticality"], row["owner"], target["id"])
        db.run("update asset set linked_to = %s where id = %s", body.linked_to or None, asset_id)
    if body.criticality:
        db.run("update asset set criticality = %s where id = %s", body.criticality, asset_id)
    if body.owner is not None:
        db.run("update asset set owner = %s where id = %s", body.owner.strip(), asset_id)
    audit(org, t["user"]["email"], "workload.change", f"workload {asset_id}", detail=f"{row['name']}: {sent}")
    refresh(org)
    return {"ok": True}


@router.get("/recovery-points")
def recovery_points(t=Depends(tenant)):
    rows = dataset.points(t["org_id"], None, limit=5000)
    for row in rows:
        row.pop("org_id")
    return {"points": rows, "limit": 5000}


class Objective(BaseModel):
    name: str = Field(min_length=1, max_length=60)
    rpo_hours: int = Field(ge=1, le=8760)
    rto_hours: Optional[int] = Field(default=None, ge=1, le=8760)


@router.post("/objectives")
def add_objective(body: Objective, t=Depends(admin)):
    row = db.one("insert into objective (id, org_id, name, rpo_hours, rto_hours) values (%s, %s, %s, %s, %s) "
                 "on conflict (org_id, name) do update set rpo_hours = excluded.rpo_hours, rto_hours = excluded.rto_hours "
                 "returning id", new_id(), t["org_id"], body.name.strip(), body.rpo_hours, body.rto_hours)
    audit(t["org_id"], t["user"]["email"], "objective.save", body.name, detail=f"RPO {body.rpo_hours}h")
    refresh(t["org_id"])
    return {"id": row["id"]}


@router.delete("/objectives/{objective_id}")
def remove_objective(objective_id: str, t=Depends(admin)):
    row = db.one("delete from objective where id = %s and org_id = %s returning name", objective_id, t["org_id"])
    if not row:
        raise HTTPException(404, "Objective not found.")
    audit(t["org_id"], t["user"]["email"], "objective.remove", row["name"])
    refresh(t["org_id"])
    return {"ok": True}


class Rule(BaseModel):
    scope: Literal["default", "site", "kind", "criticality", "asset"]
    value: str = Field(default="", max_length=120)
    objective_id: str = Field(default="", max_length=64)  # empty removes the rule


@router.put("/objective-rules")
def set_rule(body: Rule, t=Depends(admin)):
    org, value = t["org_id"], "" if body.scope == "default" else body.value
    if body.scope != "default" and not value:
        raise HTTPException(400, "Choose what the objective applies to.")
    if body.scope == "asset":
        own_asset(org, value)
    if not body.objective_id:
        db.run("delete from objective_rule where org_id = %s and scope = %s and value = %s", org, body.scope, value)
    elif not db.one("select 1 from objective where id = %s and org_id = %s", body.objective_id, org):
        raise HTTPException(404, "Objective not found.")
    else:
        db.run("insert into objective_rule (org_id, scope, value, objective_id) values (%s, %s, %s, %s) "
               "on conflict (org_id, scope, value) do update set objective_id = excluded.objective_id",
               org, body.scope, value, body.objective_id)
    audit(org, t["user"]["email"], "objective.assign", f"{body.scope} {value}".strip(), detail=body.objective_id or "removed")
    refresh(org)
    return {"ok": True}


class Import(BaseModel):
    source: str = "csv"
    content: str = Field(max_length=1_000_000)
    preview: bool = True


@router.post("/inventory/import")
def import_inventory(body: Import, t=Depends(admin)):
    org = t["org_id"]
    if body.source not in SOURCES:
        raise HTTPException(400, "That inventory source is not implemented.")
    try:
        rows, problems = SOURCES[body.source].parse(body.content)
    except ValueError as err:
        raise HTTPException(400, str(err)) from None
    if body.preview:
        return {"rows": rows[:100], "count": len(rows), "problems": problems[:50]}
    with db.transaction() as conn:
        sites = {r["name"].lower(): r["id"] for r in conn.execute("select id, name from site where org_id = %s", (org,))}
        for row in rows:
            site_id = sites.get(row["site"].lower())
            if row["site"] and not site_id:
                site_id = sites[row["site"].lower()] = new_id()
                conn.execute("insert into site (id, org_id, name) values (%s, %s, %s)", (site_id, org, row["site"]))
            # Re-importing the same name and site updates that row; it never touches discovered workloads.
            conn.execute(
                "insert into asset (id, org_id, key, source, native_id, name, kind, site_id, criticality, owner, "
                "expected_vendor) values (%s, %s, %s, 'import', %s, %s, %s, %s, %s, %s, %s) on conflict (org_id, key) "
                "do update set kind = excluded.kind, criticality = excluded.criticality, owner = excluded.owner, "
                "expected_vendor = excluded.expected_vendor, present = true, last_seen = now()",
                (new_id(), org, f"import:{body.source}:{row['name'].lower()}|{row['site'].lower()}", row["name"],
                 row["name"], row["kind"], site_id, row["criticality"], row["owner"], row["expected_vendor"]))
    audit(org, t["user"]["email"], "inventory.import", body.source, detail=f"{len(rows)} rows, {len(problems)} skipped")
    refresh(org)
    return {"count": len(rows), "problems": problems[:50]}


@router.delete("/inventory/imported/{asset_id}")
def remove_imported(asset_id: str, t=Depends(admin)):
    row = db.one("delete from asset where id = %s and org_id = %s and agent_id is null returning name",
                 asset_id, t["org_id"])
    if not row:
        raise HTTPException(404, "Imported machine not found.")
    audit(t["org_id"], t["user"]["email"], "inventory.remove", f"workload {asset_id}", detail=row["name"])
    refresh(t["org_id"])
    return {"ok": True}


@router.get("/compliance")
def compliance(first: date, last: date, tz: str = "UTC", site: str = "", source: str = "", criticality: str = "",
               kind: str = "", t=Depends(tenant)):
    org = t["org_id"]
    if last < first or last - first > timedelta(days=366):
        raise HTTPException(400, "Choose a period of at most a year.")
    try:
        start, end = bounds(first, last, tz)
    except ValueError as err:
        raise HTTPException(400, str(err)) from None
    filters = {"site": site, "source": source, "criticality": criticality, "kind": kind}
    assets = dataset.assets(org, filters)
    ids = {a["id"] for a in assets}
    violations = dataset.violations(org, start, end, ids)
    count, seconds = metrics.violation_overlap(violations, start, min(end, datetime.now(timezone.utc)))
    names = {a["id"]: a for a in assets}
    return {
        "assets": assets,
        "summary": {**metrics.summarize(assets), **metrics.runs_summary(dataset.runs(org, start, end, filters, assets)),
                    "violations": count, "violation_seconds": seconds},
        "trend": metrics.trend(dataset.days(org, first, last, ids)),
        "breakdowns": {key: metrics.breakdown(assets, key) for key in ("source", "site", "kind")},
        "violations": [{"asset_id": v["asset_id"], "name": names[v["asset_id"]]["name"],
                        "criticality": names[v["asset_id"]]["criticality"], "started": v["started"], "ended": v["ended"]}
                       for v in violations[:200]],
        "incidents": db.all_rows("select id, title, severity, opened_at, component_id from incident where org_id = %s "
                                 "and resolved_at is null and component_id like 'asset:%%' order by severity, opened_at",
                                 org),
        "definitions": metrics.DEFINITIONS,
    }
