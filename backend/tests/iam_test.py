"""Security checks for identity and access management, against the running app.

    docker compose exec -T web python - < backend/tests/iam_test.py

Creates organizations named "e2e ..."; delete them afterwards (see backend/tests/e2e.py --help-cleanup).
"""

import http.cookiejar
import json
import secrets
import urllib.error
import urllib.parse
import urllib.request

from app import db
from app.iam import engine
from app.iam.routes import PUBLIC, PUBLIC_PREFIXES, ROUTES
from app.main import app

BASE, ORIGIN, RUN = "http://localhost:3000", "http://localhost:3100", secrets.token_hex(4)
failures = []


def check(label, condition):
    print(("PASS " if condition else "FAIL ") + label)
    if not condition:
        failures.append(label)


class Client:
    def __init__(self, who=None, token=None):
        self.opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
        self.token, self.password = token, secrets.token_urlsafe(18)
        if who:
            self.email = f"{who}-{RUN}@e2e.test"
            status, reply = self.call("/api/auth/sign-up", {"name": who, "email": self.email, "password": self.password})
            assert status == 200, reply

    def call(self, path, body=None, method=None):
        data = None if body is None else json.dumps(body).encode()
        headers = {"Content-Type": "application/json"}
        if self.token:
            headers["Authorization"] = f"Bearer {self.token}"
        else:
            headers["Origin"] = ORIGIN
        request = urllib.request.Request(BASE + path, data, headers, method=method)
        try:
            with self.opener.open(request, timeout=30) as response:
                status, raw = response.status, response.read()
        except urllib.error.HTTPError as err:
            status, raw = err.code, err.read()
        try:
            return status, json.loads(raw)
        except ValueError:
            return status, raw.decode("utf-8", "replace")

    def get(self, path):
        return self.call(path)[1]


def join(owner, who, role):
    person = Client(who)
    link = owner.call("/api/team/invitations", {"email": person.email, "role": role})[1]["link"]
    assert person.call(f"/api/team/invitations/{link.split('id=')[1]}/accept", {})[0] == 200
    person.member = next(m for m in owner.get("/api/iam/users")["members"] if m["email"] == person.email)["id"]
    return person


# ---- the decision function ----
role = [{"role": "r", "permissions": {"jobs.start"}, "scope_type": "site", "scope_id": "s1"}]
at_s1 = {"resource.site_id": "s1", "resource.environment": "production"}
deny = lambda conditions: [{"id": "p", "name": "p", "document": engine.validate(
    {"effect": "deny", "permissions": ["jobs.*"], "conditions": conditions})}]
decide = lambda resource, policies=(), permission="jobs.start": engine.decide(permission, {}, role, list(policies), resource)
check("default deny without a role", not decide(at_s1, permission="jobs.stop")["allowed"])
check("a site role covers its site only", decide(at_s1)["allowed"] and not decide({"resource.site_id": "s2"})["allowed"])
check("a site role is not organization-wide", not decide(None)["allowed"])
production = [{"attribute": "resource.environment", "op": "eq", "value": "production"}]
check("deny wins over the role", not decide(at_s1, deny(production))["allowed"])
check("an unknown attribute does not escape a deny", not decide({"resource.site_id": "s1"}, deny(production))["allowed"])
only = [{"id": "a", "name": "a", "document": engine.validate(
    {"effect": "allow", "permissions": ["jobs.start"], "conditions": [{"attribute": "context.mfa", "op": "eq", "value": True}]})}]
check("an allow condition must be met", not decide(at_s1, only)["allowed"])
check("an allow policy never grants by itself", not engine.decide("jobs.start", {}, [], only, at_s1,
                                                                  {"context.mfa": True})["allowed"])
