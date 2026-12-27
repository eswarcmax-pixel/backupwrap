"""Server onboarding end to end: the real app, the real agent code and the simulators.

    docker compose exec -T agent python - < backend/tests/connections_test.py

Run in the agent container, which can reach both the app and the simulators. Creates organizations named
"e2e ..."; delete them afterwards (see backend/tests/e2e.py --help-cleanup).
"""

import argparse
import http.cookiejar
import json
import os
import secrets
import tempfile
import urllib.error
import urllib.parse
import urllib.request

from backupwrap.agent import credential, cycle, post
from backupwrap.core import Cache, demo_sources
from backupwrap.managed import CredentialStore, Manager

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
            with self.opener.open(request, timeout=30) as response:
                status, raw = response.status, response.read().decode()
        except urllib.error.HTTPError as err:
            status, raw = err.code, err.read().decode()
        replies.append(raw)
        return status, json.loads(raw)


def pair(client, name):
    code = client.call("/api/agents/pairing-code", {})[1]["code"]
    return {"url": BASE, "token": post(BASE + "/api/agent/pair", {"code": code, "name": name})["token"]}


owner, stranger = Client("owner"), Client("stranger")
state = pair(owner, "onboarding site")
folder = tempfile.mkdtemp()
store = CredentialStore(os.path.join(folder, "credentials.json"))
cache, pending, manager = Cache([]), [], Manager(store, allow_actions=True, inventory_interval=60)


def sync(times=1):
    for _ in range(times):
        cycle(cache, state, pending, True, None, manager)


def listed(client=owner):
    return {c["name"]: c for c in client.call("/api/connections")[1]["connections"]}


def enter(connection_id, secret, username="backup-operator", ca=None, insecure=False, refresh=""):
    args = argparse.Namespace(action="set", connection=connection_id, username=username, ca_file=ca,
                              allow_insecure_tls=insecure)
    answers = iter([secret, refresh])
    return credential(args, state, store, ask=lambda _: next(answers), say=lambda _: username)


agent_id = owner.call("/api/connections")[1]["agents"][0]["id"]
base = {"vendor": "veeam", "name": "Veeam A", "host": "veeam", "port": 9419, "path": "", "agent_id": agent_id,
        "site": "Head office", "auth_method": "password", "access_mode": "monitor", "verify_tls": True}
for label, change in [("this machine", {"host": "localhost"}), ("a loopback address", {"host": "127.0.0.1"}),
                      ("a cloud metadata address", {"host": "169.254.169.254"}),
                      ("a URL instead of a host", {"host": "https://veeam"}),
                      ("a sign-in method of the other vendor", {"auth_method": "token"}),
                      ("a path with a query", {"path": "/a?b=1"})]:
    check(f"refuses {label}", owner.call("/api/connections", {**base, **change})[0] == 400)
check("another organization cannot use this agent", stranger.call("/api/connections", base)[0] == 404)

veeam = owner.call("/api/connections", base)[1]["id"]
check("names are unique", owner.call("/api/connections", base)[0] == 409)
cv = {**base, "vendor": "commvault", "name": "Commvault A", "host": "commvault", "port": 8443, "path": "/webconsole/api"}
cv_a = owner.call("/api/connections", cv)[1]["id"]
cv_b = owner.call("/api/connections", {**cv, "name": "Commvault B", "auth_method": "token", "path": "/commandcenter/api"})[1]["id"]
sync(2)
check("without a credential nothing is contacted", listed()["Veeam A"]["health"] == "needs_credentials")

enter(veeam, "simulator-only", ca="/certs/veeam.pem")
enter(cv_a, "simulator-only", ca="/certs/commvault.pem")
enter(cv_b, "sim-access-token", ca="/certs/commvault.pem", refresh="sim-refresh-token")
check("the credential file is private", os.stat(store.path).st_mode & 0o077 == 0)
for connection_id in (veeam, cv_a, cv_b):
    owner.call(f"/api/connections/{connection_id}/test", {})
sync(3)
found = listed()
for name in ("Veeam A", "Commvault A", "Commvault B"):
    c = found[name]
    check(f"{name} connects and discovers jobs", c["health"] == "connected" and c["counts"]["jobs"] > 0)
    check(f"{name} is marked as a simulator", c["simulator"] is True)
    detail = owner.call(f"/api/connections/{c['id']}")[1]
    steps = detail["test_result"] or []
    check(f"{name} passes all seven checks", len(steps) == 7 and not any(s["status"] in ("fail", "skipped") for s in steps))
    check(f"{name} has synchronization history", detail["history"] and detail["history"][0]["ok"])
check("Veeam reports its API revision", found["Veeam A"]["api_version"])
check("two servers of one vendor stay separate",
      found["Commvault A"]["counts"]["jobs"] == found["Commvault B"]["counts"]["jobs"] and
      len(owner.call("/api/dashboard")[1]["jobs"]) == sum(c["counts"]["jobs"] for c in found.values()))
check("the site is applied to its jobs", all(c["site"] == "Head office" for c in found.values()))
check("monitor mode offers no job actions", not any(j["actions"] for j in owner.call("/api/dashboard")[1]["jobs"]
                                                  if j.get("actions_allowed")))
check("another organization sees nothing", not listed(stranger))
check("another organization cannot open or change a connection",
      stranger.call(f"/api/connections/{veeam}")[0] == 404
      and stranger.call(f"/api/connections/{veeam}/test", {})[0] == 404
      and stranger.call(f"/api/connections/{veeam}/pause", {"paused": True})[0] == 404
      and stranger.call(f"/api/connections/{veeam}", base, "PUT")[0] == 404
      and stranger.call(f"/api/connections/{veeam}", {}, "DELETE")[0] == 404)
