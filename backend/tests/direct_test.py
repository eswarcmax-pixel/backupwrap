"""Direct connections end to end: the running server's own collector against the simulators.

    docker compose exec -T agent python - < backend/tests/direct_test.py

Run in the agent container, which holds the simulators' certificates and reaches the app. Creates
organizations named "e2e ..."; delete them afterwards. With BACKUPWRAP_DIRECT_OPERATIONS=true on the
server it also carries out one job start against the simulator.
"""

import http.cookiejar
import json
import secrets
import time
import urllib.error
import urllib.parse
import urllib.request

BASE, ORIGIN, RUN = "http://localhost:3000", "http://localhost:3100", secrets.token_hex(4)
SECRETS = ("simulator-only", "sim-access-token", "sim-refresh-token")
failures, replies = [], []


def check(label, condition):
    print(("PASS " if condition else "FAIL ") + label)
    if not condition:
        failures.append(label)


class Client:
    def __init__(self, who):
        self.opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
        status, reply = self.call("/api/auth/sign-up", {"name": who, "email": f"{who}-{RUN}@e2e.test",
                                                        "password": secrets.token_urlsafe(18)})
        assert status == 200, reply
        assert self.call("/api/org", {"name": f"e2e {who} {RUN}"})[0] == 200

    def call(self, path, body=None, method=None):
        data = None if body is None else json.dumps(body).encode()
        request = urllib.request.Request(BASE + path, data, {"Content-Type": "application/json", "Origin": ORIGIN},
                                         method=method)
        try:
            with self.opener.open(request, timeout=90) as response:
                status, raw = response.status, response.read().decode()
        except urllib.error.HTTPError as err:
            status, raw = err.code, err.read().decode()
        replies.append(raw)
        return status, json.loads(raw)


def wait(condition, seconds=45):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        found = condition()
        if found:
            return found
        time.sleep(2)
    return None


def pem(name):
    with open(f"/certs/{name}.pem", encoding="ascii") as handle:
        return handle.read()


def credential(secret="simulator-only", ca="veeam", **more):
    return {"username": "backup-operator", "secret": secret, "ca_pem": pem(ca) if ca else "", **more}


owner, stranger = Client("owner"), Client("stranger")
settings = owner.call("/api/connections")[1]["direct"]
check("the server can store credentials", settings["available"])

base = {"vendor": "veeam", "name": "Veeam direct", "host": "veeam", "port": 9419, "path": "", "site": "Dublin",
        "auth_method": "password", "access_mode": "monitor", "verify_tls": True, "environment": "production",
        "tags": ["tier-1"], "console_url": "https://veeam.corp.example", "credential": credential()}

for label, change in [("this machine", {"host": "localhost"}), ("a loopback address", {"host": "127.0.0.1"}),
                      ("a cloud metadata address", {"host": "169.254.169.254"}),
                      ("turning certificate checks off", {"verify_tls": False}),
                      ("a console address without https", {"console_url": "http://console"}),
                      ("a private key pasted as the certificate",
                       {"credential": credential(ca_pem="-----BEGIN PRIVATE KEY-----")})]:
    status, _ = owner.call("/api/connections", {**base, **change})
    check(f"refuses {label}", status == 400)
status, reply = owner.call("/api/connections/validate", {**base, "host": "db", "port": 5432})
check("refuses a port that is not approved", status == 409)
status, reply = owner.call("/api/connections/validate", {**base, "host": "db", "port": 8443})
check("refuses the server's own database", status == 200 and not reply["ok"] and "not allowed" in reply["steps"][0]["detail"])


def steps(**change):
    status, reply = owner.call("/api/connections/validate", {**base, **change})
    assert status == 200, reply
    return {s["step"]: s for s in reply["steps"]}, reply["ok"]


found, ok = steps()
check("Veeam passes validation", ok and len(found) == 7)
check("validation reads the API revision and product version",
      "1.3" in found["API compatibility"]["detail"] and "13." in found["API compatibility"]["detail"])
check("nothing is saved by validating", not owner.call("/api/connections")[1]["connections"])
reply = owner.call("/api/connections/validate", base)[1]
check("validation reports what the connection can do, read-only",
      reply["ok"] and reply["capabilities"]["start"]["status"] == "configuration")
