"""Organization-scoped reads shared by the protection screens and the reports."""

from datetime import datetime, timedelta, timezone

from . import db

ORDER = ("unprotected", "rpo_breached", "backup_failed", "no_recovery_point", "disabled", "at_risk", "stale",
         "unknown", "healthy")
FILTERS = ("site", "source", "kind", "criticality", "asset")


def assets(org_id, filters=None):
    """Present workloads, worst first. filters: any of FILTERS, matched exactly."""
    rows = db.all_rows(
        "select x.*, a.name as agent, coalesce(s.name, own.name) as site from asset x "
        "left join agent a on a.id = x.agent_id left join site s on s.id = a.site_id "
        "left join site own on own.id = x.site_id where x.org_id = %s and x.present", org_id)
    names = {}
    for r in db.all_rows("select x.asset_id, j.name from assignment x join asset a on a.id = x.asset_id "
                         "join job j on j.agent_id = a.agent_id and j.source = a.source and j.job_id = x.job_id "
                         "where a.org_id = %s order by j.name", org_id):
        names.setdefault(r["asset_id"], []).append(r["name"])
    last = {r["asset_id"]: r["at"] for r in db.all_rows(
        "select x.asset_id, max(e.ended) as at from assignment x join asset a on a.id = x.asset_id "
        "join execution e on e.agent_id = a.agent_id and e.source = a.source and e.job_id = x.job_id "
        "where a.org_id = %s and e.state in ('success', 'warning') group by x.asset_id", org_id)}
    since = {r["asset_id"]: r["started"] for r in db.all_rows(
        "select asset_id, started from violation where org_id = %s and ended is null", org_id)}
    for row in rows:
        row.pop("org_id"), row.pop("key")
        row["jobs"] = names.get(row["id"], [])
        row["last_success"] = last.get(row["id"])
        row["breached_since"] = since.get(row["id"])
    for key in FILTERS:
        wanted = (filters or {}).get(key)
        if wanted:
            column = "id" if key == "asset" else key
            rows = [r for r in rows if r[column] == wanted]
    critical = ("critical", "high", "standard", "low")
    return sorted(rows, key=lambda r: (ORDER.index(r["state"]), critical.index(r["criticality"]), r["name"].lower()))


def runs(org_id, start, end, filters=None, selected=None):
    """Executions that started in the period. Workload filters narrow them to the jobs of `selected` assets."""
    rows = db.all_rows(
        "select e.*, j.name as job, a.name as agent, s.name as site from execution e join agent a on a.id = e.agent_id "
        "left join site s on s.id = a.site_id left join job j on j.agent_id = e.agent_id and j.source = e.source "
        "and j.job_id = e.job_id where e.org_id = %s and e.started >= %s and e.started < %s order by e.started desc",
        org_id, start, end)
    filters = filters or {}
    for key in ("site", "source"):
        if filters.get(key):
            rows = [r for r in rows if r[key] == filters[key]]
    if any(filters.get(k) for k in ("kind", "criticality", "asset")):
        wanted = {(a["agent_id"], a["source"], r["job_id"]) for a in selected or [] for r in db.all_rows(
            "select job_id from assignment where asset_id = %s", a["id"])}
        rows = [r for r in rows if (r["agent_id"], r["source"], r["job_id"]) in wanted]
    return rows


def violations(org_id, start, end, ids):
    rows = db.all_rows("select * from violation where org_id = %s and started < %s and (ended is null or ended > %s) "
                       "order by started desc", org_id, end, start)
    return [r for r in rows if r["asset_id"] in ids]


def days(org_id, first, last, ids):
    rows = db.all_rows("select asset_id, day, state, rpo_met from protection_day where org_id = %s and day >= %s "
                       "and day <= %s", org_id, first, last)
    return [r for r in rows if r["asset_id"] in ids]


def points(org_id, ids, start=None, limit=5000):
    since = start or datetime(1970, 1, 1, tzinfo=timezone.utc)
    rows = db.all_rows(
        "select p.*, x.name as workload, x.source, x.criticality, x.kind, a.name as agent from recovery_point p "
        "join asset x on x.id = p.asset_id left join agent a on a.id = x.agent_id where p.org_id = %s and x.present "
        "and p.created >= %s order by p.created desc limit %s", org_id, since, limit)
    return [r for r in rows if r["asset_id"] in ids] if ids is not None else rows