for label, document in [("an unknown attribute", {"effect": "deny", "permissions": ["jobs.*"], "conditions": [{"attribute": "x", "op": "eq", "value": 1}]}),
                        ("code as an operator", {"effect": "deny", "permissions": ["jobs.*"], "conditions": [{"attribute": "resource.site", "op": "exec", "value": "1"}]}),
                        ("an unconditional allow", {"effect": "allow", "permissions": ["jobs.*"]}),
                        ("an unknown permission", {"effect": "deny", "permissions": ["root.all"]})]:
    try:
        engine.validate(document)
        check(f"refuses {label}", False)
    except ValueError:
        check(f"refuses {label}", True)

# ---- every route is classified ----
unlisted = [(m, r.path) for r in app.routes if getattr(r, "path", "").startswith("/api/") for m in r.methods - {"HEAD"}
            if (m, r.path) not in ROUTES and (m, r.path) not in PUBLIC and not r.path.startswith(PUBLIC_PREFIXES)]
check(f"every API route has a permission {unlisted or ''}", not unlisted)

# ---- every classified route refuses strangers and people without a role ----
import re
boss, nobody = Client("boss"), Client("nobody")
boss.call("/api/org", {"name": f"e2e sweep {RUN}"})
link = boss.call("/api/team/invitations", {"email": nobody.email, "role": "none"})[1]["link"]
nobody.call(f"/api/team/invitations/{link.split('id=')[1]}/accept", {})
anonymous, open_to_strangers, open_without_role = Client(), [], []
for (method, path), (permission, _) in ROUTES.items():
    url = re.sub(r"{[^}]+}", "x", path)
    send = None if method == "GET" else {}
    if anonymous.call(url, send, method)[0] != 401:
        open_to_strangers.append((method, path))
    if permission is not None and nobody.call(url, send, method)[0] != 403:
        open_without_role.append((method, path))
check(f"all {len(ROUTES)} routes require signing in {open_to_strangers or ''}", not open_to_strangers)
check(f"a member with no role reaches no permissioned route {open_without_role or ''}", not open_without_role)

# ---- an organization with two sites ----
owner, other = Client("owner"), Client("other")
owner.call("/api/org", {"name": f"e2e iam {RUN}"})
other.call("/api/org", {"name": f"e2e other {RUN}"})
org = owner.get("/api/auth/me")["org"]["id"]


def site_agent(name, site):
    code = owner.call("/api/agents/pairing-code", {})[1]["code"]
    token = Client().call("/api/agent/pair", {"code": code, "name": name})[1]["token"]
    agent = Client(token=token)
    report = {"actions_allowed": True, "sources": {"veeam": {"ok": True, "capabilities": {}}}, "jobs": [
        {"source": "veeam", "id": f"{name}-1", "name": f"{name} job", "type": "Backup", "state": "failed",
         "raw_status": "Failed", "actions": ["start", "retry"]}]}
    agent.call("/api/agent/sync", report)
    ident = next(a for a in owner.get("/api/agents")["agents"] if a["name"] == name)["id"]
    owner.call(f"/api/agents/{ident}/site", {"site": site}, "PUT")
    return ident, agent, report


north, north_agent, north_report = site_agent("north", "North")
south, south_agent, south_report = site_agent("south", "South")
for agent, report in ((north_agent, north_report), (south_agent, south_report)):
    agent.call("/api/agent/sync", report)
sites = {v: k for k, v in owner.get("/api/iam/catalog")["scopes"]["site"].items()}
start = lambda who, agent, job, action="start": who.call("/api/actions", {"agent_id": agent, "source": "veeam",
                                                                         "job_id": job, "action": action})

# ---- legacy roles keep what they had ----
admin, viewer, scoped = join(owner, "admin", "admin"), join(owner, "viewer", "member"), join(owner, "scoped", "none")
check("an invited admin can operate", admin.call("/api/audit")[0] == 200)
check("an admin cannot write access policies", admin.call("/api/iam/policies", {"name": "x", "document": {}})[0] == 403)
check("a viewer reads", len(viewer.get("/api/jobs")["jobs"]) == 2 and viewer.call("/api/report-center")[0] == 200)
check("a viewer changes nothing", start(viewer, north, "north-1")[0] == 403
      and viewer.call("/api/audit")[0] == 403 and viewer.call("/api/iam/users")[0] == 403
      and viewer.call("/api/team/invitations", {"email": "a@b.co", "role": "admin"})[0] == 403
      and not any(j["actions"] for j in viewer.get("/api/jobs")["jobs"]))
