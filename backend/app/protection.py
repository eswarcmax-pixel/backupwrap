"""Store discovered workloads and recovery points, and keep each workload's protection state current."""

from datetime import datetime, timedelta, timezone

from psycopg.types.json import Jsonb

from . import db
from .rules import classify, inventory_only, pick_objective
from .security import new_id

STALE_MINUTES = 15
KEEP_POINTS_DAYS = 400


def text(value, size=300):
    return value[:size] if isinstance(value, str) else ""


def when(value):
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except (AttributeError, ValueError):
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)


def dicts(value, size):
    return [v for v in value[:size] if isinstance(v, dict)] if isinstance(value, list) else []


def store(conn, agent, source, data):
    """Upsert one agent's workloads of one product. Workloads are only marked gone after a complete read."""
    if not isinstance(data, dict) or not data.get("ok"):
        return
    seen = []
    collected = data.get("points_collected") is True
    for item in dicts(data.get("assets"), 5000):
        native = text(item.get("id"), 200)
        if not native:
            continue
        meta = item.get("meta") if isinstance(item.get("meta"), dict) else {}
        meta = {text(k, 40): text(str(v), 300) for k, v in list(meta.items())[:30]}
        key = f"{agent['id']}:{source}:{native}"
        # A workload whose restore points could not be read keeps what was stored and is not judged on it.
        mine = collected and item.get("points_collected") is not False
        row = conn.execute(
            "insert into asset (id, org_id, key, agent_id, source, native_id, name, kind, platform, meta, "
            "points_collected) values (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s) on conflict (org_id, key) "
            "do update set name = excluded.name, kind = excluded.kind, platform = excluded.platform, "
            "meta = excluded.meta, points_collected = excluded.points_collected, present = true, "
            "last_seen = now() returning id",
            (new_id(), agent["org_id"], key, agent["id"], source, native, text(item.get("name")) or native,
             text(item.get("kind"), 60), text(item.get("platform"), 60), Jsonb(meta), mine)).fetchone()
        seen.append(row["id"])
        conn.execute("delete from assignment where asset_id = %s", (row["id"],))
        for job_id in (item.get("jobs") or [])[:50]:
            if isinstance(job_id, str) and job_id:
                conn.execute("insert into assignment values (%s, %s) on conflict do nothing", (row["id"], job_id[:200]))
        if not mine:
            continue
        points = []
        for point in dicts(item.get("points"), 100):
            point_id, created = text(point.get("id"), 200), when(point.get("created"))
            if not point_id or not created:
                continue
            points.append(point_id)
            conn.execute(
                "insert into recovery_point (asset_id, point_id, org_id, created, type, backup_id, backup_name, "
                "job_id, repository_id, repository_name, malware, operations) "
                "values (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s) on conflict (asset_id, point_id) "
                "do update set malware = excluded.malware, operations = excluded.operations, "
                "repository_id = excluded.repository_id, repository_name = excluded.repository_name",
                (row["id"], point_id, agent["org_id"], created, text(point.get("type"), 40),
                 text(point.get("backup_id"), 100) or None, text(point.get("backup_name")),
                 text(point.get("job_id"), 200) or None, text(point.get("repository_id"), 100) or None,
                 text(point.get("repository_name")), text(point.get("malware"), 30) or None,
                 [text(o, 60) for o in (point.get("operations") or [])[:20] if isinstance(o, str)]))
        # The agent sends the newest points. Anything newer than the oldest of them, and not sent, is gone.
        if item.get("all_points") is True:
            conn.execute("delete from recovery_point where asset_id = %s and not (point_id = any(%s))", (row["id"], points))
        elif points:
            conn.execute("delete from recovery_point where asset_id = %s and not (point_id = any(%s)) and created >= "
                         "(select min(created) from recovery_point where asset_id = %s and point_id = any(%s))",
                         (row["id"], points, row["id"], points))
        # Points the server still reports are kept however old: an old point is a breach, not an absent one.
        conn.execute("delete from recovery_point where asset_id = %s and created < now() - make_interval(days => %s) "
                     "and not (point_id = any(%s))", (row["id"], KEEP_POINTS_DAYS, points))
    conn.execute("insert into discovery (agent_id, org_id, source, complete, problems, at) values (%s, %s, %s, %s, %s, now()) "
                 "on conflict (agent_id, source) do update set complete = excluded.complete, problems = excluded.problems, at = now()",
                 (agent["id"], agent["org_id"], source, data.get("complete") is True,
                  Jsonb([text(p, 300) for p in (data.get("problems") or [])[:20]])))
    if data.get("complete") is True:
        conn.execute("update asset set present = false where agent_id = %s and source = %s and not (id = any(%s))",
                     (agent["id"], source, seen))


