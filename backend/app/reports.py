"""Report templates. A report is {title, period, summary, columns, rows, chart, notes}, the same for every format."""

from datetime import datetime, timedelta, timezone

from . import dataset, db, metrics
from .terms import action_label, component_name, term
from .forecast import forecast
from .incidents import history, size
from .periods import bounds, zone
from .rules import missed

TEMPLATES = (  # key, group, title
    ("daily_summary", "Operational", "Daily backup summary"), ("failed", "Operational", "Failed backups"),
    ("warnings", "Operational", "Warnings and exceptions"), ("running", "Operational", "Running and pending"),
    ("durations", "Operational", "Run duration"), ("protection", "Operational", "Protection status"),
    ("missing", "Operational", "Missing backups"),
    ("infra_health", "Infrastructure", "Infrastructure health"), ("capacity", "Infrastructure", "Storage capacity"),
    ("growth", "Infrastructure", "Capacity growth and forecast"),
    ("rpo", "Compliance", "RPO compliance"), ("sla", "Compliance", "SLA compliance"),
    ("unprotected", "Compliance", "Unprotected and unknown workloads"), ("critical", "Compliance", "Critical workloads"),
    ("recovery_points", "Compliance", "Restore point availability"), ("trend", "Compliance", "Historical compliance"),
    ("executive", "Management", "Executive summary"), ("weekly_operations", "Management", "Weekly operations"),
    ("monthly_compliance", "Management", "Monthly compliance"), ("by_site", "Management", "Site comparison"),
    ("by_vendor", "Management", "Vendor comparison"), ("risk", "Management", "Risks and alerts"),
)
TITLES = {key: title for key, _, title in TEMPLATES}
MAX_ROWS = 5000


def percent(value):
    return "—" if value is None else f"{value:g}%"


def duration(seconds):
    if seconds is None:
        return "—"
    hours, rest = divmod(int(seconds), 3600)
    return f"{hours}h {rest // 60:02}m" if hours else f"{rest // 60}m {rest % 60:02}s"


class Context:
    def __init__(self, org_id, first, last, tz_name, filters):
        self.org_id, self.first, self.last, self.filters = org_id, first, last, filters or {}
        self.tz = zone(tz_name)
        self.start, self.end = bounds(first, last, tz_name)
        self.until = min(self.end, datetime.now(timezone.utc))  # nothing is measured into the future
        self.assets = dataset.assets(org_id, self.filters)
        self.ids = {a["id"] for a in self.assets}
        self.runs = dataset.runs(org_id, self.start, self.end, self.filters, self.assets)

    def at(self, value):
        return value.astimezone(self.tz).strftime("%Y-%m-%d %H:%M") if value else "—"


def _summary(c, *keys):
    now = metrics.summarize(c.assets)
    now.update(metrics.runs_summary(c.runs))
    count, seconds = metrics.violation_overlap(dataset.violations(c.org_id, c.start, c.end, c.ids), c.start, c.until)
    now.update(violations=count, violation_time=duration(seconds))
    labels = {"workloads": "Workloads", "protected": "Protected", "unprotected": "Confirmed unprotected",
              "unknown": "Unknown or stale", "at_risk": "Need attention", "coverage": "Protection coverage",
              "rpo_compliance": "RPO compliance", "rp_availability": "Restore point availability",
              "critical_at_risk": "Critical workloads at risk", "runs": "Finished runs", "failed": "Failed runs",
              "success_rate": "Success rate", "mean_duration": "Mean duration",
              "repeated_failures": "Jobs failing 3 times or more", "violations": "RPO violations",
              "violation_time": "Time in violation"}
    percents = ("coverage", "rpo_compliance", "rp_availability", "success_rate")
    return [{"label": labels[k], "value": percent(now[k]) if k in percents else duration(now[k]) if k == "mean_duration"
             else str(now[k]), "definition": metrics.DEFINITIONS.get("violations" if k == "violation_time" else k, "")}
            for k in keys]


def _runs(c, states):
    rows = [[r["job"] or r["job_id"], r["source"].title(), r["site"] or "—", r["state"].title(), c.at(r["started"]),
             duration((r["ended"] - r["started"]).total_seconds() if r["ended"] and r["started"] else None),
             r["message"] or ""] for r in c.runs if states is None or r["state"] in states]
    return ["Backup job", "Vendor", "Site", "Result", "Started", "Duration", "Vendor message"], rows


def _workloads(c, assets):
    rows = [[a["name"], a["kind"], a["source"].title() if a["agent_id"] else "Imported", a["site"] or "—",
             a["criticality"].title(), a["state"].replace("_", " ").title(), c.at(a["latest_point"]),
             f"{a['rpo_hours']}h" if a["rpo_hours"] else "—", a["reason"]] for a in assets]
    return ["Workload", "Type", "Source", "Site", "Criticality", "Protection", "Newest restore point", "RPO",
            "Why"], rows


