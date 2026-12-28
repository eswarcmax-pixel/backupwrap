"""Collect and store a large synthetic CommCell, several times over, and time it. Runs in the web container:

    docker compose exec -T web python - < scripts/scale_collection.py

No server is contacted. Everything it creates belongs to the organization "e2e scale" and is deleted at the end.
"""

import json
import re
import time

from app import db
from app.inventory import store
from app.routers.agents import ingest
from backupwrap.commvault_infra import discover

CLIENTS, PER_CLIENT, CELLS, BUDGET = 10_000, 2, 1, 2_500


class CommCell:
    """Answers the requests discovery sends, for a CommServe with CLIENTS clients."""

    def __init__(self):
        self.requests = 0

    def _call(self, method, path, query=None, **more):
        self.requests += 1
        if path == "/CommServ":
            return {"commcell": {"commCellName": "scale", "commCellId": 2}}
        if path == "/Client":
            return {"clientProperties": [{"client": {"clientEntity": {"clientId": n, "clientName": f"host{n:05}"}}}
                                         for n in range(1, CLIENTS + 1)]}
        if path == "/Subclient":
            n = int(query["clientId"])
            return {"subClientProperties": [{"subClientEntity": {
                "subclientId": n * 10 + k, "subclientName": f"sc{k}", "appName": "File System", "backupsetId": n,
                "clientName": f"host{n:05}"}} for k in range(PER_CLIENT)]}
        if path == "/Backupset":
            n = int(query["clientId"])
            return {"backupsetProperties": [{"backupSetEntity": {
                "backupsetId": n, "backupsetName": "default", "appName": "File System"}}]}
        if re.fullmatch(r"/Subclient/\d+", path):
            return {"subClientProperties": [{"content": [{"path": "/data"}], "commonProperties": {}}]}
        return {}


def timed(label, work):
    started = time.monotonic()
    result = work()
    print(f"{label}: {time.monotonic() - started:.1f} s", flush=True)
    return result


db.start()
with db.for_org("scale"):
    db.run("delete from org where name = 'e2e scale'")
    db.run("insert into org (id, name) values ('scale', 'e2e scale')")
    db.run("insert into agent (id, org_id, name, token_hash) values ('scale-agent', 'scale', 'scale', 'scale-token')")
agent = {"id": "scale-agent", "org_id": "scale"}
source, checkpoint = CommCell(), {}
try:
    with db.for_org("scale"):
        for sync in range(1, CLIENTS // BUDGET + 2):
            source.requests = 0
            report = timed(f"sync {sync}: collect", lambda: discover(source, {}, checkpoint, BUDGET, 4))
            checkpoint = report["checkpoint"]

            def save():
                with db.transaction() as conn:
                    store(conn, agent, "commvault", {"ok": True, **report})

            timed(f"sync {sync}: store {len(report['components'])} objects ({source.requests} requests)", save)
            counts = db.all_rows("select type, count(*) as n from component where agent_id = 'scale-agent' and present "
                                 "group by type order by type")
            print("  held:", {r["type"]: r["n"] for r in counts})

        def jobs(n=100_000):
            return [{"source": "commvault", "id": f"cv:{j}:Backup", "name": f"job {j}", "type": "Backup",
                     "state": "success", "runs": [{"run_id": str(j * 10 + r), "state": "success",
                                                   "started": "2026-12-27T01:00:00+00:00"} for r in range(5)]}
                    for j in range(n // 5)]

        many = jobs()
        timed("store 20,000 jobs with 100,000 executions", lambda: ingest(agent, {"commvault": {"ok": True}}, many, {}))
        print("  executions held:", db.one("select count(*) as n from execution where agent_id = 'scale-agent'")["n"])

        from app.routers import infra
        rows = timed("list the whole inventory", lambda: infra.components("scale"))
        print(f"  {len(rows)} rows, {len(json.dumps(rows, default=str)) / 1e6:.1f} MB as JSON")
finally:
    with db.for_org("scale"):
        db.run("delete from org where name = 'e2e scale'")
    print("cleaned up")