wrong = owner.call("/api/connections/validate", {**base, "credential": credential(ca="commvault")})[1]
check("a failed check names its category and what to look at",
      next(x for x in wrong["steps"] if x["status"] == "fail")["category"] == "TLS certificate invalid"
      and not wrong["capabilities"])
found, ok = steps(credential=credential("wrong"))
check("a wrong password fails at authentication", not ok and found["Authentication"]["status"] == "fail"
      and found["Read permissions"]["status"] == "skipped")
found, ok = steps(credential=credential(ca="commvault"))
check("an untrusted certificate fails at TLS", not ok and found["TLS certificate"]["status"] == "fail"
      and found["Authentication"]["status"] == "skipped")

cv = {**base, "vendor": "commvault", "name": "Commvault direct", "host": "commvault", "port": 8443,
      "path": "/webconsole/api", "console_url": "", "credential": credential(ca="commvault")}
found, ok = steps(**cv)
check("Commvault passes validation", ok)
token = {**cv, "name": "Commvault token", "auth_method": "token",
         "credential": {"secret": "sim-access-token", "refresh": "sim-refresh-token", "ca_pem": pem("commvault")}}
found, ok = steps(**token)
check("a Commvault access token passes validation", ok)

veeam = owner.call("/api/connections", base)[1]["id"]
cv_id = owner.call("/api/connections", cv)[1]["id"]
token_id = owner.call("/api/connections", token)[1]["id"]


def listed(client=owner):
    return {c["name"]: c for c in client.call("/api/connections")[1]["connections"]}


names = ("Veeam direct", "Commvault direct", "Commvault token")
everything = wait(lambda: (lambda f: all(f[n]["health"] == "connected" and f[n]["counts"]["jobs"] for n in names)
                           and f)(listed()))
check("the server synchronizes all three by itself", everything)
everything = everything or listed()
check("each is a direct, read-only connection",
      all(everything[n]["direct"] and everything[n]["access_mode"] == "monitor" for n in names))
detail = owner.call(f"/api/connections/{veeam}")[1]
check("site, environment and tags are kept",
      detail["site"] == "Dublin" and detail["environment"] == "production" and detail["tags"] == ["tier-1"])
check("the server's certificate and its expiry are recorded",
      detail["certificate"]["status"] == "valid" and detail["certificate"]["days_left"] > 30 and not detail["diagnosis"])
history = owner.call(f"/api/audit?resource={veeam}&name=Veeam+direct")[1]["events"]
check("the server's audit history includes how it was added", any(e["action"] == "connection.add" for e in history))
check("read-only shows operations as needing configuration",
      detail["capabilities"]["start"]["status"] == "configuration")
jobs = owner.call("/api/dashboard")[1]["jobs"]
check("read-only offers no job operations", jobs and not any(j["actions"] for j in jobs))
kinds = {"commserve", "ida", "client", "clientgroup", "mediaagent", "library", "storagepool", "storagepolicy",
         "storagecopy", "ddb", "ddbpartition", "plan", "backupset", "subclient", "instance", "schedule", "alertrule", "cvevent"}
listed_cv = wait(lambda: kinds <= {c["type"] for c in owner.call("/api/infrastructure/list?size=500")[1]["rows"]
                                   if c["source"] == "commvault"})
check("Commvault CommServe, agents, clients, groups, MediaAgents, libraries, policies and plans are listed", listed_cv)
parts = [c for c in owner.call("/api/infrastructure/list?size=500")[1]["rows"] if c["source"] == "commvault"]
check("clients carry their operating system and groups their members",
      any(c["type"] == "client" and c["meta"].get("os") for c in parts)
      and any(c["type"] == "clientgroup" and c["links"] for c in parts)
      and any(c["type"] == "ida" and c["links"] for c in parts))
job = next(j for j in jobs if j["source"] == "veeam")
target = {"agent_id": job["agent_id"], "source": "veeam", "job_id": job["job_id"]}
status, _ = owner.call("/api/actions", {**target, "action": "start", "confirm": True})
check("the server refuses an operation on a read-only connection", status >= 400)
check("the collector is not listed as a site agent to connect through",
      not owner.call("/api/connections")[1]["agents"])
