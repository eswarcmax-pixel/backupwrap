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

CLIENTS, PER_CLIENT, BUDGET, VMS = 10_000, 2, 2_500, 10_000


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
        if path == "/v4/VirtualMachines":
            return {"virtualMachines": [{"name": f"vm{n:05}", "hypervisor": {"name": "vcenter01"}, "vendor": "VMware",
                                         "displayName": f"vm{n:05}"} for n in range(1, VMS + 1)]}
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
        everyone = {"org_id": "scale"}

        def ask(label, **filters):
            options = {k: filters.pop(k) for k in ("sort", "page", "size") if k in filters}
            found = timed(label, lambda: infra.component_list(infra.Filters(**filters), options.get("sort", "status,name"),
                                                              options.get("page", 0), options.get("size", 50), everyone))
            print(f"  {len(found['rows'])} of {found['total']} rows, {len(json.dumps(found, default=str)) / 1e3:.0f} KB")

        ask("first page of the inventory")
        ask("a late page, sorted by name", sort="name", page=900)
        ask("search for one machine", q="vm09999")
        ask("virtual machines only", type="vm")
        seen = timed("the inventory summary", lambda: infra.infrastructure(everyone))
        print(f"  {sum(r['n'] for r in seen['summary'])} counted, {len(json.dumps(seen, default=str)) / 1e3:.0f} KB")
finally:
    with db.for_org("scale"):
        db.run("delete from org where name = 'e2e scale'")
    print("cleaned up")