other_state = pair(stranger, "stranger site")
post(BASE + "/api/agent/sync", {"connections": [{"id": veeam, "credential": "present",
     "status": {"ok": False, "error": "forged", "error_kind": "auth"}}]}, other_state["token"])
check("another agent cannot report for this connection", listed()["Veeam A"]["health"] == "connected")

enter(veeam, "wrong", ca="/certs/veeam.pem")
owner.call(f"/api/connections/{veeam}/test", {})
sync(2)
steps = {s["step"]: s for s in owner.call(f"/api/connections/{veeam}")[1]["test_result"]}
check("a wrong password shows as authentication failed", listed()["Veeam A"]["health"] == "auth_failed"
      and steps["Authentication"]["status"] == "fail" and steps["Read permissions"]["status"] == "skipped")
check("the last known jobs are kept", listed()["Veeam A"]["counts"]["jobs"] > 0)
enter(veeam, "simulator-only", ca="/certs/commvault.pem")
owner.call(f"/api/connections/{veeam}/test", {})
sync(2)
check("an untrusted certificate shows as TLS validation failed", listed()["Veeam A"]["health"] == "tls_failed")
enter(veeam, "simulator-only", ca="/certs/veeam.pem")
sync(2)
check("rotating the credential recovers the connection", listed()["Veeam A"]["health"] == "connected")

owner.call(f"/api/connections/{veeam}", {**base, "host": "commvault", "port": 8443}, "PUT")
sync(2)
moved = listed()["Veeam A"]
check("a changed address does not receive the stored credential",
      moved["health"] == "needs_credentials" and moved["credential"] == "destination_changed")
owner.call(f"/api/connections/{veeam}", {**base, "verify_tls": False}, "PUT")
sync(2)
check("turning certificate checks off needs the agent's permission",
      listed()["Veeam A"]["credential"] == "insecure_tls_not_allowed")
owner.call(f"/api/connections/{veeam}", {**base, "access_mode": "operations"}, "PUT")
sync(2)
jobs = [j for j in owner.call("/api/dashboard")[1]["jobs"] if j["source"] == "veeam" and "start" in j["actions"]]
check("operate mode offers the vendor's job actions", jobs)
if jobs:
    status, reply = owner.call("/api/actions", {"agent_id": jobs[0]["agent_id"], "source": "veeam",
                                               "job_id": jobs[0]["job_id"], "action": "start", "confirm": True})
    check("an action is accepted", status == 200)
    sync(2)
    query = urllib.parse.urlencode({"agent_id": jobs[0]["agent_id"], "source": "veeam", "job_id": jobs[0]["job_id"]})
    operation = owner.call(f"/api/jobs/detail?{query}")[1]["operations"][0]
    check("the action ran through the connection's own credential",
          operation["status"] in ("accepted", "running", "completed"))

owner.call(f"/api/connections/{cv_a}/pause", {"paused": True})
sync(2)
check("a paused connection is not read", listed()["Commvault A"]["health"] == "paused")
owner.call(f"/api/connections/{cv_a}/pause", {"paused": False})
total = len(owner.call("/api/dashboard")[1]["jobs"])
gone = listed()["Commvault B"]["counts"]["jobs"]
check("disconnect succeeds", owner.call(f"/api/connections/{cv_b}", {}, "DELETE")[0] == 200)
sync(2)
check("disconnect removes only that server's records",
      "Commvault B" not in listed() and len(owner.call("/api/dashboard")[1]["jobs"]) == total - gone)

# A server already configured in an agent's file keeps working, and can be taken over with its history.
old_state = pair(owner, "legacy agent")
old_cache, old_manager = Cache(demo_sources()), Manager(CredentialStore(os.path.join(folder, "old.json")))
cycle(old_cache, old_state, [], False, None, old_manager)
legacy = next(c for c in listed().values() if not c["managed"] and c["vendor"] == "veeam")
check("file-configured servers are still listed", legacy["counts"]["jobs"] > 0)
check("sample data is marked as not coming from a vendor", legacy["simulator"] is True)
status, reply = owner.call("/api/connections", {**base, "name": "Adopted", "agent_id": legacy["agent_id"], "adopt": True})
check("it can be taken over", status == 200)
for _ in range(2):
    cycle(old_cache, old_state, [], False, None, old_manager)
adopted = listed()["Adopted"]
check("it is read from the file until a credential exists",
      adopted["health"] == "needs_credentials" and adopted["counts"]["jobs"] == legacy["counts"]["jobs"]
      and adopted["last_success"] > legacy["last_success"])
args = argparse.Namespace(action="set", connection=reply["id"], username="backup-operator",
                          ca_file="/certs/veeam.pem", allow_insecure_tls=False)
credential(args, old_state, old_manager.store, ask=lambda _: "simulator-only")
for _ in range(3):
    cycle(old_cache, old_state, [], False, None, old_manager)
adopted = listed()["Adopted"]
check("then it is read through the connection", adopted["health"] == "connected" and adopted["simulator"])
check("no second copy appears", sum(c["agent_id"] == legacy["agent_id"] and c["vendor"] == "veeam"
                                    for c in listed().values()) == 1)

audit_log = json.dumps(owner.call("/api/audit")[1])
check("changes are audited", all(a in audit_log for a in
      ("connection.add", "connection.edit", "connection.test", "connection.pause", "connection.disconnect")))
check("no secret ever reaches the app", not any(s in r for r in replies for s in SECRETS))

print("All checks passed." if not failures else f"{len(failures)} checks failed.")
raise SystemExit(1 if failures else 0)
