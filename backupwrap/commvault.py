"""Commvault REST API.

Reference: https://api.commvault.com/docs/latest/api/cv/JobOperations/get-list-of-jobs/

Commvault returns job *runs*, while Veeam returns job *definitions*. To compare
them, only the newest run of each client + subclient + job type is kept.
GET /Job is marked deprecated in Commvault's docs; if your release has removed
it, this is the file to change.

The action requests (kill, resubmit, subclient backup) have NOT been checked
against Commvault's documentation or a live server. They are offered for backup
jobs only, so a restore is never stopped or re-run from here.
"""

import base64
import urllib.parse
from datetime import datetime, timezone

from .common import Job, SourceError

PAGE_SIZE = 100


def _state(status):
    status = (status or "").lower()
    if "error" in status or "warning" in status:
        return "warning"
    if status in ("completed", "success"):
        return "success"
    if status.startswith("failed") or status in ("killed", "no run"):
        return "failed"
    if status in ("running", "waiting", "pending", "queued", "suspended"):
        return "running"
    return "unknown"


def _iso(epoch):
    if not epoch:
        return None
    return datetime.fromtimestamp(int(epoch), timezone.utc).isoformat()


def _errors(body):
    """Every object carrying an errorCode, wherever it sits in the reply."""
    if isinstance(body, dict):
        if "errorCode" in body:
            yield body
        for value in body.values():
            yield from _errors(value)
    elif isinstance(body, list):
        for value in body:
            yield from _errors(value)


class Commvault:
    name = "commvault"

    def __init__(self, http, username, password, lookback_hours=168, allow_actions=False):
        self.allow_actions = allow_actions
        self.http = http
        self.username = username
        self.password = password
        self.lookback_hours = lookback_hours

    def _login(self):
        body = self.http.request(
            "POST",
            "/Login",
            json_body={
                "username": self.username,
                "password": base64.b64encode(self.password.encode()).decode(),
            },
        )
        if not body.get("token"):
            raise SourceError("login did not return a token")
        return body["token"]

    def _actions(self, job_type, state, subclient_id):
        if not self.allow_actions or job_type.lower() != "backup":
            return []
        if state == "running":
            return ["stop"]
        actions = ["retry"] if state in ("failed", "warning") else []
        if subclient_id and state in ("failed", "warning", "success"):
            actions.append("start")
        return actions

    def act(self, job, action):
        query = None
        if action == "start":
            path = f"/Subclient/{urllib.parse.quote(job.ref, safe='')}/action/backup"
            query = {"backupLevel": "Incremental"}
        else:
            verb = {"stop": "kill", "retry": "resubmit"}[action]
            path = f"/Job/{urllib.parse.quote(job.id, safe='')}/action/{verb}"
        body = self.http.request(
            "POST", path, headers={"Authtoken": self._login()}, query=query
        )
        # Commvault can report a failure inside a successful HTTP response,
        # so require positive evidence that the request was accepted.
        codes = [e.get("errorCode") for e in _errors(body)]
        if any(codes):
            raise SourceError(f"Commvault refused the request (error {max(codes, key=bool)})")
        if body.get("jobIds"):
            return f"Commvault started job {', '.join(str(i) for i in body['jobIds'])}"
        if codes:
            return f"Commvault accepted the {action} request"
        raise SourceError("Commvault's reply did not confirm the request")

    def _summaries(self):
        token = self._login()
        offset = 0
        while True:
            body = self.http.request(
                "GET",
                "/Job",
                headers={
                    "Authtoken": token,
                    "limit": str(PAGE_SIZE),
                    "offset": str(offset),
                },
                query={"completedJobLookupTime": self.lookback_hours * 3600},
            )
            total = body.get("totalRecordsWithoutPaging")
            page = body.get("jobs", [])
            if total is None or not isinstance(page, list):
                raise SourceError("unexpected response from /Job")
            for entry in page:
                yield entry.get("jobSummary", {})
            offset += PAGE_SIZE
            if not page or offset >= total:
                return

    def jobs(self):
        latest = {}
        for summary in self._summaries():
            subclient = summary.get("subclient") or {}
            client = subclient.get("clientName") or summary.get("destClientName") or ""
            parts = [
                client,
                subclient.get("appName"),
                subclient.get("backupsetName"),
                subclient.get("subclientName"),
            ]
            job_type = summary.get("jobType") or ""
            key = (*parts, job_type) if any(parts) else (summary.get("jobId"),)
            start = int(summary.get("jobStartTime") or 0)
            if key in latest and latest[key][0] >= start:
                continue
            status = summary.get("status") or ""
            state = _state(status)
            subclient_id = str(subclient.get("subclientId") or "") or None
            latest[key] = (
                start,
                Job(
                    source=self.name,
                    id=str(summary.get("jobId", "")),
                    name=" / ".join(p for p in parts if p) or f"job {summary.get('jobId')}",
                    type=job_type,
                    state=state,
                    actions=self._actions(job_type, state, subclient_id),
                    ref=subclient_id,
                    raw_status=status,
                    last_run=_iso(start),
                ),
            )
        return [job for _, job in latest.values()]