check("no role, nothing", scoped.call("/api/jobs")[0] == 403 and scoped.call("/api/dashboard")[0] == 403)

# ---- site scope reaches lists, counts, reports, exports and actions ----
status, _ = owner.call("/api/iam/assignments", {"principal_type": "user", "principal_id": scoped.member,
                       "role": "site_admin", "scope_type": "site", "scope_id": sites["North"]})
check("a site role can be assigned", status == 200)
names = lambda rows: {r["name"] for r in rows}
check("jobs are limited to the site", names(scoped.get("/api/jobs")["jobs"]) == {"north job"})
check("the dashboard is limited too", names(scoped.get("/api/dashboard")["jobs"]) == {"north job"}
      and len(scoped.get("/api/dashboard")["agents"]) <= 1 + 0)
check("history and activity are limited", names(scoped.get("/api/history")["events"]) <= {"north job"})
check("the other site's job cannot be opened", scoped.call(
    "/api/jobs/detail?" + urllib.parse.urlencode({"agent_id": south, "source": "veeam", "job_id": "south-1"}))[0] == 404)
body = {"template": "failed", "first": "2020-01-01", "last": "2020-06-01"}
check("reports run within the site", scoped.call("/api/report-center/preview", body)[0] == 200)
exported = scoped.call("/api/reports/export.csv")[1]
check("an export never names the other site", "south" not in str(exported))
check("acting on the other site is impossible", start(scoped, south, "south-1")[0] == 404)
bulk = scoped.call("/api/actions/bulk", {"action": "start", "jobs": [
    {"agent_id": south, "source": "veeam", "job_id": "south-1"}]})[1]
check("bulk operations are checked per job", bulk["results"][0]["ok"] is False)
check("acting inside the site works", start(scoped, north, "north-1")[0] == 200)
check("organization-wide changes are refused", scoped.call("/api/agents/pairing-code", {})[0] == 403
      and scoped.call("/api/maintenance", {"hours": 1, "reason": "all"})[0] == 403
      and scoped.call("/api/objectives", {"name": "x", "rpo_hours": 1})[0] == 403)
check("the other organization sees nothing", not other.get("/api/jobs")["jobs"]
      and other.call(f"/api/iam/users/{scoped.member}", {"role": "admin", "status": "active"}, "PUT")[0] == 404
      and start(other, north, "north-1")[0] == 404)

# ---- queued work is re-checked when permission goes away ----
assignment = next(a for a in owner.get("/api/iam/users")["assignments"] if a["principal_id"] == scoped.member)
owner.call(f"/api/iam/assignments/{assignment['id']}", {}, "DELETE")
sent = north_agent.call("/api/agent/sync", north_report)[1]["actions"]
check("a queued operation is not sent after the role is removed", not sent)
check("revocation takes effect at once", scoped.call("/api/jobs")[0] == 403)

# ---- groups, temporary access, custom roles, delegation ----
group = owner.call("/api/iam/groups", {"name": "Operators"})[1]["id"]
owner.call("/api/iam/assignments", {"principal_type": "group", "principal_id": group, "role": "backup_operator",
                                    "scope_type": "org"})
owner.call(f"/api/iam/groups/{group}/members", {"members": [scoped.member]}, "PUT")
check("a group gives its roles", len(scoped.get("/api/jobs")["jobs"]) == 2)
owner.call(f"/api/iam/groups/{group}/members", {"members": []}, "PUT")
check("leaving the group removes them", scoped.call("/api/jobs")[0] == 403)
owner.call("/api/iam/assignments", {"principal_type": "user", "principal_id": scoped.member, "role": "member",
                                    "scope_type": "org", "expires_at": "2099-01-01T00:00:00Z"})