@db.unscoped()
def evaluate(org_id, now=None):
    """Classify every workload, record today's result and open or close RPO violations."""
    now = now or datetime.now(timezone.utc)
    with db.transaction() as conn:
        conn.execute("select 1 from org where id = %s for update", (org_id,))
        query = lambda sql, *p: conn.execute(sql, p).fetchall()
        rules = {(r["scope"], r["value"]): r for r in query(
            "select r.scope, r.value, o.name, o.rpo_hours, o.rto_hours from objective_rule r "
            "join objective o on o.id = r.objective_id where r.org_id = %s", org_id)}
        fresh = {(r["agent_id"], r["source"]) for r in query(
            "select s.agent_id, s.source from server s join agent a on a.id = s.agent_id where s.org_id = %s "
            "and s.ok and s.last_success > now() - make_interval(mins => %s) "
            "and a.last_seen > now() - interval '3 minutes'", org_id, STALE_MINUTES)}
        servers = query("select agent_id, source from server where org_id = %s", org_id)
        complete = {(r["agent_id"], r["source"]) for r in query(
            "select agent_id, source from discovery where org_id = %s and complete "
            "and at > now() - make_interval(mins => 60)", org_id)}
        jobs = {(r["agent_id"], r["source"], r["job_id"]): r for r in query(
            "select agent_id, source, job_id, state from job where org_id = %s", org_id)}
        assigned = {}
        for r in query("select x.asset_id, x.job_id from assignment x join asset a on a.id = x.asset_id "
                       "where a.org_id = %s", org_id):
            assigned.setdefault(r["asset_id"], []).append(r["job_id"])
        latest = {r["asset_id"]: r for r in query(
            "select distinct on (asset_id) asset_id, created, malware from recovery_point where org_id = %s "
            "order by asset_id, created desc", org_id)}
        assets = query("select * from asset where org_id = %s and present", org_id)
        names = {a["name"].lower() for a in assets if a["agent_id"]}
        linked = {a["linked_to"] for a in assets if a["linked_to"]}
        for asset in assets:
            objective = pick_objective(asset, rules)
            rpo = objective["rpo_hours"] if objective else None
            point = latest.get(asset["id"])
            if asset["agent_id"] is None:  # imported from a list of machines
                if asset["linked_to"]:
                    state, reason, met, point = "unknown", "Linked to a discovered workload.", None, None
                else:
                    needed = [(s["agent_id"], s["source"]) for s in servers
                              if not asset["expected_vendor"] or s["source"] == asset["expected_vendor"]]
                    full = bool(needed) and all(k in complete and k in fresh for k in needed)
                    state, reason = inventory_only(candidates=asset["name"].lower() in names, coverage_complete=full)
                    met = None
            else:
                key = (asset["agent_id"], asset["source"])
                mine = [jobs[(*key, j)] for j in assigned.get(asset["id"], []) if (*key, j) in jobs]
                state, reason, met = classify(
                    now, stale=key not in fresh, jobs=mine, points_collected=asset["points_collected"],
                    latest=point["created"] if point else None, rpo_hours=rpo,
                    malware=point["malware"] if point else None)
            conn.execute(
                "update asset set state = %s, reason = %s, rpo_met = %s, latest_point = %s, rpo_hours = %s, "
                "rto_hours = %s, objective = %s, evaluated_at = %s where id = %s",
                (state, reason, met, point["created"] if point else None, rpo,
                 objective["rto_hours"] if objective else None, objective["name"] if objective else None, now, asset["id"]))
            if asset["agent_id"] is None and asset["id"] in linked | ({asset["id"]} if asset["linked_to"] else set()):
                continue
            conn.execute("insert into protection_day (asset_id, org_id, day, state, rpo_met) values (%s, %s, %s, %s, %s) "
                         "on conflict (asset_id, day) do update set state = excluded.state, rpo_met = excluded.rpo_met",
                         (asset["id"], org_id, now.date(), state, met))
            # Unknown is not recovery: a violation closes only when the objective is seen to be met.
            if met is False:
                conn.execute("insert into violation (asset_id, org_id, started) values (%s, %s, %s) "
                             "on conflict (asset_id) where ended is null do nothing", (asset["id"], org_id, now))
            elif met is True:
                conn.execute("update violation set ended = %s where asset_id = %s and ended is null", (now, asset["id"]))


TEMPLATES = (("Platinum", 4, 1), ("Gold", 12, 4), ("Silver", 24, 8), ("Bronze", 72, 24))


def ensure_templates(org_id):
    """Starting points an administrator can edit or delete. None applies until it is assigned."""
    if db.one("select 1 from objective where org_id = %s limit 1", org_id):
        return
    with db.transaction() as conn:
        for name, rpo, rto in TEMPLATES:
            conn.execute("insert into objective (id, org_id, name, rpo_hours, rto_hours) values (%s, %s, %s, %s, %s) "
                         "on conflict do nothing", (new_id(), org_id, name, rpo, rto))


def open_violation_hours(org_id, now):
    return {r["asset_id"]: (now - r["started"]) / timedelta(hours=1) for r in db.all_rows(
        "select asset_id, started from violation where org_id = %s and ended is null", org_id)}
