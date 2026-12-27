"""Whether BackupWrap itself is working for this organization: its database, worker, collection and queues."""

import time

from fastapi import APIRouter, Depends

from .. import db, vault
from ..connections import certificate_status
from ..deps import tenant

router = APIRouter(prefix="/api")
STALE_MINUTES = 15


@router.get("/system")
def system(t=Depends(tenant)):
    org = t["org_id"]
    started = time.monotonic()
    db.one("select 1")
    latency = round((time.monotonic() - started) * 1000, 1)
    beat = db.one("select extract(epoch from now() - at)::int as age from heartbeat where name = 'worker'")
    servers = db.all_rows(
        "select a.name as server, s.source, s.ok, s.error, s.last_attempt, s.last_success, s.certificate, "
        "coalesce(s.last_success < now() - make_interval(mins => %s), true) as stale from server s join agent a "
        "on a.id = s.agent_id where a.org_id = %s order by lower(a.name), s.source", STALE_MINUTES, org)
    for server in servers:
        server["certificate"] = certificate_status({"verify_tls": True}, server)
    queue = db.one("select count(*) as open, extract(epoch from now() - min(created_at) "
                   "filter (where status <> 'running'))::int as waiting_seconds from action_request where org_id = %s and status in ('queued', 'dispatched', 'accepted', 'running')",
                   org)
    failed = db.one("select count(*) as n from report_delivery where org_id = %s and status = 'failed' "
                    "and created_at > now() - interval '7 days'", org)["n"]
    agents = db.one("select count(*) filter (where last_seen > now() - interval '3 minutes') as online, "
                    "count(*) as total from agent where org_id = %s", org)
    checks = [
        ("Database", "ok", f"Answered in {latency} ms."),
        ("Background worker", "ok" if beat and beat["age"] < 120 else "failed",
         f"Last went round {beat['age']} s ago." if beat else "Has never reported."),
        ("Collection", "failed" if any(not s["ok"] for s in servers) else
         "attention" if any(s["stale"] for s in servers) else "ok" if servers else "unknown",
         f"{sum(1 for s in servers if s['ok'] and not s['stale'])} of {len(servers)} sources read in the last "
         f"{STALE_MINUTES} minutes." if servers else "No backup server is connected."),
        ("Collectors and site agents", "ok" if agents["online"] == agents["total"] else "attention",
         f"{agents['online']} of {agents['total']} in contact."),
        ("Operation queue", "attention" if (queue["waiting_seconds"] or 0) > 900 else "ok",
         f"Open operations: {queue['open']}. A long backup staying open is normal."),
        ("Report delivery", "attention" if failed else "ok", f"{failed} failed in the last 7 days."),
        ("Credential encryption", "ok" if vault.enabled() else "failed",
         "A key is configured." if vault.enabled() else "No key is configured."),
        ("BackupWrap's own backup", "unknown", "Not monitored here. Check the schedule in BACKUP-AND-RECOVERY.md."),
    ]
    return {"checks": [dict(zip(("name", "state", "detail"), c)) for c in checks], "servers": servers}