check("temporary access works while valid", scoped.call("/api/jobs")[0] == 200)
db.pool.open(wait=True)
db.spanning.set(True)  # the test arranges rows across organizations
db.run("update role_assignment set expires_at = now() - interval '1 minute' where principal_id = %s", scoped.member)
check("expired access is gone", scoped.call("/api/jobs")[0] == 403)

role_id = owner.call("/api/iam/roles", {"name": "Delegator", "permissions": ["users.view", "users.manage", "roles.manage"]})[1]["id"]
owner.call("/api/iam/assignments", {"principal_type": "user", "principal_id": viewer.member, "role": role_id, "scope_type": "org"})
check("a delegate cannot create a stronger role", viewer.call("/api/iam/roles", {"name": "x", "permissions": ["agents.manage"]})[0] == 403)
check("a delegate cannot assign a stronger role", viewer.call("/api/iam/assignments", {"principal_type": "user",
      "principal_id": scoped.member, "role": "admin", "scope_type": "org"})[0] == 403)
check("a delegate cannot make an owner", viewer.call(f"/api/iam/users/{scoped.member}", {"role": "owner", "status": "active"}, "PUT")[0] == 403)
check("nobody changes their own access", viewer.call(f"/api/iam/users/{viewer.member}", {"role": "admin", "status": "active"}, "PUT")[0] == 403
      and viewer.call("/api/iam/assignments", {"principal_type": "user", "principal_id": viewer.member, "role": "member", "scope_type": "org"})[0] == 403)

# ---- policies ----
env = [{"attribute": "resource.tags", "op": "contains", "value": "frozen"}]
policy = owner.call("/api/iam/policies", {"name": "Freeze", "document": {"effect": "deny", "permissions": ["jobs.start"], "conditions": env}})[1]["id"]
owner.call("/api/iam/resource-attributes", {"resource_type": "server", "resource_id": f"{north}:veeam", "tags": ["frozen"]}, "PUT")
owner.call("/api/iam/resource-attributes", {"resource_type": "server", "resource_id": f"{south}:veeam", "tags": ["open"]}, "PUT")
check("a draft policy does nothing", start(admin, north, "north-1", "retry")[0] in (200, 409))
check("activation works", owner.call(f"/api/iam/policies/{policy}/status", {"status": "active", "version": 1})[0] == 200)
check("the policy denies the tagged server", start(admin, north, "north-1")[0] == 403)
check("and leaves the other", start(admin, south, "south-1")[0] == 200)
check("a stale editor cannot overwrite", owner.call(f"/api/iam/policies/{policy}", {"name": "Freeze", "version": 99,
      "document": {"effect": "deny", "permissions": ["jobs.start"]}}, "PUT")[0] == 409)
owner.call(f"/api/iam/policies/{policy}/status", {"status": "disabled", "version": 1})
simulated = owner.call("/api/iam/simulate", {"principal_id": viewer.member, "permission": "jobs.start",
                       "resource_type": "server", "resource_id": f"{north}:veeam"})[1]
check("the simulator explains a refusal", simulated["allowed"] is False and simulated["reason"])
hide = owner.call("/api/iam/policies", {"name": "Hide frozen", "document": {"effect": "deny", "permissions": ["jobs.view"],
                  "principals": {"users": [admin.get("/api/auth/me") and ""]}, "conditions": env}})[1]
owner.call(f"/api/iam/policies/{hide['id']}", {}, "DELETE")
hide = owner.call("/api/iam/policies", {"name": "Hide frozen", "document": {"effect": "deny", "permissions": ["jobs.view"], "conditions": env}})[1]["id"]
owner.call(f"/api/iam/policies/{hide}/status", {"status": "active", "version": 1})
check("a deny on viewing filters lists by attribute", names(admin.get("/api/jobs")["jobs"]) == {"south job"})
owner.call(f"/api/iam/policies/{hide}/status", {"status": "disabled", "version": 1})

