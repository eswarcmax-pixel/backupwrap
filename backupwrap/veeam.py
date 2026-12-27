"""Veeam Backup & Replication REST API (default port 9419).

References (see API-CAPABILITY-MATRIX.md for what each call was checked against):
https://helpcenter.veeam.com/references/vbr/13/rest/1.3-rev1/tag/Jobs
https://helpcenter.veeam.com/references/vbr/13/rest/1.3-rev3/tag/Sessions
https://helpcenter.veeam.com/references/vbr/13/rest/1.3-rev3/tag/Login
"""

import base64
import time
import urllib.parse
from datetime import datetime, timedelta, timezone

from .common import Job, SourceError, UNVALIDATED
from . import veeam_admin, veeam_jobs
from .veeam_infra import infrastructure
from .veeam_protection import protection

PAGE_SIZE = 200
JOB_PAGES = 250  # 50,000 jobs: beyond that the server is assumed to be ignoring `skip`
SESSION_PAGES = 5  # newest first, so this bounds history without missing recent runs
RUNS_PER_JOB = 20
# Newest first. Used when no api_version is configured: a server that does not know a
# revision is assumed to answer 400, and the next one is tried (not yet seen on a real server).
VERSIONS = ("1.3-rev3", "1.3-rev2", "1.3-rev1", "1.3-rev0")

ACTIONS = {
    "running": ["stop"],
    "failed": ["retry", "start", "disable"],
    "warning": ["retry", "start", "disable"],
    "success": ["start", "disable"],
    "idle": ["start", "disable"],
    "disabled": ["enable"],
}
# Sent explicitly so the server's defaults never decide these. None means no body.
BODIES = {
    "start": {"performActiveFull": False},
    "stop": {"gracefulStop": True},
    "retry": {},
    "enable": None,
    "disable": None,
    # Both documented for 1.3-rev3: JobStartSpec.performActiveFull, and POST /api/v1/jobs/{id}/clone without a body.
    "full": {"performActiveFull": True},
    "clone": None,
}
VERBS = {"full": "start"}  # an Active Full is a start with a different body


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


def _run(session):
    result = session.get("result") or {}
    ended = session.get("endTime")
    finished = str(session.get("state", "")).lower() == "stopped"
    state = str(result.get("result", "")).lower() if finished else "running"
    return {
        "run_id": str(session.get("id", "")),
        "state": state if state in ("success", "warning", "failed", "running") else "unknown",
        "raw_status": f"{session.get('state')} / {result.get('result')}",
        "started": session.get("creationTime"),
        "ended": ended,
        "progress": session.get("progressPercent"),
        "message": result.get("message") or None,
    }


