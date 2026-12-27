"""Every protection and compliance figure, with its definition. Pure functions over rows already loaded."""

from .rules import ratio

DEFINITIONS = {
    "workloads": "Workloads discovered on connected backup servers, plus imported machines not linked to one.",
    "protected": "Workloads with at least one recovery point, not stale and not disabled.",
    "unprotected": "Imported machines no backup server holds a backup of, when every relevant server was read completely.",
    "unknown": "Workloads whose protection cannot be judged, including stale ones.",
    "coverage": "Protected ÷ (protected + unprotected + without a recovery point + disabled). Unknown and stale are left out.",
    "rpo_compliance": "Workloads with a recovery point within their objective ÷ workloads where this can be judged.",
    "rp_availability": "Workloads with at least one recovery point ÷ workloads whose recovery points are collected.",
    "success_rate": "Finished runs that succeeded or had warnings ÷ finished runs that succeeded, warned or failed.",
    "mean_duration": "Average of end minus start over finished runs that report both.",
    "violations": "Periods during which a workload was past its recovery point objective, clipped to the report period.",
    "missed": "Whole objective intervals that passed without a recovery point between one point and the next.",
    "rto": "Not measured: BackupWrap records no restores.",
}

AT_RISK = ("rpo_breached", "backup_failed", "no_recovery_point", "disabled", "unprotected", "at_risk")


def countable(assets):
    return [a for a in assets if not a.get("linked_to")]


def is_protected(a):
    return a.get("latest_point") is not None and a["state"] not in ("stale", "disabled", "unprotected")


def summarize(assets):
    assets = countable(assets)
    state = lambda *names: [a for a in assets if a["state"] in names]
    protected = [a for a in assets if is_protected(a)]
    judged = len(protected) + len(state("unprotected", "no_recovery_point", "disabled"))
    objective = [a for a in assets if a["rpo_met"] is not None and a["state"] != "stale"]
    collected = [a for a in assets if a["points_collected"] and a["state"] != "stale"]
    return {
        "workloads": len(assets), "protected": len(protected), "unprotected": len(state("unprotected")),
        "at_risk": len(state(*AT_RISK)), "unknown": len(state("unknown", "stale")),
        "rpo_breached": len(state("rpo_breached")),
        "critical": sum(a["criticality"] == "critical" for a in assets),
        "critical_at_risk": sum(a["criticality"] == "critical" and a["state"] in AT_RISK for a in assets),
        "coverage": ratio(len(protected), judged),
        "rpo_compliance": ratio(sum(a["rpo_met"] for a in objective), len(objective)),
        "rpo_judged": len(objective),
        "rp_availability": ratio(sum(a["latest_point"] is not None for a in collected), len(collected)),
    }


def breakdown(assets, key):
    groups = {}
    for asset in countable(assets):
        groups.setdefault(asset.get(key) or "Not set", []).append(asset)
    return [{"name": name, **summarize(rows)} for name, rows in sorted(groups.items())]


def duplicates(assets):
    """Names seen on more than one backup server. Possibly the same machine; never merged automatically."""
    seen = {}
    for a in countable(assets):
        if a["agent_id"]:
            seen.setdefault(a["name"].lower(), set()).add((a["agent_id"], a["source"]))
    return sorted(name for name, servers in seen.items() if len(servers) > 1)


def runs_summary(runs):
    finished = [r for r in runs if r["state"] in ("success", "warning", "failed")]
    lengths = [(r["ended"] - r["started"]).total_seconds() for r in finished if r["ended"] and r["started"]]
    failures = {}
    for run in finished:
        if run["state"] == "failed":
            key = (run["agent_id"], run["source"], run["job_id"])
            failures[key] = failures.get(key, 0) + 1
    return {"runs": len(finished), "failed": sum(failures.values()),
            "success_rate": ratio(len(finished) - sum(failures.values()), len(finished)),
            "mean_duration": round(sum(lengths) / len(lengths)) if lengths else None,
            "repeated_failures": sum(n >= 3 for n in failures.values())}


def violation_overlap(violations, start, end):
    """(count, total seconds) of violations overlapping the period."""
    total, count = 0, 0
    for v in violations:
        seconds = (min(v["ended"] or end, end) - max(v["started"], start)).total_seconds()
        if seconds > 0:
            total, count = total + seconds, count + 1
    return count, int(total)


def trend(days):
    """RPO compliance per recorded day, from rows of {day, rpo_met}."""
    found = {}
    for row in days:
        if row["rpo_met"] is not None:
            good, total = found.get(row["day"], (0, 0))
            found[row["day"]] = (good + row["rpo_met"], total + 1)
    return [{"day": str(day), "compliance": ratio(good, total), "met": good, "judged": total}
            for day, (good, total) in sorted(found.items())]
