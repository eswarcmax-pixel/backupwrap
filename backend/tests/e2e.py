"""End-to-end checks against a running app on a development machine.

    python backend/tests/e2e.py [http://localhost:3100]

Creates throwaway accounts with random passwords. Delete them afterwards with
`python backend/tests/e2e.py --help-cleanup`.
"""

import base64
import hashlib
import hmac
import http.cookiejar
import json
import secrets
import struct
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from backupwrap.agent import cycle, post  # noqa: E402  (the real agent code)
from backupwrap.core import Cache, demo_sources  # noqa: E402

if "--help-cleanup" in sys.argv:
    print('docker compose exec -T db psql -U backupwrap -c "delete from bw.org where name like \'e2e %\'; '
          'delete from bw.users where email like \'%@e2e.test\'"')
    sys.exit()

BASE = sys.argv[1] if len(sys.argv) > 1 else "http://localhost:3100"
PASSWORD = secrets.token_urlsafe(18)
RUN = secrets.token_hex(4)


class Client:
    def __init__(self):
        self.opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))

    def call(self, path, body=None, method=None, origin=BASE):
        data = None if body is None else json.dumps(body).encode()
        headers = {"Content-Type": "application/json", "Origin": origin}
        request = urllib.request.Request(BASE + path, data, headers, method=method)
        try:
            with self.opener.open(request, timeout=30) as response:
                raw, status = response.read().decode(), response.status
        except urllib.error.HTTPError as err:
            raw, status = err.read().decode(), err.code
        try:
            return status, json.loads(raw)
        except ValueError:
            return status, raw

    def account(self, who):
        status, reply = self.call("/api/auth/sign-up",
                                  {"name": who, "email": f"{who}-{RUN}@e2e.test", "password": PASSWORD})
        assert status == 200, reply


