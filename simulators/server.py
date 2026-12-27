"""A stand-in for a Veeam or Commvault server, for testing on this computer.

Answers only the REST calls BackupWrap's connectors make, with made-up jobs. It is not the
vendor's software, and passing against it does not prove a real server behaves the same way.

    VENDOR=veeam|commvault PASSWORD=... python server.py
"""

import base64
import json
import os
import pathlib
import secrets
import ssl
import subprocess
import threading
import time
import urllib.parse
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

VENDOR = os.environ["VENDOR"]
USERNAME = os.environ.get("USERNAME_", "backup-operator")
PASSWORD = os.environ["PASSWORD"]
PORT = {"veeam": 9419, "commvault": 8443}[VENDOR]
RUN_SECONDS = int(os.environ.get("RUN_SECONDS", "60"))  # how long a started job stays "running"

tokens = set()
lock = threading.Lock()


def hours_ago(hours):
    return time.time() - hours * 3600


def iso(epoch):
    return datetime.fromtimestamp(epoch, timezone.utc).isoformat()


# ---- Veeam: job definitions, each with its current status and last result ----

VEEAM = {job["id"]: job for job in (
    {"id": "7a1f0c52-prod-vms", "name": "Prod VMs - daily", "type": "VSphereBackup", "result": "Success", "last": hours_ago(6)},
    {"id": "3b9e4d10-sql", "name": "SQL servers", "type": "VSphereBackup", "result": "Failed", "last": hours_ago(5)},
    {"id": "c04d7e88-files", "name": "File server copy", "type": "BackupCopy", "result": "Warning", "last": hours_ago(11)},
    {"id": "9d22a6f1-dr", "name": "DR replica", "type": "VSphereReplica", "result": "Success", "last": hours_ago(2)},
)}


def veeam_states():
    now, rows = time.time(), []
    for job in VEEAM.values():
        until = job.get("until")
        if until and now >= until:  # the run finished
            job.update(result="Success", last=until, until=None)
        running = job.get("until") is not None
        rows.append({"id": job["id"], "name": job["name"], "type": job["type"],
                     "status": "Running" if running else "Inactive", "lastResult": job["result"],
                     "lastRun": iso(job["last"]), "nextRun": None})
    return rows


def veeam_action(job, action):
    veeam_states()
    running = job.get("until") is not None
    if (action == "stop") != running:
        return 409
    if action == "stop":
        job.update(until=None, result="Failed", last=time.time())
    else:
        job.update(until=time.time() + RUN_SECONDS, last=time.time())
    return 201


# ---- Commvault: job runs, newest first; every run gets a new job id ----

SUBCLIENTS = {
    "101": ("ora-db01", "Oracle", "default"),
    "102": ("fs01", "File System", "default"),
    "103": ("exch01", "Exchange Database", "default"),
}
RUNS = []
next_id = 5001


def add_run(subclient, status, started, until=None):
    global next_id
    RUNS.append({"id": next_id, "subclient": subclient, "status": status, "start": started, "until": until})
    next_id += 1
    return RUNS[-1]


for subclient, status, hours in (("101", "Completed", 8), ("102", "Failed", 30), ("103", "Completed", 9)):
    add_run(subclient, status, hours_ago(hours))


def commvault_jobs():
    now, rows = time.time(), []
    for run in reversed(RUNS):
        if run["until"] and now >= run["until"]:
            run.update(status="Completed", until=None)
        client, app, name = SUBCLIENTS[run["subclient"]]
        rows.append({"jobSummary": {
            "jobId": run["id"], "status": run["status"], "jobType": "Backup", "jobStartTime": int(run["start"]),
            "destClientName": client,
            "subclient": {"clientName": client, "appName": app, "backupsetName": "defaultBackupSet",
                          "subclientName": name, "subclientId": int(run["subclient"])}}})
    return rows


def start_run(subclient):
    return add_run(subclient, "Running", time.time(), time.time() + RUN_SECONDS)["id"]


