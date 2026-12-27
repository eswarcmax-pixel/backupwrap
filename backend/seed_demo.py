"""Create a demo account on a local install, pair the agent container and write DEMO-LOGIN.md.

    python backend/seed_demo.py
"""

import os
import http.cookiejar
import json
import secrets
import subprocess
import urllib.request
from pathlib import Path

BASE = "http://localhost:3100"
ROOT = Path(__file__).resolve().parents[1]
# A simple local test login. Change the password before anyone else can reach this install.
email = "admin@backup.local"
# Chosen by you, or made up for this install; written only to DEMO-LOGIN.md, which is not committed.
password = os.environ.get("BACKUPWRAP_DEMO_PASSWORD") or secrets.token_urlsafe(12)
opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))


def call(path, body):
    request = urllib.request.Request(BASE + path, json.dumps(body).encode(),
                                     {"Content-Type": "application/json", "Origin": BASE})
    with opener.open(request, timeout=30) as response:
        return json.load(response)


def compose(*args):
    subprocess.run(["docker", "compose", *args], cwd=ROOT, check=True)


call("/api/auth/sign-up", {"name": "Alex Morgan", "email": email, "password": secrets.token_urlsafe(15)})
subprocess.run(["docker", "compose", "exec", "-T", "web", "python", "-c",
                "from app import db\nfrom app.security import hash_password\ndb.pool.open(wait=True)\n"
                f"db.run('update users set password_hash = %s where email = %s', hash_password({password!r}), {email!r})"],
               cwd=ROOT, check=True)
call("/api/org", {"name": "Acme IT"})
code = call("/api/agents/pairing-code", {})["code"]
compose("run", "--rm", "--build", "agent", "backupwrap.agent", "pair", "--url", "http://localhost:3000",
        "--code", code, "--name", "Head office", "--state", "/state/agent.json")
compose("up", "-d", "agent")
(ROOT / "DEMO-LOGIN.md").write_text(
    f"# Local demo login\n\nOpen {BASE}/sign-in\n\n- Email: `{email}`\n- Password: `{password}`\n\n"
    "Sample data only. Do not use this password anywhere else.\n", encoding="utf-8")
print("Demo account ready. The login is in DEMO-LOGIN.md")
