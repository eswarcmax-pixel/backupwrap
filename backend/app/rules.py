"""Protection classification and objective arithmetic. No database access, so it can be tested directly.

State, first rule that applies (see PROTECTION.md):
  stale > unprotected/unknown (inventory only) > disabled > backup_failed/unknown (no recovery point data)
  > no_recovery_point > rpo_breached > backup_failed > at_risk > unknown (no objective) > healthy
"""

from datetime import timedelta

STATES = ("rpo_breached", "backup_failed", "unprotected", "no_recovery_point", "disabled", "at_risk",
          "stale", "unknown", "healthy")
APPROACHING = 0.8  # of the RPO


def classify(now, *, stale, jobs, points_collected, latest, rpo_hours, malware=None):
    """(state, reason, rpo_met) for a discovered workload.

    jobs: [{"state": vendor job state}] for jobs that include it. latest: newest recovery point or None.
    rpo_met is None when it cannot be judged.
    """
    if stale:
        return "stale", "The backup server has not been read recently.", None
    enabled = [j for j in jobs if j["state"] != "disabled"]
    failed = bool(enabled) and any(j["state"] == "failed" for j in enabled)
    if jobs and not enabled:
        return "disabled", "Every job that includes it is disabled.", _met(now, latest, rpo_hours, points_collected)
    if not points_collected:
        if failed:
            return "backup_failed", "The latest run of a job that includes it failed.", None
        return "unknown", "Recovery points are not collected for this vendor.", None
    met = _met(now, latest, rpo_hours, True)
    if latest is None:
        if failed:
            return "backup_failed", "The latest run failed and no recovery point is known.", met
        return "no_recovery_point", "The backup server reports no recovery point for it.", met
    if met is False:
        return "rpo_breached", f"The newest recovery point is older than the {rpo_hours} hour objective.", met
    if failed:
        return "backup_failed", "The latest run of a job that includes it failed.", met
    if not jobs:
        return "at_risk", "It has recovery points but no current job includes it.", met
    if malware in ("Suspicious", "Infected"):
        return "at_risk", f"The newest recovery point is marked {malware.lower()} by the vendor.", met
    if any(j["state"] == "warning" for j in enabled):
        return "at_risk", "The latest run of a job that includes it had warnings.", met
    if rpo_hours and now - latest > timedelta(hours=rpo_hours * APPROACHING):
        return "at_risk", "The newest recovery point is close to the objective's limit.", met
    if not rpo_hours:
        return "unknown", "No protection objective applies to it.", None
    return "healthy", "A recovery point exists within the objective.", met


def _met(now, latest, rpo_hours, points_collected):
    if not rpo_hours or not points_collected:
        return None
    return latest is not None and now - latest <= timedelta(hours=rpo_hours)


def inventory_only(*, candidates, coverage_complete):
    """An imported workload that no discovered workload is linked to."""
    if candidates:
        return "unknown", "A discovered workload has the same name. Link them if they are the same machine."
    if not coverage_complete:
        return "unknown", "Not every backup server can list all it protects, so absence cannot be confirmed."
    return "unprotected", "No connected backup server, all read completely, holds a backup of it."


def pick_objective(asset, rules):
    """The most specific rule wins: workload, criticality, workload type, site, organization default."""
    for scope, value in (("asset", asset["id"]), ("criticality", asset["criticality"]), ("kind", asset["kind"]),
                         ("site", asset["site_id"]), ("default", "")):
        if value is not None and (scope, value) in rules:
            return rules[(scope, value)]
    return None


def missed(points, rpo_hours, start, end):
    """Objective intervals that passed without a recovery point, between start and end.

    For each gap between consecutive points (and from the last one to `end`), one miss per whole RPO
    interval beyond the first. Only gaps starting at a known point are counted.
    """
    inside = sorted(p for p in points if p <= end)
    if not rpo_hours or not inside:
        return 0
    step, total = timedelta(hours=rpo_hours), 0
    for before, after in zip(inside, inside[1:] + [end]):
        if after <= start:
            continue
        gap = after - max(before, start)
        total += max(0, -(-gap // step) - 1)
    return total


def ratio(good, total):
    """Percentage rounded down, so 99.9 is never shown as 100. None when there is nothing to judge."""
    return int(1000 * good / total) / 10 if total else None