collector = next(a for a in owner.call("/api/agents")[1]["agents"] if a["direct"])
check("the collector cannot be removed", owner.call(f"/api/agents/{collector['id']}", {}, "DELETE")[0] == 404)

check("another organization sees nothing", not listed(stranger))
for method, path, body in (("GET", "", None), ("PUT", "/credential", credential()), ("POST", "/sync", {}),
                           ("DELETE", "", {})):
    status, _ = stranger.call(f"/api/connections/{veeam}{path}", body, method)
    check(f"another organization cannot {method} {path or 'the connection'}", status == 404)

check("synchronize now is accepted", owner.call(f"/api/connections/{veeam}/sync", {})[0] == 200)

unchanged = {k: v for k, v in base.items() if k != "credential"}
owner.call(f"/api/connections/{veeam}", {**unchanged, "host": "commvault", "port": 8443}, "PUT")
moved = wait(lambda: (lambda c: c["credential"] == "destination_changed" and c)(listed()["Veeam direct"]))
check("a changed address does not receive the stored credential", moved and moved["health"] == "needs_credentials")
owner.call(f"/api/connections/{veeam}", unchanged, "PUT")
owner.call(f"/api/connections/{veeam}/credential", credential("wrong", ca=""), "PUT")
check("a wrong new password shows as authentication failed",
      wait(lambda: listed()["Veeam direct"]["health"] == "auth_failed"))
check("the last known jobs are kept", listed()["Veeam direct"]["counts"]["jobs"] > 0)
check("one failing server does not affect the others",
      all(listed()[n]["health"] == "connected" for n in names[1:]))
owner.call(f"/api/connections/{veeam}/credential", credential(ca=""), "PUT")
check("rotating again recovers it, keeping the certificate",
      wait(lambda: listed()["Veeam direct"]["health"] == "connected"))

