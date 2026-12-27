"""Turn current conditions into incidents: one open incident per condition, resolved when it clears."""

from . import db
from . import vault
from .alerts import post_webhook
from .forecast import anomaly, forecast
from .security import new_id

STALE_MINUTES = 15
QUIET_HOURS = 24  # after someone resolves an incident by hand, do not reopen it at once


def size(value):
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if abs(value) < 1024 or unit == "TB":
            return f"{value:.1f} {unit}" if unit != "B" else f"{int(value)} B"
        value /= 1024


def history(org_id, days=90):
    """{(agent_id, source, component_id): [(at, used_bytes)]}"""
    series = {}
    for row in db.all_rows("select agent_id, source, component_id, hour, total_bytes - free_bytes as used "
                           "from capacity_snapshot where org_id = %s and hour > now() - make_interval(days => %s) "
                           "order by hour", org_id, days):
        series.setdefault((row["agent_id"], row["source"], row["component_id"]), []).append((row["hour"], row["used"]))
    return series


def settings(org_id):
    row = db.one("select * from storage_setting where org_id = %s", org_id)
    return row or {"warning_percent": 80, "critical_percent": 90, "forecast_days": 30, "escalate_hours": 4}


def conditions(org_id):
    """Everything that is wrong right now, as {key: incident fields}."""
    found = {}

    def add(key, kind, severity, title, detail="", agent_id=None, source=None, component_id=None):
        found[key] = {"kind": kind, "severity": severity, "title": title, "detail": detail,
                      "agent_id": agent_id, "source": source, "component_id": component_id}

    offline = set()
    paused = {(r["data_agent_id"], r["vendor"]) for r in db.all_rows(
        "select data_agent_id, vendor from connection where org_id = %s and paused", org_id)}
    for agent in db.all_rows("select id, name, parent_id from agent where org_id = %s and last_seen is not null "
                             "and last_seen < now() - interval '3 minutes'", org_id):
        offline.add(agent["id"])
        if not agent["parent_id"]:  # its connections would only repeat the same news
            add(f"agent:{agent['id']}", "agent_offline", "critical", f"Agent “{agent['name']}” is offline",
                "Everything it reports is stale until it reconnects.", agent["id"])
    for server in db.all_rows("select s.*, a.name as agent, s.last_success < now() - make_interval(mins => %s) "
                              "as stale from server s join agent a on a.id = s.agent_id where s.org_id = %s",
                              STALE_MINUTES, org_id):
        if server["agent_id"] in offline or (server["agent_id"], server["source"]) in paused:
            continue
        key = f"{server['agent_id']}:{server['source']}"
        name = f"{server['source'].title()} at {server['agent']}"
        if not server["ok"]:
            add(f"server:{key}", "server_unreachable", "critical", f"Cannot read {name}", server["error"] or "",
                server["agent_id"], server["source"])
        if server["stale"]:
            add(f"stale:{key}", "data_stale", "warning", f"Data from {name} is stale", "No successful read "
                f"for over {STALE_MINUTES} minutes.", server["agent_id"], server["source"])
    limits, series = settings(org_id), history(org_id)
    for c in db.all_rows("select * from component where org_id = %s and present", org_id):
        if c["agent_id"] in offline:
            continue
        key = f"{c['agent_id']}:{c['source']}:{c['component_id']}"
        where = (c["agent_id"], c["source"], c["component_id"])
        if c["status"] == "offline":
            critical = c["type"] in ("repository", "scaleout", "server")
            label = {"scaleout": "Scale-out repository", "protectiongroup": "Protection group"}.get(
                c["type"], c["type"].title())
            add(f"offline:{key}", "component_offline", "critical" if critical else "warning",
                f"{label} “{c['name']}” is offline", c["raw_status"], *where)
        if not c["total_bytes"] or c["type"] != "repository":
            continue
        used = c["total_bytes"] - c["free_bytes"]
        percent = 100 * used / c["total_bytes"]
        if percent >= limits["warning_percent"]:
            level = "critical" if percent >= limits["critical_percent"] else "warning"
            add(f"capacity-{level}:{key}", "capacity", level, f"“{c['name']}” is {percent:.0f}% full",
                f"{size(c['free_bytes'])} free of {size(c['total_bytes'])}.", *where)
        points = series.get(where, [])
        estimate = forecast(points, c["total_bytes"])
        if estimate["days_to_full"] is not None and estimate["days_to_full"] <= limits["forecast_days"]:
            add(f"exhaustion:{key}", "exhaustion", "warning",
                f"“{c['name']}” may be full in about {estimate['days_to_full']} days",
                f"{estimate['confidence'].title()} confidence, from {estimate['observations']} days of readings.",
                *where)
        jump = anomaly(points, c["total_bytes"])
        if jump:
            add(f"growth:{key}", "abnormal_growth", "warning", f"Unusual growth on “{c['name']}”",
                f"{size(jump['bytes'])} in a day; typically {size(jump['usual_bytes'])}.", *where)
    protection_conditions(org_id, offline, add)
    return found