# ---- approvals ----
rule = owner.call("/api/iam/policies", {"name": "Four eyes", "document": {"effect": "require_approval", "permissions": ["jobs.retry"]}})[1]["id"]
owner.call(f"/api/iam/policies/{rule}/status", {"status": "active", "version": 1})
north_agent.call("/api/agent/sync", north_report)
db.run("update action_request set status = 'completed' where org_id = %s", org)
status, reply = start(admin, north, "north-1", "retry")
check("a sensitive action becomes a request", status == 409 and "approval" in reply["error"])
check("nothing is queued yet", not north_agent.call("/api/agent/sync", north_report)[1]["actions"])
request = next(a for a in admin.get("/api/approvals")["approvals"] if a["status"] == "pending")
check("self-approval is refused", admin.call(f"/api/approvals/{request['id']}/decide", {"approve": True})[0] == 403)
check("no decision without a justification", owner.call(f"/api/approvals/{request['id']}/decide", {"approve": True})[0] == 409)
check("only the requester can justify", owner.call(f"/api/approvals/{request['id']}", {"justification": "not mine"}, "PUT")[0] == 404)
admin.call(f"/api/approvals/{request['id']}", {"justification": "Failed overnight", "ticket": "CHG-1"}, "PUT")
check("a viewer cannot approve", viewer.call(f"/api/approvals/{request['id']}/decide", {"approve": True})[0] == 403)
result = owner.call(f"/api/approvals/{request['id']}/decide", {"approve": True})[1]
check("approval runs exactly that operation", result.get("status") == "executed")
check("an approval cannot be used twice", owner.call(f"/api/approvals/{request['id']}/decide", {"approve": True})[0] == 409)
sent = north_agent.call("/api/agent/sync", north_report)[1]["actions"]
check("the approved operation reaches the agent once", [a["action"] for a in sent] == ["retry"])
db.run("update action_request set status = 'completed' where org_id = %s", org)
start(admin, north, "north-1", "retry")
altered = next(a for a in admin.get("/api/approvals")["approvals"] if a["status"] == "pending")
admin.call(f"/api/approvals/{altered['id']}", {"justification": "again please"}, "PUT")
db.run("update approval set payload = jsonb_set(payload, '{job_id}', '\"other\"') where id = %s", altered["id"])
check("an altered request is not run", owner.call(f"/api/approvals/{altered['id']}/decide", {"approve": True})[1]["status"] == "failed")
owner.call(f"/api/iam/policies/{rule}/status", {"status": "disabled", "version": 1})

# ---- role assignments and disconnections can be held too ----
def held(permission):
    rule = owner.call("/api/iam/policies", {"name": f"Hold {permission}", "document": {
        "effect": "require_approval", "permissions": [permission]}})[1]["id"]
    owner.call(f"/api/iam/policies/{rule}/status", {"status": "active", "version": 1})
    return rule


def approve_newest(requester, approver):
    request = next(a for a in requester.get("/api/approvals")["approvals"] if a["status"] == "pending")
    requester.call(f"/api/approvals/{request['id']}", {"justification": "agreed change"}, "PUT")
    return approver.call(f"/api/approvals/{request['id']}/decide", {"approve": True})[1]


second = join(owner, "second", "admin")
rule = held("users.manage")
grant = {"principal_type": "user", "principal_id": scoped.member, "role": "report_viewer", "scope_type": "org"}
holds = lambda: [a["role"] for a in owner.get("/api/iam/users")["assignments"] if a["principal_id"] == scoped.member]
status, _ = second.call("/api/iam/assignments", grant)
check("a role assignment can be held for approval", status == 409 and "report_viewer" not in holds())
check("and applies once approved", approve_newest(second, owner).get("status") == "executed" and "report_viewer" in holds())
owner.call(f"/api/iam/policies/{rule}/status", {"status": "disabled", "version": 1})

connection = owner.call("/api/connections", {"vendor": "veeam", "name": "held", "host": "veeam.example.test",
                        "port": 9419, "agent_id": north, "auth_method": "password"})[1]["id"]
listed = lambda: [c["id"] for c in owner.get("/api/connections")["connections"]]
rule = held("connections.delete")
status, _ = second.call(f"/api/connections/{connection}", {}, "DELETE")
check("a disconnection can be held for approval", status == 409 and connection in listed())
check("and happens once approved", approve_newest(second, owner).get("status") == "executed"
      and connection not in listed())