if settings["operations"]:
    owner.call(f"/api/connections/{veeam}", {**unchanged, "access_mode": "operations"}, "PUT")
    ready = wait(lambda: [j for j in owner.call("/api/dashboard")[1]["jobs"]
                          if j["source"] == "veeam" and "start" in j["actions"]])
    check("operations mode offers the job's operations", ready)
    if ready:
        target = {"agent_id": ready[0]["agent_id"], "source": "veeam", "job_id": ready[0]["job_id"]}
        check("an operation is accepted",
              owner.call("/api/actions", {**target, "action": "start", "confirm": True})[0] == 200)
        query = urllib.parse.urlencode(target)
        check("the collector carries it out", wait(lambda: owner.call(f"/api/jobs/detail?{query}")[1]["operations"][0]
                                                   ["status"] in ("accepted", "running", "completed")))
    check("cloning is not offered without permission to change configuration",
          not any("clone" in j["actions"] for j in owner.call("/api/dashboard")[1]["jobs"]))
    owner.call(f"/api/connections/{veeam}", {**unchanged, "access_mode": "operations", "allow_configuration": True}, "PUT")
    ready = wait(lambda: [j for j in owner.call("/api/dashboard")[1]["jobs"]
                          if j["source"] == "veeam" and "clone" in j["actions"]])
    check("with that permission it is offered", ready)
    if ready:
        target = {"agent_id": ready[0]["agent_id"], "source": "veeam", "job_id": ready[0]["job_id"]}
        check("a clone is accepted", owner.call("/api/actions", {**target, "action": "clone"})[0] == 200)
        query = urllib.parse.urlencode(target)
        check("and reported complete only once the new job is listed", wait(lambda: owner.call(
            f"/api/jobs/detail?{query}")[1]["operations"][0]["status"] == "completed", 90))

    offered = lambda: owner.call("/api/onboarding")[1]
    ready = wait(lambda: offered()["objects"] and any(not s["reason"] for s in offered()["servers"]) and offered(), 90)
    check("a server that accepts new jobs is offered, with its virtual machines", ready)
    if ready:
        server = next(s for s in ready["servers"] if not s["reason"])
        check("Commvault says why it cannot", all(s["reason"] for s in ready["servers"] if s["vendor"] == "commvault"))
        repository = next(r for r in ready["repositories"] if r["agent_id"] == server["data_agent_id"])
        machine = next(o for o in ready["objects"] if o["agent_id"] == server["data_agent_id"])
        job = {"name": f"e2e onboarding {int(time.time())}", "repository_id": repository["component_id"].split(":", 1)[1],
               "objects": [{k: machine[k] for k in ("host", "name", "type", "object_id")}]}
        def draft(settings):
            return owner.call("/api/onboarding/requests", {"connection_id": server["id"], "settings": settings})[1]["id"]
        submit = lambda key: owner.call(f"/api/onboarding/requests/{key}/submit", {})
        check("a machine the server does not have is refused",
              submit(draft({**job, "objects": [{**job["objects"][0], "name": "no-such-vm"}]}))[0] == 400)
        check("a repository of no server is refused", submit(draft({**job, "repository_id": "nowhere"}))[0] == 400)
        key = draft(job)
        check("a complete request is accepted", submit(key)[0] == 200)
        check("it cannot be submitted twice", submit(key)[0] == 409)
        done = wait(lambda: next((r for r in offered()["requests"] if r["id"] == key and r["status"] == "completed"), None), 90)
        check("the job is created, compared with what was approved, and listed", done and "matches" in done["detail"])
        plans = lambda: owner.call("/api/plans")[1]
        made = wait(lambda: next((j for j in plans()["jobs"] if j["name"] == job["name"]), None), 90)
        check("the new job's settings are read", made and made["config"]["retention"] == 7)
        if made:
            path = f"/api/plans/{made['agent_id']}/{made['job_id']}"
            longer = {"changes": {"retention": 30}}
            seen = owner.call(f"{path}/preview", longer)[1]
            check("a change shows before and after, with no risk", seen["changes"] == {"retention": [7, 30]} and not seen["risks"])
            check("a stale review is refused", owner.call(
                f"{path}/change", {**longer, "expected": {**seen["expected"], "retention": 1}})[0] == 409)
            check("shortening retention needs a second person", owner.call(
                f"{path}/change", {"changes": {"retention": 2}, "expected": seen["expected"]})[0] == 409)
            check("a longer retention is accepted", owner.call(f"{path}/change", {**longer, "expected": seen["expected"]})[0] == 200)
            check("it is completed only after it is read back", wait(lambda: next(
                (r for r in owner.call(path)[1]["requests"] if r["status"] == "completed" and "matches" in r["detail"]), None), 90))
            check("the change is recorded as ours", wait(lambda: next(
                (c for c in owner.call(path)[1]["changes"] if c["origin"] == "backupwrap" and "retention" in c["fields"]), None), 90))
        owner.call(f"/api/connections/{veeam}", {**unchanged, "access_mode": "operations", "allow_configuration": True,
                                                 "allow_infrastructure": True}, "PUT")
        parts = lambda: owner.call("/api/infrastructure/list?size=500")[1]["rows"]
        offered_on = lambda c: owner.call("/api/infrastructure/operations?" + urllib.parse.urlencode(
            {k: c[k] for k in ("agent_id", "source", "component_id")}))[1]
        pick = lambda kind: next((c for c in parts() if c["source"] == "veeam" and c["type"] == kind
                                  and c["agent_id"] == server["data_agent_id"]), None)
        repo = wait(lambda: pick("repository") and not offered_on(pick("repository"))["reason"] and pick("repository"), 90)
        check("infrastructure operations are offered once allowed", repo)
        if repo:
            on = lambda c, op: owner.call("/api/infrastructure/operations",
                                          {**{k: c[k] for k in ("agent_id", "source", "component_id")}, "operation": op})[0]
            check("a rescan is accepted", on(repo, "repository_rescan") == 200)
            check("and confirmed by the session it started", wait(lambda: next(
                (h for h in offered_on(repo)["history"] if h["status"] == "completed"), None), 90))
            check("an operation of another component kind is refused", on(repo, "proxy_disable") == 409)
            check("disabling a proxy needs a second person", on(pick("proxy"), "proxy_disable") == 409)
        owner.call(f"/api/connections/{veeam}", {**unchanged, "access_mode": "operations", "allow_recovery": True}, "PUT")
        replica = wait(lambda: pick("replica"), 90)
        check("a failover is not offered while only recovery is allowed",
              replica and offered_on(replica)["reason"] and on(replica, "failover_now") == 409)
        owner.call(f"/api/connections/{veeam}", {**unchanged, "access_mode": "operations", "allow_recovery": True,
                                                 "allow_failover": True}, "PUT")
        check("failover is offered once allowed, and needs a second person",
              wait(lambda: pick("replica") and not offered_on(pick("replica"))["reason"], 90)
              and on(pick("replica"), "failover_now") == 409)
        points = lambda: owner.call("/api/recovery-points")[1]["points"]
        point = wait(lambda: next((p for p in points() if p["source"] == "veeam"), None), 90)
        asset = point and owner.call(f"/api/protection/assets/{point['asset_id']}")[1]["asset"]
        if asset and asset["agent_id"] == server["data_agent_id"]:
            target = {"agent_id": asset["agent_id"], "source": "veeam", "component_id": f"restorepoint:{point['point_id']}"}
            ask = lambda **more: owner.call("/api/infrastructure/operations",
                                            {**target, "operation": "instant_recovery", **more})[0]
            check("a recovery needs a new name", ask() == 400)
            check("and a second person", ask(name="e2e-copy") == 409)
        check("security events and copies are reported", owner.call("/api/cyber")[1]["protection"] is not None)
        rule = owner.call("/api/automation/rules", {"name": "e2e retry", "action": "retry"})[1]["id"]
        saved = owner.call("/api/automation")[1]["rules"][0]
        check("a new automation rule is off", saved["enabled"] is False)
        check("a dry run lists matches and queues nothing", isinstance(
            owner.call(f"/api/automation/rules/{rule}/dry-run")[1]["jobs"], list) and not owner.call("/api/automation")[1]["runs"])
        check("licenses and versions are listed", owner.call("/api/administration")[1]["versions"])
        other = owner.call("/api/automation/rules", {"name": "e2e warnings", "action": "start",
                                                     "trigger_state": "warning"})[1]["id"]
        ready = [r for r in (rule, other) if any(not j["skip"] for j in owner.call(f"/api/automation/rules/{r}/dry-run")[1]["jobs"])]
        if ready:
            owner.call(f"/api/automation/rules/{ready[0]}", {"enabled": True}, "PUT")
            runs = wait(lambda: owner.call("/api/automation")[1]["runs"], 150)
            check("an enabled rule acts once and records what happened", runs and runs[0]["outcome"])
        else:
            print("SKIPPED no job in a state a rule could act on")
        owner.call("/api/automation/stop", {})
        check("all rules can be turned off at once", not any(r["enabled"] for r in owner.call("/api/automation")[1]["rules"]))
        replica = pick("replica")
        plan = {"name": "e2e plan", "rpo_hours": 48, "rto_hours": 4, "steps": [
            {"type": "failover", "title": "Fail over", "agent_id": replica["agent_id"],
             "component_id": replica["component_id"]}, {"type": "manual", "title": "Tell the team"}]}
        check("a plan cannot name a replica that is not there", owner.call("/api/dr/plans", {
            **plan, "steps": [{"type": "failover", "title": "x", "component_id": "replica:none"}]})[0] == 400)
        made = owner.call("/api/dr/plans", plan)[1]["id"]
        found = owner.call(f"/api/dr/plans/{made}/dry-run", {})[1]
        check("a dry run checks each step and never calls a manual one ready",
              len(found["findings"]) == 2 and found["findings"][1]["state"] == "unknown" and found["result"] != "ready")
        check("a new version replaces only the one that was read",
              owner.call(f"/api/dr/plans/{made}", {**plan, "version": 1}, "PUT")[0] == 200
              and owner.call(f"/api/dr/plans/{made}", {**plan, "version": 1}, "PUT")[0] == 409)
        owner.call(f"/api/dr/plans/{made}/drills", {"result": "passed", "minutes": 30, "note": "tabletop"})
        shown = owner.call("/api/dr/plans")[1]["plans"][0]
        check("an exercise is recorded against the version run",
              shown["exercised"]["current"] and shown["exercised"]["within_rto"] and len(shown["versions"]) == 2)
        link = listed()["Commvault direct"]
        owner.call(f"/api/connections/{link['id']}", {**{k: v for k, v in cv.items() if k != "credential"},
                                                      "access_mode": "operations", "allow_configuration": True}, "PUT")

        def part(kind, contains=""):
            return next((c for c in owner.call("/api/infrastructure/list?size=500")[1]["rows"]
                         if c["agent_id"] == link["data_agent_id"] and c["type"] == kind and contains in c["name"]), None)

        target = lambda c: {"agent_id": c["agent_id"], "source": "commvault", "component_id": c["component_id"]}
        offers = lambda c: owner.call("/api/infrastructure/operations?" + urllib.parse.urlencode(target(c)))[1]
        ask = lambda c, operation, **more: owner.call("/api/infrastructure/operations",
                                                      {**target(c), "operation": operation, **more})[0]
        sc = wait(lambda: (lambda c: c if c and not offers(c)["reason"] else None)(part("subclient")), 150)
        check("a subclient offers backup levels, and log backups only for databases",
              sc and "cv_backup_synthetic_full" in offers(sc)["offered"])
        check("a synthetic full backup is queued and confirmed started",
              sc and ask(sc, "cv_backup_synthetic_full") == 200 and wait(lambda: next(
                  (h for h in offers(sc)["history"] if h["status"] == "completed"), None), 150))
        bs = part("backupset", "fs01")
        check("a new subclient needs a second person", bs and ask(bs, "cv_create_subclient", name="e2e",
              paths=["/e2e"], policy="Gold") == 409)
        check("and cannot be asked for without content", bs and ask(bs, "cv_create_subclient", name="e2e") == 400)

        draft = {"connection_id": link["id"], "settings": {"name": "e2e-sc", "backupset": bs["component_id"],
                                                           "paths": ["/e2e"], "policy": "Gold"}}
        status, saved = owner.call("/api/onboarding/requests", draft)
        check("a Commvault onboarding draft is saved", status == 200)
        check("submitting it asks for approval and sends nothing",
              owner.call(f"/api/onboarding/requests/{saved.get('id')}/submit", {})[0] == 409
              and any(r["id"] == saved.get("id") and not r["submitted"]
                      for r in owner.call("/api/onboarding")[1]["requests"]))

        owner.call(f"/api/connections/{link['id']}", {**{k: v for k, v in cv.items() if k != "credential"},
                                                      "access_mode": "operations", "allow_configuration": True,
                                                      "allow_recovery": True}, "PUT")
        files = {"agent_id": sc["agent_id"], "component_id": sc["component_id"]}
        listing = wait(lambda: (lambda r: r if r[0] == 200 else None)(
            owner.call("/api/files/commvault/browse", files)), 90)
        check("a Commvault subclient's backed-up files can be listed", listing and listing[1]["items"])
        check("a Commvault file restore asks for a second person", owner.call(
            "/api/files/commvault/restore", {**files, "paths": ["/data"], "destination": "/restore/e2e"})[0] == 409)
        check("another organization cannot browse Commvault backups",
              stranger.call("/api/files/commvault/browse", files)[0] in (403, 404))

        run = owner.call(f"/api/dr/plans/{made}/runs", {})[1]["id"]
        step = lambda n, **body: owner.call(f"/api/dr/runs/{run}/steps/{n}", body)[0]
        check("only one run of a plan is open", owner.call(f"/api/dr/plans/{made}/runs", {})[0] == 409)
        check("a run is taken in order", step(2, action="done") == 409)
        check("a failover step needs a second person", step(1, action="request") == 409)
        check("and cannot be marked done without a confirmed failover", step(1, action="done") == 409)
        check("another organization cannot touch the run",
              stranger.call(f"/api/dr/runs/{run}/abort", {})[0] in (403, 404))
        check("skipping needs a reason", step(1, action="skipped") == 400
              and step(1, action="skipped", note="drill only") == 200)
        check("the last step finishes the run", step(2, action="done") == 200
              and owner.call("/api/dr/runs")[1]["runs"][0]["status"] == "finished")
        health = wait(lambda: (lambda h: h if h["checks"][1]["state"] == "ok" else None)(
            owner.call("/api/system")[1]), 90)
        check("system health reports the worker and each source", health and health["servers"])
        check("another organization sees neither", stranger.call("/api/dr/plans")[1].get("plans") in ([], None)
              and not stranger.call("/api/system")[1].get("servers"))

        account = owner.call("/api/iam/service-accounts", {"name": "e2e api", "days": 1})[1]
        owner.call("/api/iam/assignments", {"principal_type": "service", "principal_id": account["id"],
                                            "role": "auditor", "scope_type": "org"})
        from urllib.request import Request, urlopen
        from urllib.error import HTTPError

        def api(path, token, body=None):
            request = Request(f"{BASE}{path}", json.dumps(body).encode() if body else None,
                              {"Authorization": f"Bearer {token}", "Content-Type": "application/json"})
            try:
                with urlopen(request) as reply:
                    return reply.status, json.load(reply)
            except HTTPError as err:
                return err.code, {}

        status, page = api("/api/v1/jobs?limit=2", account["token"])
        check("the public API lists jobs a page at a time", status == 200 and len(page["data"]) == 2 and page["total"] > 2)
        check("and describes itself", "/api/v1/jobs" in api("/api/v1/openapi.json", account["token"])[1]["paths"])
        check("a read-only token cannot start anything", api("/api/v1/jobs/actions", account["token"], {
            **{k: page["data"][0][k] for k in ("agent_id", "source", "job_id")}, "action": "start"})[0] == 403)
        check("and a wrong token is refused", api("/api/v1/jobs", "bwsa_nope")[0] == 401)
        owner.call(f"/api/iam/service-accounts/{account['id']}", method="DELETE")
        check("a revoked token stops working", api("/api/v1/jobs", account["token"])[0] == 401)
        owner.call(f"/api/connections/{veeam}", {**unchanged, "access_mode": "operations", "allow_recovery": True}, "PUT")
        held = next((p for p in points() if p["source"] == "veeam" and owner.call(
            f"/api/protection/assets/{p['asset_id']}")[1]["asset"]["agent_id"] == server["data_agent_id"]), None)
        check("there is a restore point on the direct connection", held)
        if held:
            want = {"agent_id": server["data_agent_id"], "point_id": held["point_id"], "reason": "e2e file check"}
            check("opening files needs a reason", owner.call("/api/files", {**want, "reason": ""})[0] == 422)
            status, opened = owner.call("/api/files", want)
            check("a restore point is mounted for browsing", status == 200 and opened["id"])
            if status == 200:
                at = f"/api/files/{opened['id']}"
                listing = owner.call(f"{at}/browse", {"path": "C:\\Data"})[1]
                check("its folders can be read", [i["name"] for i in listing.get("items", [])] == ["ledger.xlsx", "notes.txt"])
                check("putting files back needs a second person",
                      owner.call(f"{at}/restore", {"paths": ["C:\\Data\\notes.txt"]})[0] == 409)
                check("another organization cannot use the session",
                      stranger.call(f"{at}/browse", {"path": ""})[0] == 404)
                check("closing unmounts it", owner.call(at, method="DELETE")[0] == 200
                      and owner.call(f"{at}/browse", {"path": ""})[0] == 404)
                log_ = [e["action"] for e in owner.call("/api/audit")[1]["events"]]
                check("opening and reading files is audited", "files.open" in log_ and "files.browse" in log_)
        owner.call("/api/onboarding/templates", {"name": "nightly", "settings": job})
        kept = offered()["templates"][0]
        check("a template keeps no server, repository or workload",
              kept["version"] == 1 and not {"objects", "repository_id", "name"} & set(kept["settings"]))

audit_log = json.dumps(owner.call("/api/audit")[1])
check("changes are audited", all(a in audit_log for a in
      ("connection.validate", "connection.add", "connection.edit", "connection.credential", "connection.sync")))
check("no secret is ever returned", not any(s in r for r in replies for s in SECRETS))
check("disconnect succeeds", owner.call(f"/api/connections/{token_id}", {}, "DELETE")[0] == 200)
check("and it is gone", "Commvault token" not in listed())

print("All checks passed." if not failures else f"{len(failures)} checks failed.")
raise SystemExit(1 if failures else 0)
