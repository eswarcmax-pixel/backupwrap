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
latest = owner.call("/api/activity")[1]["actions"][0]
check("the agent runs the action and reports back", latest["status"] == "done")
check("history records the runs", len(owner.call("/api/history")[1]["events"]) >= 7)
status, report = owner.call("/api/reports/export.csv")
check("CSV export works", status == 200 and "SQL servers" in report)
check("alerts refuse internal addresses",
      owner.call("/api/alerts", {"url": "https://localhost/hook"}, "PUT")[0] == 422)

other = Client()
other.account("other")
other.call("/api/org", {"name": f"e2e other {RUN}"})
check("another customer sees none of the jobs", other.call("/api/dashboard")[1]["jobs"] == [])
check("another customer cannot act on them", other.call("/api/actions", request)[0] == 404)
check("another customer's CSV has none of the jobs", "SQL servers" not in other.call("/api/reports/export.csv")[1])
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
