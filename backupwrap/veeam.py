"""Veeam Backup & Replication REST API (default port 9419).

Reference: https://helpcenter.veeam.com/references/vbr/13/rest/1.3-rev1/tag/Jobs
"""

import urllib.parse

from .common import Job, SourceError

PAGE_SIZE = 200

ACTIONS = {
    "running": ["stop"],
    "failed": ["retry", "start"],
    "warning": ["retry", "start"],
    "success": ["start"],
    "idle": ["start"],
}
# Sent explicitly so the server's defaults never decide these.
BODIES = {
    "start": {"performActiveFull": False},
    "stop": {"gracefulStop": True},
    "retry": {},
}


def _state(status, last_result):
    status = (status or "").lower()
    if status in ("running", "starting", "stopping"):
        return "running"
    if status == "disabled":
        return "disabled"
    result = (last_result or "").lower()
    if result in ("success", "warning", "failed"):
        return result
    if result == "none":
        return "idle"  # has not produced a result yet
    return "unknown"


class Veeam:
    name = "veeam"

    def __init__(self, http, username, password, api_version="1.3-rev1", allow_actions=False):
        self.allow_actions = allow_actions
        self.http = http
        self.username = username
        self.password = password
        self.api_version = api_version

    def _login(self):
        body = self.http.request(
            "POST",
            "/api/oauth2/token",
            headers={"x-api-version": self.api_version},
            form={
                "grant_type": "password",
                "username": self.username,
                "password": self.password,
            },
        )
        if not body.get("access_token"):
            raise SourceError("login did not return an access token")
        return body["access_token"]

    def _headers(self):
        return {
            "x-api-version": self.api_version,
            "Authorization": f"Bearer {self._login()}",
        }

    def act(self, job, action):
        self.http.request(
            "POST",
            f"/api/v1/jobs/{urllib.parse.quote(job.id, safe='')}/{action}",
            headers=self._headers(),
            json_body=BODIES[action],
        )
        return f"Veeam accepted the {action} request"

    def jobs(self):
        headers = self._headers()
        jobs, skip = [], 0
        while True:
            body = self.http.request(
                "GET",
                "/api/v1/jobs/states",
                headers=headers,
                query={"skip": skip, "limit": PAGE_SIZE},
            )
            if not isinstance(body.get("data"), list):
                raise SourceError("unexpected response from /api/v1/jobs/states")
            for item in body["data"]:
                state = _state(item.get("status"), item.get("lastResult"))
                jobs.append(
                    Job(
                        source=self.name,
                        id=str(item.get("id", "")),
                        name=item.get("name") or "(unnamed)",
                        type=item.get("type") or "",
                        state=state,
                        actions=list(ACTIONS.get(state, [])) if self.allow_actions else [],
                        raw_status=f"{item.get('status')} / {item.get('lastResult')}",
                        last_run=item.get("lastRun"),
                        next_run=item.get("nextRun"),
                    )
                )
            if len(body["data"]) < PAGE_SIZE:
                return jobs
            skip += PAGE_SIZE