def _objectives(c):
    """Per workload: objective, violations in the period and missed intervals."""
    violations = dataset.violations(c.org_id, c.start, c.end, c.ids)
    points = {}
    for p in dataset.points(c.org_id, c.ids, c.start - timedelta(days=35), limit=100000):
        points.setdefault(p["asset_id"], []).append(p["created"])
    rows = []
    for a in metrics.countable(c.assets):
        count, seconds = metrics.violation_overlap([v for v in violations if v["asset_id"] == a["id"]], c.start, c.until)
        met = {True: "Met", False: "Breached", None: "Not judged"}[a["rpo_met"]]
        rows.append([a["name"], a["objective"] or "None", f"{a['rpo_hours']}h" if a["rpo_hours"] else "—", met,
                     count, duration(seconds) if count else "—",
                     missed(points.get(a["id"], []), a["rpo_hours"], c.start, c.until) if a["points_collected"] else "—",
                     f"{a['rto_hours']}h" if a["rto_hours"] else "—"])
    return ["Workload", "Objective", "RPO", "Now", "Violations", "Time in violation", "Missed intervals",
            "Target RTO"], rows


def _trend(c):
    series = metrics.trend(dataset.days(c.org_id, c.first, c.last, c.ids))
    rows = [[d["day"], percent(d["compliance"]), d["met"], d["judged"]] for d in series]
    return ["Day", "RPO compliance", "Met", "Judged"], rows, [(d["day"][5:], d["compliance"]) for d in series]


def _breakdown(c, key, label):
    rows = [[g["name"].title() if key == "source" else g["name"], g["workloads"], g["protected"], g["unprotected"],
             g["at_risk"], g["unknown"], percent(g["coverage"]), percent(g["rpo_compliance"])]
            for g in metrics.breakdown(c.assets, key)]
    return [label, "Workloads", "Protected", "Unprotected", "Need attention", "Unknown", "Coverage", "RPO compliance"], rows


def _infrastructure(c, template):
    rows = db.all_rows("select c.*, a.name as agent, s.name as site from component c join agent a on a.id = c.agent_id "
                       "left join site s on s.id = a.site_id where c.org_id = %s and c.present order by c.type, c.name",
                       c.org_id)
    rows = [r for r in rows if all(not c.filters.get(k) or r[k] == c.filters[k] for k in ("site", "source"))]
    if template == "infra_health":
        return ["Component", "Type", "Vendor", "Site", "Health", "Vendor status", "Last read"], [
            [r["name"], component_name(r["type"], r["source"]), r["source"].title(), r["site"] or "—", r["status"].title(), r["raw_status"],
             c.at(r["last_seen"])] for r in rows]
    stores = [r for r in rows if r["total_bytes"]]
    if template == "capacity":
        return ["Backup repository", "Vendor", "Site", "Total", "Free", "Used"], [
            [r["name"], r["source"].title(), r["site"] or "—", size(r["total_bytes"]), size(r["free_bytes"]),
             percent(int(1000 * (r["total_bytes"] - r["free_bytes"]) / r["total_bytes"]) / 10)] for r in stores]
    series = history(c.org_id)
    out = []
    for r in stores:
        estimate = forecast(series.get((r["agent_id"], r["source"], r["component_id"]), []), r["total_bytes"])
        out.append([r["name"], r["source"].title(), size(r["total_bytes"]), estimate["observations"],
                    estimate["days_to_full"] if estimate["days_to_full"] is not None else "Not forecast",
                    estimate["confidence"] or "—"])
    return ["Backup repository", "Vendor", "Total", "Days of readings", "Days to full", "Confidence"], out