def totp(uri):
    secret = urllib.parse.parse_qs(urllib.parse.urlparse(uri).query)["secret"][0]
    digest = hmac.new(base64.b32decode(secret), struct.pack(">Q", int(time.time()) // 30), hashlib.sha1).digest()
    offset = digest[-1] & 15
    return f"{(struct.unpack('>I', digest[offset:offset + 4])[0] & 0x7FFFFFFF) % 1000000:06d}"


failures = []


def check(label, condition):
    print(("PASS " if condition else "FAIL ") + label)
    if not condition:
        failures.append(label)


check("app and deep links are served", "root" in Client().call("/app/agents")[1])
check("data needs sign-in", Client().call("/api/dashboard")[0] == 401)

owner = Client()
owner.account("owner")
check("requests from another website are refused",
      owner.call("/api/org", {"name": "x"}, origin="https://evil.example")[0] == 403)
check("organization is created", owner.call("/api/org", {"name": f"e2e {RUN}"})[0] == 200)

code = owner.call("/api/agents/pairing-code", {})[1]["code"]
token = post(BASE + "/api/agent/pair", {"code": code, "name": "test site"})["token"]
check("a pairing code works only once",
      Client().call("/api/agent/pair", {"code": code, "name": "again"})[0] == 403)

cache, state, pending = Cache(demo_sources()), {"url": BASE, "token": token}, []
cycle(cache, state, pending, True)
jobs = owner.call("/api/dashboard")[1]["jobs"]
check("agent sync delivers all 7 sample jobs", len(jobs) == 7)
job = next(j for j in jobs if j["name"] == "SQL servers")
request = {"agent_id": job["agent_id"], "source": job["source"], "job_id": job["job_id"], "action": "retry"}
check("owner queues an action", owner.call("/api/actions", request)[0] == 200)
check("the same action is not queued twice", owner.call("/api/actions", request)[0] == 409)
cycle(cache, state, pending, True)
cycle(cache, state, pending, True)
def operation():
    return owner.call("/api/activity")[1]["actions"][0]


def detail(client=None):
    query = urllib.parse.urlencode({k: request[k] for k in ("agent_id", "source", "job_id")})
    return (client or owner).call(f"/api/jobs/detail?{query}")


check("acceptance is not reported as completion", operation()["status"] == "running")
trail = [e["status"] for e in detail()[1]["operations"][0]["events"]]
check("every step of the operation is recorded",
      trail == ["requested", "authorized", "queued", "dispatched", "accepted", "running"])
cache.sources[0].finish(job["job_id"], "success")
cycle(cache, state, pending, True)
check("the operation completes only when the run has finished", operation()["status"] == "completed")
check("the job keeps its run history", len(detail()[1]["runs"]) == 2)
audit = owner.call("/api/audit")[1]["events"]
check("requests, refusals and results are audited",
      {("operation.retry", "ok"), ("operation.retry", "denied"), ("operation.completed", "ok")}
      <= {(e["action"], e["outcome"]) for e in audit})

agents = owner.call("/api/agents")[1]["agents"]
check("the agent is healthy", agents[0]["health"] == "online" and len(agents[0]["servers"]) == 2)
check("a site can be assigned",
      owner.call(f"/api/agents/{job['agent_id']}/site", {"site": "Head office"}, "PUT")[0] == 200
      and owner.call("/api/jobs")[1]["jobs"][0]["site"] == "Head office")
check("a saved view is kept", owner.call("/api/views", {"name": "Failures", "settings": {"page": "jobs"}})[0] == 200
      and owner.call("/api/views")[1]["views"][0]["name"] == "Failures")
bulk = owner.call("/api/actions/bulk", {"action": "start", "jobs": [
    {k: j[k] for k in ("agent_id", "source", "job_id")} for j in jobs[:2]]})[1]["results"]
check("a bulk action reports each job", len(bulk) == 2 and all("ok" in r for r in bulk))


def sync(**extra):
    report = cache.get()
    return post(BASE + "/api/agent/sync", {"actions_allowed": False, "sources": report["sources"],
                                           "jobs": report["jobs"], "results": [], **extra}, token)


GB = 1024 ** 3


def repo(free, status="online"):
    return {"id": "repository:r1", "type": "repository", "name": "E2E repository", "status": status,
            "capacity": {"total_bytes": 100 * GB, "free_bytes": free * GB}, "meta": {"storage": "disk"}, "links": []}


sync(inventory={"veeam": {"ok": True, "components": [repo(5)], "problems": []}})
storage = owner.call("/api/storage")[1]
check("capacity is stored", storage["resources"][0]["percent"] == 95.0)
check("no forecast without enough history", storage["resources"][0]["forecast"]["status"] == "insufficient")
incidents = owner.call("/api/incidents")[1]["incidents"]
full = [i for i in incidents if i["kind"] == "capacity" and not i["resolved_at"]]
check("a nearly full repository raises one incident", len(full) == 1 and full[0]["severity"] == "critical")
sync()
check("the incident is not duplicated", sum(i["kind"] == "capacity" for i in owner.call("/api/incidents")[1]["incidents"]) == 1)
check("it can be acknowledged once",
      owner.call(f"/api/incidents/{full[0]['id']}/acknowledge", {})[0] == 200
      and owner.call(f"/api/incidents/{full[0]['id']}/acknowledge", {})[0] == 404)
sync(inventory={"veeam": {"ok": True, "components": [repo(60)], "problems": []}})
check("it resolves itself when the space returns",
      all(i["resolved_at"] for i in owner.call("/api/incidents")[1]["incidents"] if i["kind"] == "capacity"))
sync(inventory={"veeam": {"ok": True, "components": [], "problems": [{"part": "repositories", "error": "refused"}]}})
check("a failed read does not delete inventory", len(owner.call("/api/storage")[1]["resources"]) == 1)
check("maintenance can be started",
      owner.call("/api/maintenance", {"hours": 1, "reason": "e2e"})[0] == 200)
sync(inventory={"veeam": {"ok": True, "components": [repo(60, "offline")], "problems": []}})
check("no incident is opened during maintenance",
      not any(i["kind"] == "component_offline" for i in owner.call("/api/incidents")[1]["incidents"]))
status, report = owner.call("/api/storage/export.csv")
check("storage export works", status == 200 and "E2E repository" in report)
component = owner.call("/api/infrastructure/component?" + urllib.parse.urlencode(
    {"agent_id": job["agent_id"], "source": "veeam", "component_id": "repository:r1"}))
check("component detail shows health history", component[0] == 200 and len(component[1]["health"]) == 2)
check("history records the runs", len(owner.call("/api/history")[1]["events"]) >= 7)
status, report = owner.call("/api/reports/export.csv")
check("CSV export works", status == 200 and "SQL servers" in report)


def protection(points, complete=True):
    machine = {"id": "vm-1", "name": "e2e-vm", "kind": "VMware VM", "jobs": [], "all_points": True, "points": points}
    return {"veeam": {"ok": True, "components": [], "problems": [], "protection": {
        "ok": True, "complete": complete, "points_collected": True, "problems": [], "assets": [machine]}}}


def workloads(client=None):
    return {a["name"]: a for a in (client or owner).call("/api/protection")[1]["assets"]}


for window in owner.call("/api/incidents")[1]["windows"]:  # incidents are held back during maintenance
    owner.call(f"/api/maintenance/{window['id']}", {}, "DELETE")
old = {"id": "rp-old", "created": "2020-01-01T00:00:00Z", "type": "Full"}
sync(inventory=protection([old]))
overview = owner.call("/api/protection")[1]
check("a discovered workload is listed", "e2e-vm" in workloads())
check("objective templates exist and none is assigned", len(overview["objectives"]) == 4 and overview["rules"] == [])
silver = next(o["id"] for o in overview["objectives"] if o["name"] == "Silver")
check("an objective can be assigned",
      owner.call("/api/objective-rules", {"scope": "default", "objective_id": silver}, "PUT")[0] == 200)
machine = workloads()["e2e-vm"]
check("an old recovery point breaches it", machine["state"] == "rpo_breached" and machine["breached_since"])
check("the breach raises an incident", any(i["kind"] == "rpo_breach" for i in owner.call("/api/incidents")[1]["incidents"]))
check("recovery points are listed", len(owner.call("/api/recovery-points")[1]["points"]) == 1)
inventory_csv = "name,criticality,vendor\ne2e-missing,critical,veeam\ne2e-vm,high,\n"
check("an import can be previewed without saving",
      owner.call("/api/inventory/import", {"content": inventory_csv})[1]["count"] == 2 and "e2e-missing" not in workloads())
owner.call("/api/inventory/import", {"content": inventory_csv, "preview": False})
states = {a["name"] + ("" if a["agent_id"] else " (imported)"): a["state"]
          for a in owner.call("/api/protection")[1]["assets"]}
check("a machine no server holds is unprotected", states["e2e-missing (imported)"] == "unprotected")
check("a namesake is not merged or called unprotected", states["e2e-vm (imported)"] == "unknown")
sync(inventory=protection([old], complete=False))
check("a partial read never confirms absence", workloads()["e2e-missing"]["state"] == "unknown")
fresh_point = {"id": "rp-new", "created": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "type": "Increment"}
sync(inventory=protection([fresh_point, old]))
machine_id = next(a["id"] for a in owner.call("/api/protection")[1]["assets"] if a["agent_id"] and a["name"] == "e2e-vm")
detail_reply = owner.call(f"/api/protection/assets/{machine_id}")[1]
check("a new point ends the violation", detail_reply["violations"][0]["ended"] is not None)

today = time.strftime("%Y-%m-%d", time.gmtime())
asked = {"template": "protection", "first": today, "last": today}
check("a report is built", owner.call("/api/report-center/preview", asked)[1]["total"] >= 3)
for kind in ("csv", "xlsx", "pdf"):
    status = owner.opener.open(urllib.request.Request(
        BASE + f"/api/report-center/export?format={kind}", json.dumps(asked).encode(),
        {"Content-Type": "application/json", "Origin": BASE})).status
    check(f"{kind} export works", status == 200)
check("compliance is calculated",
      owner.call(f"/api/compliance?first={today}&last={today}&tz=Asia/Kolkata")[1]["summary"]["workloads"] >= 2)
schedule = {"name": "e2e", "template": "executive", "frequency": "daily", "hour": 7, "timezone": "UTC",
            "format": "pdf", "recipients": ["someone@elsewhere.test"]}
check("a report cannot be scheduled to an outsider", owner.call("/api/report-center/schedules", schedule)[0] == 400)
schedule["recipients"] = [f"owner-{RUN}@e2e.test"]
check("a report can be scheduled to a member", owner.call("/api/report-center/schedules", schedule)[0] == 200)
planned = owner.call("/api/report-center")[1]["schedules"][0]["id"]
owner.call(f"/api/report-center/schedules/{planned}/send", {})
owner.call(f"/api/report-center/schedules/{planned}/send", {})
for _ in range(20):  # the worker may be the one finishing it
    deliveries = owner.call("/api/report-center")[1]["deliveries"]
    if deliveries and deliveries[0]["status"] != "pending":
        break
    time.sleep(1)
check("a period is delivered once, and says why if it cannot be", len(deliveries) == 1 and deliveries[0]["status"] == "not_sent")

check("alerts refuse internal addresses",
      owner.call("/api/alerts", {"url": "https://localhost/hook"}, "PUT")[0] == 422)

other = Client()
other.account("other")
other.call("/api/org", {"name": f"e2e other {RUN}"})
check("another customer sees none of the jobs", other.call("/api/dashboard")[1]["jobs"] == [])
check("another customer cannot act on them", other.call("/api/actions", request)[0] == 404)
check("another customer sees no job detail", detail(other)[0] == 404)
check("another customer sees no storage or incidents",
      other.call("/api/storage")[1]["resources"] == [] and other.call("/api/incidents")[1]["incidents"] == []
      and other.call("/api/infrastructure/list?size=500")[1]["rows"] == [] and other.call("/api/views")[1]["views"] == [])
check("another customer cannot move the agent to a site",
      other.call(f"/api/agents/{job['agent_id']}/site", {"site": "x"}, "PUT")[0] == 404)
check("another customer's audit log is separate",
      not any("SQL" in e["target"] for e in other.call("/api/audit")[1]["events"]))
check("another customer's CSV has none of the jobs", "SQL servers" not in other.call("/api/reports/export.csv")[1])
check("another customer sees no workloads or recovery points",
      other.call("/api/protection")[1]["assets"] == [] and other.call("/api/recovery-points")[1]["points"] == [])
check("another customer cannot open or change a workload",
      other.call(f"/api/protection/assets/{machine_id}")[0] == 404
      and other.call(f"/api/protection/assets/{machine_id}", {"criticality": "low"}, "PUT")[0] == 404)
check("another customer cannot use the objective",
      other.call("/api/objective-rules", {"scope": "default", "objective_id": silver}, "PUT")[0] == 404)
check("another customer's report is empty",
      other.call("/api/report-center/preview", {**asked, "filters": {"asset": machine_id}})[1]["rows"] == [])
check("another customer cannot touch the schedule",
      other.call(f"/api/report-center/schedules/{planned}", {}, "DELETE")[0] == 404)
check("another customer cannot remove the agent",
      other.call(f"/api/agents/{job['agent_id']}", {}, "DELETE")[0] == 404)

invite = owner.call("/api/team/invitations", {"email": f"member-{RUN}@e2e.test", "role": "member"})[1]["link"]
invite_token = invite.split("id=")[1]
check("an invitation cannot be used by another email",
      other.call(f"/api/team/invitations/{invite_token}/accept", {})[0] == 403)
member = Client()
member.account("member")
check("invited member joins", member.call(f"/api/team/invitations/{invite_token}/accept", {})[0] == 200)
seen = member.call("/api/dashboard")[1]["jobs"]
check("member sees jobs without action buttons", len(seen) == 7 and not any(j["actions"] for j in seen))
check("member cannot run actions", member.call("/api/actions", request)[0] == 403)
check("member cannot read the audit log or change thresholds",
      member.call("/api/audit")[0] == 403 and member.call("/api/storage/settings", {
          "warning_percent": 1, "critical_percent": 2, "forecast_days": 1, "escalate_hours": 1}, "PUT")[0] == 403)
check("member can read protection but not change it",
      member.call("/api/protection")[0] == 200
      and member.call(f"/api/protection/assets/{machine_id}", {"criticality": "low"}, "PUT")[0] == 403
      and member.call("/api/inventory/import", {"content": "name\nx"})[0] == 403
      and member.call("/api/report-center/schedules", schedule)[0] == 403)

setup = member.call("/api/auth/2fa/setup", {"password": PASSWORD})[1]
check("two-factor turns on", member.call("/api/auth/2fa/enable", {"code": totp(setup["uri"])})[0] == 200)
fresh = Client()
reply = fresh.call("/api/auth/sign-in", {"email": f"member-{RUN}@e2e.test", "password": PASSWORD})[1]
check("password alone no longer signs in", reply.get("two_factor") is True and fresh.call("/api/dashboard")[0] == 401)
check("a backup code finishes sign-in",
      fresh.call("/api/auth/2fa/verify", {"code": setup["backup_codes"][0]})[0] == 200
      and fresh.call("/api/dashboard")[0] == 200)

def me(client):
    return client.call("/api/auth/me")[1]


first = me(owner)["org"]["id"]
check("a second organization can be created", owner.call("/api/org", {"name": f"e2e second {RUN}"})[0] == 200)
check("the new organization is selected", me(owner)["org"]["name"] == f"e2e second {RUN}" and len(me(owner)["orgs"]) == 2)
check("it has none of the first one's jobs", owner.call("/api/dashboard")[1]["jobs"] == [])
check("the first one's jobs cannot be acted on from it", owner.call("/api/actions", request)[0] == 404)
check("switching back shows the jobs again",
      owner.call("/api/auth/switch-org", {"org_id": first})[0] == 200 and len(owner.call("/api/dashboard")[1]["jobs"]) == 7)
check("you cannot switch into someone else's organization",
      other.call("/api/auth/switch-org", {"org_id": first})[0] == 404)

print(f"\n{len(failures)} failed" if failures else "\nAll checks passed.")
sys.exit(1 if failures else 0)