def protection_conditions(org_id, offline, add):
    """One incident per workload problem. An offline agent already has its own incident."""
    critical = ("critical", "high")
    for a in db.all_rows("select * from asset where org_id = %s and present", org_id):
        if a["agent_id"] in offline:
            continue
        level = "critical" if a["criticality"] in critical else "warning"
        name, where = f"“{a['name']}”", (a["agent_id"], a["source"], f"asset:{a['id']}")
        kind, title = {
            "rpo_breached": ("rpo_breach", f"{name} is past its recovery point objective"),
            "no_recovery_point": ("no_recovery_point", f"{name} has no restore point"),
            "unprotected": ("unprotected", f"{name} is not protected"),
            "disabled": ("protection_disabled", f"Protection of {name} is disabled"),
        }.get(a["state"], (None, None))
        if kind:
            add(f"{kind}:{a['id']}", kind, level, title, a["reason"], *where)
        elif a["state"] == "at_risk" and a["rpo_met"] and "objective" in a["reason"]:
            add(f"rpo_near:{a['id']}", "rpo_approaching", "warning", f"{name} is close to its objective", a["reason"], *where)
        elif a["criticality"] in critical and a["state"] in ("backup_failed", "at_risk"):
            add(f"critical:{a['id']}", "critical_workload", "critical", f"Critical workload {name} is at risk", a["reason"], *where)
    for r in db.all_rows(
            "select agent_id, source, job_id, name from job j where org_id = %s and state = 'failed' and "
            "(select count(*) filter (where state = 'failed') = 3 from (select state from execution e where "
            "e.agent_id = j.agent_id and e.source = j.source and e.job_id = j.job_id and e.ended is not null "
            "order by started desc nulls last limit 3) last)", org_id):
        if r["agent_id"] not in offline:
            add(f"repeated:{r['agent_id']}:{r['source']}:{r['job_id']}", "repeated_failure", "critical",
                f"“{r['name']}” failed three times in a row", "", r["agent_id"], r["source"])
    for r in db.all_rows("select d.agent_id, d.source, a.name from discovery d join agent a on a.id = d.agent_id "
                         "where d.org_id = %s and d.at < now() - interval '60 minutes'", org_id):
        if r["agent_id"] not in offline:
            add(f"inventory:{r['agent_id']}:{r['source']}", "stale_inventory", "warning",
                f"Workload inventory from {r['source'].title()} at {r['name']} is stale", "", r["agent_id"], r["source"])


def in_maintenance(windows, item):
    return any((w["agent_id"] in (None, item["agent_id"])) and
               (w["component_id"] in (None, item["component_id"])) for w in windows)


def notify(org_id, incident, prefix):
    setting = db.one("select * from alert_setting where org_id = %s", org_id)
    wanted = setting and (setting["on_failed"] if incident["severity"] == "critical" else setting["on_warning"])
    return bool(wanted) and post_webhook(vault.reveal("webhook", org_id, setting["webhook_url"]) or "", f"{prefix}: {incident['title']}\n{incident['detail']}")


@db.unscoped()
def evaluate(org_id):
    found = conditions(org_id)
    windows = db.all_rows("select * from maintenance_window where org_id = %s and now() between starts_at and ends_at",
                          org_id)
    messages = []
    with db.transaction() as conn:
        conn.execute("select 1 from org where id = %s for update", (org_id,))  # one evaluation at a time
        current = {row["key"]: row for row in conn.execute(
            "select * from incident where org_id = %s and resolved_at is null", (org_id,))}
        for key, row in current.items():
            if key in found:
                conn.execute("update incident set last_seen = now(), title = %s, detail = %s where id = %s",
                             (found[key]["title"], found[key]["detail"], row["id"]))
            elif not in_maintenance(windows, row):
                conn.execute("update incident set resolved_at = now(), resolved_by = 'system' where id = %s",
                             (row["id"],))
        recent = {row["key"] for row in conn.execute(
            "select key from incident where org_id = %s and resolved_by <> 'system' "
            "and resolved_at > now() - make_interval(hours => %s)", (org_id, QUIET_HOURS))}
        for key, item in found.items():
            if key in current or key in recent or in_maintenance(windows, item):
                continue
            conn.execute("insert into incident (id, org_id, key, kind, severity, title, detail, agent_id, source, "
                         "component_id) values (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)",
                         (new_id(), org_id, key, item["kind"], item["severity"], item["title"], item["detail"],
                          item["agent_id"], item["source"], item["component_id"]))
            messages.append((item, "New incident"))
        hours = settings(org_id)["escalate_hours"]
        for row in conn.execute("update incident set escalated_at = now() where org_id = %s and resolved_at is null "
                                "and acknowledged_at is null and escalated_at is null and severity = 'critical' "
                                "and opened_at < now() - make_interval(hours => %s) returning *", (org_id, hours)):
            if not in_maintenance(windows, row):
                messages.append((row, f"Still unacknowledged after {hours} hours"))
    for item, prefix in messages[:20]:  # sent after commit, so a slow webhook holds no lock
        notify(org_id, item, prefix)