class Veeam:
    name = "veeam"

    def __init__(self, http, username=None, password=None, api_version=None, allow_actions=False,
                 client_id=None, history_hours=168, allow_configuration=False, allow_infrastructure=False, allow_recovery=False, allow_failover=False):
        self.allow_actions = allow_actions
        self.allow_configuration = allow_configuration  # separate: it changes what is configured
        self.allow_infrastructure = allow_infrastructure
        self.allow_recovery, self.allow_failover = allow_recovery, allow_failover
        self.http = http
        self.username = username
        self.password = password  # the application's secret when client_id is set
        self.client_id = client_id
        self.history_hours = history_hours
        self.api_version = api_version
        self.versions = (api_version,) if api_version else VERSIONS
        self.token, self.expires = None, 0
        self.refresh = None  # users get one (24 hours); registered applications do not
        self.details = {}  # run id -> logs and per-workload results of finished runs
        self.history_error = None

    def capabilities(self):
        yes, no = {"status": "available"}, lambda why: {"status": "unavailable", "reason": why}
        return {
            "jobs": yes,
            "history": no(self.history_error) if self.history_error else yes,
            "logs": yes,
            "start": yes, "stop": yes, "retry": yes, "enable": yes, "disable": yes,
            "suspend": no("Veeam documents no suspend operation for jobs."),
            "resume": no("Veeam documents no resume operation for jobs."),
            "infrastructure": yes,
            "capacity": yes,
            **{key: yes if getattr(self.http, "simulator", False) else
               {"status": "unverified", "reason": "Documented, but not yet validated on a real server, so it is not offered."}
               for key in ("full", "clone", "create", "edit", *veeam_admin.OPERATIONS)},
        }

    def _simulated(self):
        """Is this one of our simulators? It only says so in a reply, so sign in first if nothing was sent yet."""
        if getattr(self.http, "requests", None) == 0:
            self._login()
        return getattr(self.http, "simulator", False)

    def _login(self):
        """A bearer token, reused until shortly before it expires (15 minutes by default)."""
        if self.token and time.monotonic() < self.expires:
            return self.token
        if self.refresh:
            try:
                body = self.http.request("POST", "/api/oauth2/token", headers={"x-api-version": self.api_version},
                                         form={"grant_type": "refresh_token", "refresh_token": self.refresh})
                if body.get("access_token"):
                    return self._keep(body)
            except SourceError:
                pass  # expired or revoked: sign in again
            self.refresh = None
        for version in self.versions:
            headers = {"x-api-version": version}
            if self.client_id:  # a registered application: no user password involved
                pair = ":".join(urllib.parse.quote(v, safe="") for v in (self.client_id, self.password))
                headers["Authorization"] = "Basic " + base64.b64encode(pair.encode()).decode()
                form = {"grant_type": "client_credentials"}
            else:
                form = {"grant_type": "password", "username": self.username, "password": self.password}
            try:
                body = self.http.request("POST", "/api/oauth2/token", headers=headers, form=form)
            except SourceError as err:
                if err.status == 400 and version != self.versions[-1]:
                    continue
                raise
            if not body.get("access_token"):
                raise SourceError("login did not return an access token")
            self.api_version = version
            return self._keep(body)

    def _keep(self, body):
        self.token, self.refresh = body["access_token"], body.get("refresh_token")
        self.expires = time.monotonic() + max(int(body.get("expires_in") or 900) - 60, 0)
        return self.token

    def _call(self, method, path, **kwargs):
        for attempt in (1, 2):
            token = self._login()
            headers = {"x-api-version": self.api_version, "Authorization": f"Bearer {token}"}
            try:
                return self.http.request(method, path, headers=headers, **kwargs)
            except SourceError as err:
                if err.status != 401 or attempt == 2:
                    raise
                self.token = None  # expired or revoked: a 401 means nothing was done

    def product_version(self):
        """GET /api/v1/serverInfo is documented for Backup Administrator only, so a smaller account gets none."""
        try:
            return str(self._call("GET", "/api/v1/serverInfo").get("buildVersion") or "")[:40] or None
        except SourceError:
            return None

    def actions_for(self, state, job_type):
        if not self.allow_actions:
            return []
        found = list(ACTIONS.get(state, []))
        if getattr(self.http, "simulator", False):
            if "start" in found and "backup" in job_type.lower():
                found.append("full")
            if self.allow_configuration and state != "running":
                found.append("clone")
        return found

    def create_job(self, request):
        if not (self.allow_actions and self.allow_configuration):
            raise SourceError("this connection does not allow configuration changes")
        if not self._simulated():
            raise SourceError("creating jobs has not been validated on a real server, so nothing is sent")
        return veeam_jobs.create(self, request)

    def edit_job(self, job_id, request):
        if not (self.allow_actions and self.allow_configuration):
            raise SourceError("this connection does not allow configuration changes")
        if not self._simulated():
            raise SourceError("changing jobs has not been validated on a real server, so nothing is sent")
        return veeam_jobs.edit(self, job_id, request)

    def operate(self, component_id, operation, request=None):
        if not (self.allow_actions and getattr(self, veeam_admin.MODE.get(operation, ""), False)):
            raise SourceError("this connection does not allow that kind of operation")
        if not self._simulated():
            raise SourceError("this operation has not been validated on a real server, so nothing is sent")
        return veeam_admin.operate(self, component_id, operation, request)

    def act(self, job, action):
        """Returns (what happened, the session id of the run it started, if any)."""
        if action in UNVALIDATED and not self._simulated():
            raise SourceError(f"'{action}' has not been validated on a real server, so it is not sent")
        options = {} if BODIES[action] is None else {"json_body": BODIES[action]}
        body = self._call("POST", f"/api/v1/jobs/{urllib.parse.quote(job.id, safe='')}/{VERBS.get(action, action)}",
                          **options)
        # for a clone this is the new job's id
        run_id = body.get("id") if action in ("start", "retry", "full", "clone") else None
        return f"Veeam accepted the {action} request", run_id

    def _sessions(self):
        """Recent executions by job id. History is extra: failing to read it must not hide the jobs."""
        since = datetime.now(timezone.utc) - timedelta(hours=self.history_hours)
        found = {}
        self.history_error = None
        try:
            for page in range(SESSION_PAGES):
                body = self._call("GET", "/api/v1/sessions", query={
                    "skip": page * PAGE_SIZE, "limit": PAGE_SIZE, "orderColumn": "CreationTime",
                    "orderAsc": "false", "createdAfterFilter": since.strftime("%Y-%m-%dT%H:%M:%SZ")})
                data = body.get("data") or []
                for session in data:
                    runs = found.setdefault(str(session.get("jobId", "")), [])
                    if session.get("id") and len(runs) < RUNS_PER_JOB:
                        runs.append(_run(session))
                if len(data) < PAGE_SIZE:
                    break
        except SourceError as err:
            self.history_error = str(err)
        return found

    def _details(self, run):
        """Log records and task results of one session, cached once it has finished."""
        run_id = run["run_id"]
        if run_id in self.details:
            return self.details[run_id]
        base = f"/api/v1/sessions/{urllib.parse.quote(run_id, safe='')}"
        found = {"logs": [], "items": []}
        try:
            records = self._call("GET", base + "/logs").get("records") or []
            found["logs"] = [{"at": r.get("startTime"), "status": r.get("status"), "title": r.get("title"),
                              "description": r.get("description")} for r in records[-100:]]
            tasks = self._call("GET", base + "/taskSessions", query={"limit": PAGE_SIZE}).get("data") or []
            for task in tasks:
                result = task.get("result") or {}
                found["items"].append({"name": task.get("name"), "result": result.get("result"),
                                       "message": result.get("message") or None, "state": task.get("state")})
        except SourceError:
            return found  # try again next time
        if run["state"] != "running":
            if len(self.details) > 2000:
                self.details.clear()
            self.details[run_id] = found
        return found

    def objects(self):
        return veeam_jobs.objects(self)

    def inventory(self):
        found = {**infrastructure(self), "protection": protection(self)}
        try:
            found["objects"] = veeam_jobs.objects(self)
            found["configurations"] = veeam_jobs.configurations(self)
        except SourceError as err:  # the list kept from the last complete read stays
            found["problems"].append({"part": "virtual infrastructure", "error": str(err), "kind": err.kind})
        return found

    def jobs(self):
        items, skip = [], 0
        for _ in range(JOB_PAGES):
            body = self._call("GET", "/api/v1/jobs/states", query={"skip": skip, "limit": PAGE_SIZE})
            if not isinstance(body.get("data"), list):
                raise SourceError("unexpected response from /api/v1/jobs/states")
            items += body["data"]
            if len(body["data"]) < PAGE_SIZE:
                break
            skip += PAGE_SIZE
        else:
            raise SourceError("the job list did not end; check the API version")
        sessions = self._sessions()
        jobs, fetched = [], 0
        for item in items:
            state = _state(item.get("status"), item.get("lastResult"))
            job_id = str(item.get("id", ""))
            runs = sessions.get(job_id, [])
            run_id = item.get("sessionId") or (runs[0]["run_id"] if runs else None)
            latest = next((r for r in runs if r["run_id"] == run_id), None)
            # Logs cost two requests a run, so only for jobs that need attention, a few per sync.
            if latest and state in ("failed", "warning", "running") and (run_id in self.details or fetched < 25):
                fetched += run_id not in self.details
                latest.update(self._details(latest))
            jobs.append(
                Job(
                    source=self.name,
                    id=job_id,
                    name=item.get("name") or "(unnamed)",
                    type=item.get("type") or "",
                    state=state,
                    actions=self.actions_for(state, item.get("type") or ""),
                    raw_status=f"{item.get('status')} / {item.get('lastResult')}",
                    last_run=item.get("lastRun"),
                    next_run=item.get("nextRun"),
                    run_id=run_id,
                    progress=item.get("progressPercent") if state == "running" else None,
                    message=latest and latest["message"],
                    runs=runs,
                    repository_id=item.get("repositoryId"),
                )
            )
        return jobs