class Handler(BaseHTTPRequestHandler):
    def reply(self, status, body=None):
        data = json.dumps(body or {}).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def body(self):
        return self.rfile.read(min(int(self.headers.get("Content-Length") or 0), 65536)).decode()

    def new_token(self):
        token = secrets.token_urlsafe(24)
        tokens.add(token)
        return token

    def do_GET(self):
        self.handle_request("GET")

    def do_POST(self):
        self.handle_request("POST")

    def handle_request(self, method):
        url = urllib.parse.urlparse(self.path)
        raw = self.body()
        if url.path == "/health":
            return self.reply(200, {"ok": True})
        with lock:
            (self.veeam if VENDOR == "veeam" else self.commvault)(method, url, raw)

    def veeam(self, method, url, raw):
        if not self.headers.get("x-api-version"):
            return self.reply(400, {"message": "x-api-version header is required"})
        if (method, url.path) == ("POST", "/api/oauth2/token"):
            form = dict(urllib.parse.parse_qsl(raw))
            if (form.get("username"), form.get("password")) != (USERNAME, PASSWORD):
                return self.reply(401)
            return self.reply(200, {"access_token": self.new_token(), "token_type": "bearer"})
        if self.headers.get("Authorization", "").removeprefix("Bearer ") not in tokens:
            return self.reply(401)
        if (method, url.path) == ("GET", "/api/v1/jobs/states"):
            query = dict(urllib.parse.parse_qsl(url.query))
            skip, limit = int(query.get("skip", 0)), int(query.get("limit", 200))
            return self.reply(200, {"data": veeam_states()[skip:skip + limit]})
        parts = url.path.strip("/").split("/")  # api v1 jobs <id> <action>
        if method == "POST" and len(parts) == 5 and parts[:3] == ["api", "v1", "jobs"] and parts[4] in ("start", "stop", "retry"):
            job = VEEAM.get(urllib.parse.unquote(parts[3]))
            if job:
                return self.reply(veeam_action(job, parts[4]))
        return self.reply(404)

    def commvault(self, method, url, raw):
        path = url.path.removeprefix("/webconsole/api")
        if (method, path) == ("POST", "/Login"):
            body = json.loads(raw or "{}")
            expected = base64.b64encode(PASSWORD.encode()).decode()
            if (body.get("username"), body.get("password")) != (USERNAME, expected):
                return self.reply(401)
            return self.reply(200, {"token": "QSDK " + self.new_token()})
        if self.headers.get("Authtoken", "").removeprefix("QSDK ") not in tokens:
            return self.reply(401)
        if (method, path) == ("GET", "/Job"):
            rows = commvault_jobs()
            offset, limit = int(self.headers.get("offset", 0)), int(self.headers.get("limit", 100))
            return self.reply(200, {"totalRecordsWithoutPaging": len(rows), "jobs": rows[offset:offset + limit]})
        parts = path.strip("/").split("/")
        if method == "POST" and len(parts) == 4 and parts[2] == "action":
            commvault_jobs()
            kind, key, action = parts[0], parts[1], parts[3]
            if kind == "Subclient" and action == "backup" and key in SUBCLIENTS:
                return self.reply(200, {"jobIds": [str(start_run(key))]})
            run = next((r for r in RUNS if str(r["id"]) == key), None)
            if kind == "Job" and run and action == "kill" and run["until"]:
                run.update(status="Killed", until=None)
                return self.reply(200, {"errorCode": 0})
            if kind == "Job" and run and action == "resubmit" and not run["until"]:
                return self.reply(200, {"jobIds": [str(start_run(run["subclient"]))]})
            return self.reply(200, {"errorCode": 2, "errorMessage": "Not possible for this job"})
        return self.reply(404)


def certificate():
    """A self-signed certificate, made once and kept on the volume (a throwaway key, simulator only)."""
    cert, key = f"/certs/{VENDOR}.pem", f"/certs/{VENDOR}.key"
    if pathlib.Path(cert).exists() and pathlib.Path(key).exists():
        return cert, key
    subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "825",
                    "-keyout", key, "-out", cert, "-subj", f"/CN={VENDOR}",
                    "-addext", f"subjectAltName=DNS:{VENDOR}"], check=True, capture_output=True)
    return cert, key


if __name__ == "__main__":
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain(*certificate())
    server = ThreadingHTTPServer(("0.0.0.0", PORT), Handler)
    server.socket = context.wrap_socket(server.socket, server_side=True)
    print(f"{VENDOR} simulator listening on {PORT}", flush=True)
    server.serve_forever()