def build(org_id, org_name, template, first, last, tz_name="UTC", filters=None):
    if template not in TITLES:
        raise ValueError("Unknown report template.")
    c = Context(org_id, first, last, tz_name, filters)
    chart, notes = [], []
    protection = ("workloads", "protected", "unprotected", "unknown", "coverage", "rpo_compliance")
    operations = ("runs", "failed", "success_rate", "mean_duration", "repeated_failures")
    summary = protection
    if template in ("daily_summary", "weekly_operations"):
        summary, (columns, rows) = operations, _runs(c, None)
    elif template == "failed":
        summary, (columns, rows) = operations, _runs(c, ("failed",))
    elif template == "warnings":
        summary, (columns, rows) = operations, _runs(c, ("warning", "unknown"))
    elif template == "durations":
        summary, (columns, rows) = operations, _runs(c, ("success", "warning", "failed"))
        rows.sort(key=lambda r: r[4], reverse=True)
        notes.append("Throughput is not shown: the connectors do not collect data sizes per run.")
    elif template == "running":
        summary = ()
        columns = ["What", "Name", "Status", "Since"]
        rows = [[term("job_run", r["source"]), r["job"] or r["job_id"], "Running", c.at(r["started"])] for r in c.runs if r["state"] == "running"]
        rows += [["Operation", f"{action_label(r['action'], r['source'])} · {r['job_name']}", r["status"].title(), c.at(r["created_at"])]
                 for r in db.all_rows("select * from action_request where org_id = %s and status in "
                                      "('requested', 'authorized', 'queued', 'dispatched', 'accepted', 'running') "
                                      "order by created_at desc", org_id)]
        notes.append("Shows the state at the time of generation.")
    elif template == "protection":
        columns, rows = _workloads(c, c.assets)
    elif template == "missing":
        columns, rows = _workloads(c, [a for a in c.assets if a["state"] in
                                       ("unprotected", "no_recovery_point", "rpo_breached", "backup_failed")])
    elif template in ("infra_health", "capacity", "growth"):
        summary, (columns, rows) = (), _infrastructure(c, template)
        notes.append("Infrastructure reports show current readings; the date range and workload filters do not apply.")
        if template == "infra_health":
            notes.append("Availability over time is not calculated.")
    elif template in ("rpo", "sla"):
        summary = ("rpo_compliance", "violations", "violation_time", "success_rate") if template == "sla" else (
            "rpo_compliance", "violations", "violation_time")
        columns, rows = _objectives(c)
        notes.append("Actual recovery time is not reported because no restores are recorded.")
    elif template == "unprotected":
        columns, rows = _workloads(c, [a for a in metrics.countable(c.assets)
                                       if a["state"] in ("unprotected", "unknown", "stale")])
    elif template == "critical":
        columns, rows = _workloads(c, [a for a in c.assets if a["criticality"] == "critical"])
    elif template == "recovery_points":
        summary = ("rp_availability", "protected", "workloads")
        columns = ["Workload", "Created", "Type", "Vendor", "Repository", "Malware status"]
        rows = [[p["workload"], c.at(p["created"]), p["type"], p["source"].title(), p["repository_name"] or "—",
                 p["malware"] or "Not reported"] for p in dataset.points(org_id, c.ids, c.start) if p["created"] < c.end]
    elif template in ("trend", "monthly_compliance"):
        summary = ("rpo_compliance", "coverage", "violations", "violation_time", "success_rate")
        columns, rows, chart = _trend(c)
    elif template == "by_site":
        columns, rows = _breakdown(c, "site", "Site")
    elif template == "by_vendor":
        columns, rows = _breakdown(c, "source", "Vendor")
    elif template == "executive":
        summary = protection + ("critical_at_risk", "success_rate", "violations")
        columns, rows = _breakdown(c, "criticality", "Criticality")
        chart = _trend(c)[2]
    else:  # risk
        summary = ("at_risk", "critical_at_risk", "unprotected", "violations")
        columns = ["Severity", "Alert", "Detail", "Opened", "Acknowledged"]
        rows = [[r["severity"].title(), r["title"], r["detail"], c.at(r["opened_at"]),
                 r["acknowledged_by"] or "No"] for r in db.all_rows(
            "select * from incident where org_id = %s and opened_at < %s and (resolved_at is null or resolved_at > %s) "
            "order by severity, opened_at desc", org_id, c.end, c.start)]
        notes.append("Alerts are organization wide; workload filters do not apply to them.")
    if len(rows) > MAX_ROWS:
        notes.append(f"Only the first {MAX_ROWS} of {len(rows)} rows are included.")
        rows = rows[:MAX_ROWS]
    servers = db.all_rows("select s.source, s.last_success, a.name as agent from server s join agent a "
                          "on a.id = s.agent_id where s.org_id = %s order by a.name, s.source", org_id)
    freshness = [f"{s['source'].title()} at {s['agent']}: last read {c.at(s['last_success'])}" for s in servers]
    notes += [
        "Protection states and coverage are as of generation time; run figures cover the period.",
        "Daily history exists only from when BackupWrap started recording it.",
        "Commvault restore points are not collected, so Commvault workloads cannot be judged against objectives.",
    ]
    return {"template": template, "title": TITLES[template], "organization": org_name,
            "period": f"{first} to {last} ({tz_name})", "generated": c.at(datetime.now(timezone.utc)) + f" {tz_name}",
            "filters": {k: v for k, v in c.filters.items() if v}, "summary": _summary(c, *summary) if summary else [],
            "columns": columns, "rows": rows, "chart": chart, "freshness": freshness, "notes": notes}