owner.call(f"/api/iam/policies/{rule}/status", {"status": "disabled", "version": 1})

# ---- service accounts ----
account = owner.call("/api/iam/service-accounts", {"name": "reporting", "days": 30})[1]
robot = Client(token=account["token"])
check("a new service account can do nothing", robot.call("/api/jobs")[0] == 403)
check("it cannot be given administrative powers", owner.call("/api/iam/assignments", {"principal_type": "service",
      "principal_id": account["id"], "role": "owner", "scope_type": "org"})[0] == 400)
owner.call("/api/iam/assignments", {"principal_type": "service", "principal_id": account["id"], "role": "report_viewer",
                                    "scope_type": "site", "scope_id": sites["North"]})
check("it is limited to its role and site", robot.call("/api/report-center")[0] == 200 and robot.call("/api/jobs")[0] == 403
      and robot.call("/api/iam/users")[0] == 403 and robot.call("/api/views")[0] == 403)
check("the secret is stored only as a hash", not db.one("select 1 from service_account where token_hash = %s", account["token"])
      and account["token"] not in json.dumps(owner.get("/api/iam/service-accounts")))
rotated = owner.call(f"/api/iam/service-accounts/{account['id']}/rotate", {"name": "reporting"})[1]
check("rotation ends the old secret", robot.call("/api/report-center")[0] == 401
      and Client(token=rotated["token"]).call("/api/report-center")[0] == 200)
owner.call(f"/api/iam/service-accounts/{account['id']}", {}, "DELETE")
check("revocation ends it", Client(token=rotated["token"]).call("/api/report-center")[0] == 401)

# ---- suspension, sessions, settings, reviews, audit ----
listed = owner.get("/api/iam/sessions")["sessions"]
mine = next(s for s in listed if s["email"] == viewer.email)
check("an administrator can end a session", owner.call(f"/api/iam/sessions/{mine['id']}", {}, "DELETE")[0] == 200
      and viewer.call("/api/jobs")[0] == 401)
owner.call(f"/api/iam/users/{admin.member}", {"role": "admin", "status": "suspended"}, "PUT")
check("suspension ends access and sessions", admin.call("/api/jobs")[0] == 401)
check("history keeps the name", any(e["actor"] == admin.email for e in owner.get("/api/audit")["events"]))
db.run("update session set auth_at = now() - interval '1 hour' where user_id = (select id from users where email = %s)", owner.email)
check("sensitive changes ask to confirm identity", owner.call("/api/iam/service-accounts", {"name": "late"})[0] == 428)
check("a wrong password does not", owner.call("/api/auth/step-up", {"value": "nope"})[0] == 403)
check("the right one does", owner.call("/api/auth/step-up", {"value": owner.password})[0] == 200
      and owner.call("/api/iam/service-accounts", {"name": "late"})[0] == 200)
check("requiring two-factor needs it first", owner.call("/api/iam/settings", {"require_mfa": True, "session_hours": 8}, "PUT")[0] == 409)
review = owner.call("/api/iam/reviews", {"name": "Quarterly"})[1]["id"]
items = owner.get("/api/iam/reviews")["reviews"][0]["items"]
target = next(i for i in items if i["principal"] == scoped.email or i["principal"] == viewer.email and "Delegator" in i["detail"])
check("a review removes access", owner.call(f"/api/iam/reviews/{review}/items/{target['id']}", {"keep": False})[0] == 200)
check("it cannot be completed with lines open", owner.call(f"/api/iam/reviews/{review}/complete", {})[0] == 409)
for statement in ("update audit_event set actor = 'x' where org_id = %s", "delete from audit_event where org_id = %s"):
    try:
        db.run(statement, org)
        check("audit history cannot be changed", False)
    except Exception:
        check("audit history cannot be changed", True)

print("All checks passed." if not failures else f"{len(failures)} checks failed.")
raise SystemExit(1 if failures else 0)
