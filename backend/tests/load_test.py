"""Fifty direct connections to the simulators: how long the collector takes to read them all, and to read them again.

    BACKUPWRAP_OPEN_SIGNUP=true BACKUPWRAP_PLATFORM_ADMINS='*@e2e.test' docker compose --profile agent up -d --wait
    docker compose exec -T agent python - < backend/tests/load_test.py

Run in the agent container, like direct_test. It creates one "e2e load" organization and removes its connections.
The simulators are small and local: this measures BackupWrap's collector, not a vendor server or a network.
"""

import http.cookiejar
import json
import secrets
import time
import urllib.request

BASE, ORIGIN, RUN = "http://localhost:3000", "http://localhost:3100", secrets.token_hex(4)
COUNT = 50
opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))


def call(path, body=None, method=None):
    data = None if body is None else json.dumps(body).encode()
    request = urllib.request.Request(BASE + path, data, {"Content-Type": "application/json", "Origin": ORIGIN},
                                     method=method)
    with opener.open(request, timeout=90) as response:
        return json.loads(response.read())


def connection(n):
    vendor = "veeam" if n % 2 == 0 else "commvault"
    with open(f"/certs/{vendor}.pem", encoding="ascii") as handle:
        ca = handle.read()
    return {"vendor": vendor, "name": f"load {n:02}", "host": vendor, "port": 9419 if vendor == "veeam" else 8443,
            "path": "" if vendor == "veeam" else "/webconsole/api", "auth_method": "password", "access_mode": "monitor",
            "verify_tls": True, "credential": {"username": "backup-operator", "secret": "simulator-only", "ca_pem": ca}}


def listed():
    return call("/api/connections")["connections"]


def wait(condition, seconds=600):
    started = time.monotonic()
    while time.monotonic() - started < seconds:
        found = listed()
        if condition(found):
            return time.monotonic() - started, found
        time.sleep(3)
    return None, listed()


call("/api/auth/sign-up", {"name": "load", "email": f"load-{RUN}@e2e.test", "password": secrets.token_urlsafe(18)})
call("/api/org", {"name": f"e2e load {RUN}"})
ids, failed = [], 0
try:
    started = time.monotonic()
    ids = [call("/api/connections", connection(n))["id"] for n in range(COUNT)]
    print(f"added {COUNT} connections in {time.monotonic() - started:.0f} s")

    took, found = wait(lambda all_: all(c["health"] == "connected" and c["counts"]["jobs"] for c in all_))
    healthy = sum(c["health"] == "connected" for c in found)
    print(f"first synchronization: {healthy}/{COUNT} connected, " + (f"all after {took:.0f} s" if took is not None
                                                                     else "NOT all within 600 s"))
    failed += took is None
    before = {c["id"]: c["last_success"] for c in found}
    took, found = wait(lambda all_: all(c["last_success"] != before[c["id"]] for c in all_), 300)
    print("every connection read again " + (f"within {took:.0f} s of the first pass" if took is not None
                                            else "NOT within 300 s"))
    failed += took is None
    timings = []
    for _ in range(5):
        at = time.monotonic()
        listed()
        timings.append(time.monotonic() - at)
    print(f"connection list with {COUNT} servers: median {sorted(timings)[2] * 1000:.0f} ms")
    at = time.monotonic()
    jobs = call("/api/jobs")["jobs"]
    print(f"job list: {len(jobs)} jobs in {(time.monotonic() - at) * 1000:.0f} ms")
finally:
    for connection_id in ids:
        try:
            call(f"/api/connections/{connection_id}", {}, "DELETE")
        except OSError as err:
            print(f"could not remove {connection_id}: {err}")
print("All checks passed." if not failed else f"{failed} failed.")
raise SystemExit(bool(failed))
