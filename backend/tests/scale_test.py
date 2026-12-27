"""Time the main screens with a large synthetic organization, and check job history is read by id.
Run in the web container; it creates the data, measures and removes it:

    docker compose exec -T web python - < backend/tests/scale_test.py
"""

import http.cookiejar
import json
import secrets
import time
import urllib.parse
import urllib.request

from app import db
from app.audit import audit, job_resource

BASE, ORIGIN = "http://localhost:3000", "http://localhost:3100"
SERVERS, JOBS_EACH, DAYS = 50, 100, 30
COMPONENTS_EACH, ASSETS_EACH = 100, 100
opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))


def call(path, body=None):
    request = urllib.request.Request(BASE + path, json.dumps(body).encode() if body else None,
                                     {"Content-Type": "application/json", "Origin": ORIGIN})
    started = time.monotonic()
    with opener.open(request, timeout=120) as response:
        data = response.read()
    return json.loads(data), time.monotonic() - started, len(data)


db.pool.open(wait=True)
email, name = f"scale-{secrets.token_hex(4)}@e2e.test", f"e2e scale {secrets.token_hex(3)}"
call("/api/auth/sign-up", {"name": "s", "email": email, "password": secrets.token_urlsafe(16)})
org = call("/api/org", {"name": name})[0].get("id")
failed = 0
with db.system():
    org = db.one("select id from org where name = %s", name)["id"]
try:
    with db.for_org(org), db.transaction() as conn:
        for n in range(SERVERS):
            agent = f"scale-{org}-{n}"
            conn.execute("insert into agent (id, org_id, name, token_hash, last_seen) values (%s, %s, %s, %s, now())",
                         (agent, org, f"site {n:02}", agent))
            conn.execute("insert into server (agent_id, org_id, source, ok, last_success) values "
                         "(%s, %s, 'veeam', true, now())", (agent, org))
            conn.execute("insert into job (agent_id, org_id, source, job_id, name, type, state, raw_status, last_run, "
                         "actions) select %s, %s, 'veeam', 'job-' || i, 'Job ' || i, 'Backup', "
                         "(array['success','warning','failed'])[1 + i %% 3], 'x', now(), '{}' "
                         "from generate_series(1, %s) i", (agent, org, JOBS_EACH))
            conn.execute("insert into job_event (org_id, agent_id, source, job_id, name, state, at) "
                         "select %s, %s, 'veeam', 'job-' || i, 'Job ' || i, 'success', now() - make_interval(days => d) "
                         "from generate_series(1, %s) i, generate_series(0, %s) d", (org, agent, JOBS_EACH, DAYS - 1))
            conn.execute("insert into component (agent_id, org_id, source, component_id, type, name, status, links) "
                         "select %s, %s, 'veeam', 'proxy:' || i, 'proxy', 'proxy ' || i, 'online', "
                         "'[{\"to\": \"proxy:1\", \"kind\": \"runs on\"}]' from generate_series(1, %s) i",
                         (agent, org, COMPONENTS_EACH))
            conn.execute("insert into asset (id, org_id, key, agent_id, source, native_id, name, kind) "
                         "select %s || '-a' || i, %s, %s || ':veeam:' || i, %s, 'veeam', i::text, 'vm ' || i, 'VMware VM' "
                         "from generate_series(1, %s) i", (agent, org, agent, agent, ASSETS_EACH))
    agent = f"scale-{org}-0"
    with db.for_org(org):
        audit(org, "t", "operation.start", "Job 1", resource=job_resource(agent, "veeam", "job-1"))
        audit(org, "t", "operation.stop", "Job 1", resource=job_resource(f"scale-{org}-1", "veeam", "job-1"))
    print(f"data: {SERVERS} servers, {SERVERS * JOBS_EACH} jobs, {SERVERS * JOBS_EACH * DAYS} history rows, "
          f"{SERVERS * COMPONENTS_EACH} components, {SERVERS * ASSETS_EACH} workloads")
    one = urllib.parse.urlencode({"agent_id": agent, "source": "veeam", "job_id": "job-1"})
    for path in ("/api/dashboard", "/api/jobs", f"/api/jobs/detail?{one}", "/api/history", "/api/infrastructure",
                 "/api/protection"):
        times = []
        for _ in range(3):
            data, seconds, size = call(path)
            times.append(seconds)
        print(f"{path.split('?')[0]:20} median {sorted(times)[1] * 1000:7.0f} ms  {size / 1024:8.0f} KB")
    found = call("/api/audit?" + urllib.parse.urlencode({"resource": job_resource(agent, "veeam", "job-1"),
                                                         "name": "Job 1"}))[0]["events"]
    ok = [e["action"] for e in found] == ["operation.start"]
    failed += not ok
    print("PASS" if ok else f"FAIL {found}", "audit entries of a job with the same name elsewhere are not mixed in")
finally:
    with db.system():
        db.run("delete from org where id = %s", org)
        db.run("delete from users where email = %s", email)
    db.pool.close()
print("All checks passed." if not failed else f"{failed} failed.")
raise SystemExit(bool(failed))
