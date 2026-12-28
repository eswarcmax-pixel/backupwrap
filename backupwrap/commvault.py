"""Commvault REST API.

Reference: https://api.commvault.com/docs/latest/api/cv/JobOperations/get-list-of-jobs/

Commvault returns job *runs*, while Veeam returns job *definitions*. Runs are grouped by
subclient and job type: that group is the job, identified by the subclient's numeric id, and
each run keeps its own job id. GET /Job is marked deprecated in Commvault's docs. Its
replacements (Jobs/active, Jobs/history) are documented without a method or path, so they
are not used yet; if your release has removed GET /Job, this is the file to change.

The action requests (kill, resubmit, subclient backup) have NOT been checked
against Commvault's documentation or a live server. They are offered for backup
jobs only, so a restore is never stopped or re-run from here.
"""

import base64
import threading
import time
import urllib.parse
from datetime import datetime, timezone

from .common import Job, SourceError, UNVALIDATED
from . import commvault_admin
from .commvault_infra import discover, first

PAGE_SIZE = 100
RUNS_PER_JOB = 20
DETAILS_PER_SYNC = 50
TOKEN_SECONDS = 600  # the documented default lifetime is 30 minutes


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


def _size(value):
    if not isinstance(value, (int, float)) or value <= 0:
        return None
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if value < 1024 or unit == "TB":
            return f"{value:.0f} {unit}" if unit == "B" else f"{value:.1f} {unit}"
        value /= 1024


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

    api_version = None

    def __init__(self, http, username, password, lookback_hours=168, allow_actions=False, access_token=None,
                 refresh_token=None, on_renewed=None, unverified=False, allow_configuration=False,
                 allow_infrastructure=False, allow_recovery=False):
        # With an access token (sent as a bearer token) no password is used.
        self.access_token, self.refresh_token, self.on_renewed = access_token, refresh_token, on_renewed
        self.allow_actions = allow_actions
        self.allow_configuration = allow_configuration  # separate: it changes what is configured
        self.allow_infrastructure, self.allow_recovery = allow_infrastructure, allow_recovery
        self.checkpoint, self.signing_in = {}, threading.Lock()  # where the last sync of details stopped
        self.unverified = unverified  # offer Resubmit although its request is unconfirmed
        self.http = http
        self.username = username
        self.password = password
        self.lookback_hours = lookback_hours
        self.token, self.expires = None, 0
        self.job_details = {}  # (job id, status) -> facts, so a finished job is asked about once

    def _details(self, run_id, status):
        """POST /JobDetails only reads. A job it cannot be read for simply shows fewer facts."""
        if (run_id, status) not in self.job_details:
            if not run_id.isdigit() or len(self.job_details) >= 5000:
                return {}
            body = self._call("POST", "/JobDetails", json_body={"jobId": int(run_id), "showAttempt": True})
            detail = first(body, "job", "jobDetail")
            if not isinstance(detail, dict):
                return {}
            general, figures = first(detail, "generalInfo") or {}, first(detail, "detailInfo") or {}
            self.job_details[(run_id, status)] = {k: str(v)[:200] for k, v in (
                ("storage_policy", first(general, "storagePolicy", "storagePolicyName")),
                ("media_agent", first(general, "mediaAgent", "mediaAgentName")),
                ("delay_reason", first(detail, "progressInfo", "reasonForJobDelay")),
                ("failed_items", figures.get("failures")), ("skipped_items", figures.get("skippedItems")),
                ("streams", figures.get("numOfStreams")), ("objects", figures.get("numOfObjects")),
                ("throughput", figures.get("throughPut"))) if v not in (None, "")}
        return self.job_details[(run_id, status)]

    def capabilities(self):
        yes = {"status": "available"}
        no = lambda why: {"status": "unavailable", "reason": why}
        unproven = {"status": "unverified", "reason": "The method and path have not been confirmed against "
                    "official documentation or a real CommServe, so it is not offered on a real server."}
        return {
            "jobs": {"status": "unverified", "reason": "GET /Job is marked deprecated by Commvault."},
            "history": {"status": "available"},
            "logs": no("The job log endpoint is documented without a method or path."),
            "start": yes,
            "stop": {"status": "available", "reason": "Kill is documented; not yet tried on a real CommServe."},
            "retry": unproven,
            "enable": no("Not implemented for Commvault."),
            "disable": no("Not implemented for Commvault."),
            # pause and resume are listed in the API library; their replies and the full backup level are not
            **{key: yes if getattr(self.http, "simulator", False) else
               {"status": "unverified", "reason": "Listed by Commvault, but not yet validated on a real CommServe, so it is not offered."}
               for key in ("full", "suspend", "resume")},
            **{key: yes if getattr(self.http, "simulator", False) else
               {"status": "unverified", "reason": "Built from Commvault's API pages and SDK; not yet validated on a real CommServe, so it is not offered."}
               for key in commvault_admin.OPERATIONS},
            "infrastructure": {"status": "unverified", "reason": "Read as Commvault's Python SDK reads it; not yet "
                               "tried on a real CommServe."},
            "capacity": no("Library and storage pool capacity fields have not been verified."),
        }

    def inventory(self):
        """What the CommServe lists, plus which clients recent jobs protected."""
        clients, jobs = {}, {}
        for job in self.jobs():
            if job.workload:
                clients[job.workload["id"]] = job.workload["name"]
                jobs.setdefault(job.workload["id"], []).append(job.id)
        # A listed client is not thereby a protected workload, so workloads stay those jobs show: never complete,
        # and no recovery points.
        protection = {"ok": True, "complete": False, "points_collected": False, "problems": [
            "Commvault workloads are the client computers seen in recent jobs. Recovery points are not collected."],
            "assets": [{"id": f"client:{key}", "name": name, "kind": "Client computer", "platform": "",
                        "jobs": jobs[key]} for key, name in clients.items()]}
        found = discover(self, clients, self.checkpoint)
        self.checkpoint = found["checkpoint"]
        return {**found, "protection": protection}

    def _simulated(self):
        """Is this one of our simulators? It only says so in a reply, so sign in first if nothing was sent yet."""
        if getattr(self.http, "requests", None) == 0:
            self._login()
        return getattr(self.http, "simulator", False)

    def _login(self):
        with self.signing_in:
            return self._signed_in()

    def _signed_in(self):
        if self.token and time.monotonic() < self.expires:
            return self.token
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
        self.token, self.expires = body["token"], time.monotonic() + TOKEN_SECONDS
        return self.token

    def _renew(self):
        """POST /V4/AccessToken/Renew. The request is documented; the reply's field names are not, so they are
        assumed to match the request's. https://documentation.commvault.com/11.42/software/using_refresh_tokens_to_renew_access_tokens.html
        """
        body = self.http.request("POST", "/V4/AccessToken/Renew",
                                 headers={"Authorization": f"Bearer {self.access_token}"},
                                 json_body={"accessToken": self.access_token, "refreshToken": self.refresh_token})
        if not body.get("accessToken") or not body.get("refreshToken"):
            raise SourceError("the token could not be renewed: unexpected reply. Create a new access token.", kind="auth")
        self.access_token, self.refresh_token = body["accessToken"], body["refreshToken"]
        if self.on_renewed:
            self.on_renewed(self.access_token, self.refresh_token)

    def _call(self, method, path, headers=None, **kwargs):
        """A GET that is refused for now (rate limit, gateway) is tried again after a pause. Nothing else is."""
        for pause in (1, 3, None):
            try:
                return self._send(method, path, headers, **kwargs)
            except SourceError as err:
                if method != "GET" or pause is None or err.status not in (429, 502, 503, 504):
                    raise
                time.sleep(pause)

    def _send(self, method, path, headers=None, **kwargs):
        if self.access_token:
            for attempt in (1, 2):
                token = self.access_token
                try:
                    return self.http.request(method, path, headers={
                        "Authorization": f"Bearer {token}", **(headers or {})}, **kwargs)
                except SourceError as err:
                    if err.status != 401 or attempt == 2 or not self.refresh_token:
                        raise
                    with self.signing_in:  # a refresh token works once: only the first to be refused renews
                        if token == self.access_token:
                            self._renew()
        for attempt in (1, 2):
            try:
                return self.http.request(method, path, headers={"Authtoken": self._login(), **(headers or {})}, **kwargs)
            except SourceError as err:
                if err.status != 401 or attempt == 2:
                    raise
                self.token = None  # expired or revoked: a 401 means nothing was done

    def product_version(self):
        """GET /CommServ appears in Commvault's API reference; its reply has not been checked on a server."""
        try:
            return str(self._call("GET", "/CommServ").get("csVersionInfo") or "")[:40] or None
        except SourceError:
            return None

    def _actions(self, job_type, state, subclient_id, paused=False):
        if not self.allow_actions or job_type.lower() != "backup":
            return []
        # Kill is in Commvault's API library (POST /Job/{jobId}/action/kill). Resubmit is not listed there,
        # so a real CommServe is never offered it.
        proven = self.unverified or getattr(self.http, "simulator", False)
        lab = getattr(self.http, "simulator", False)
        if state == "running":
            return (["stop", "resume"] if paused else ["stop", "suspend"]) if lab else ["stop"]
        actions = ["retry"] if proven and state in ("failed", "warning") else []
        if subclient_id and state in ("failed", "warning", "success"):
            actions.append("start")
            if lab:
                actions.append("full")
        return actions

    def operate(self, component_id, operation, request=None):
        switch = commvault_admin.MODE.get(operation)
        if not (self.allow_actions and (switch is None or getattr(self, switch, False))):
            raise SourceError("this connection does not allow that kind of operation")
        if not self._simulated():
            raise SourceError("this operation has not been validated on a real CommServe, so nothing is sent")
        return commvault_admin.operate(self, component_id, operation, request)

    def act(self, job, action):
        """Returns (what happened, the job id of the run it started, if any)."""
        query = None
        if action in UNVALIDATED and not self._simulated():
            raise SourceError(f"'{action}' has not been validated on a real CommServe, so it is not sent")
        if action in ("start", "full"):
            path = f"/Subclient/{urllib.parse.quote(job.ref, safe='')}/action/backup"
            query = {"backupLevel": "Full" if action == "full" else "Incremental"}
        else:
            verb = {"stop": "kill", "retry": "resubmit", "suspend": "pause", "resume": "resume"}[action]
            if not job.run_id:
                raise SourceError("this job has no run to act on")
            path = f"/Job/{urllib.parse.quote(job.run_id, safe='')}/action/{verb}"
        body = self._call("POST", path, query=query)
        # Commvault can report a failure inside a successful HTTP response,
        # so require positive evidence that the request was accepted.
        codes = [e.get("errorCode") for e in _errors(body)]
        if any(codes):
            raise SourceError(f"Commvault refused the request (error {max(codes, key=bool)})")
        if body.get("jobIds"):
            ids = [str(i) for i in body["jobIds"]]
            return f"Commvault started job {', '.join(ids)}", ids[0]
        if codes:
            verb = {"start": "Backup Now", "full": "Full backup", "stop": "Kill", "retry": "Resubmit",
                    "suspend": "Suspend", "resume": "Resume"}[action]
            return f"Commvault accepted the {verb} request", None
        raise SourceError("Commvault's reply did not confirm the request")

    def _summaries(self):
        offset = 0
        while True:
            body = self._call(
                "GET",
                "/Job",
                headers={"limit": str(PAGE_SIZE), "offset": str(offset)},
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
            if offset >= PAGE_SIZE * 500:
                raise SourceError("the job list did not end; check the lookback period")

    def jobs(self):
        groups = {}
        for summary in self._summaries():
            subclient = summary.get("subclient") or {}
            subclient_id = str(subclient.get("subclientId") or "") or None
            job_type = summary.get("jobType") or ""
            run_id = str(summary.get("jobId", ""))
            key = f"cv:{subclient_id}:{job_type}" if subclient_id else f"cv:run:{run_id}"
            groups.setdefault(key, []).append((int(summary.get("jobStartTime") or 0), run_id, summary))

        jobs = []
        for key, found in groups.items():
            found.sort(key=lambda item: (item[0], item[1]), reverse=True)
            runs = []
            for start, run_id, summary in found[:RUNS_PER_JOB]:
                state = _state(summary.get("status"))
                runs.append({
                    "run_id": run_id,
                    "state": state,
                    "raw_status": summary.get("status") or "",
                    "started": _iso(start),
                    "ended": _iso(summary.get("jobEndTime")),
                    "progress": summary.get("percentComplete"),
                    "message": summary.get("pendingReason") or None,
                })
            summary, latest = found[0][2], runs[0]
            subclient = summary.get("subclient") or {}
            client = subclient.get("clientName") or summary.get("destClientName") or ""
            parts = [client, subclient.get("appName"), subclient.get("backupsetName"), subclient.get("subclientName")]
            subclient_id = str(subclient.get("subclientId") or "") or None
            job_type = summary.get("jobType") or ""
            jobs.append(Job(
                source=self.name,
                id=key,
                name=" / ".join(p for p in parts if p) or f"job {latest['run_id']}",
                type=job_type,
                state=latest["state"],
                actions=self._actions(job_type, latest["state"], subclient_id,
                                      "suspend" in str(latest["raw_status"]).lower()),
                ref=subclient_id,
                raw_status=latest["raw_status"],
                last_run=latest["started"],
                run_id=latest["run_id"],
                progress=latest["progress"] if latest["state"] == "running" else None,
                message=latest["message"],
                runs=runs,
                native={key: str(value) for key, value in (
                    ("client", client), ("cv_agent", subclient.get("appName")),
                    ("backup_set", subclient.get("backupsetName")), ("subclient", subclient.get("subclientName")),
                    ("backup_level", summary.get("backupLevelName")), ("job_phase", summary.get("currentPhaseName")),
                    ("application_size", _size(summary.get("sizeOfApplication"))),
                    ("media_size", _size(summary.get("sizeOfMediaOnDisk")))) if value},
                workload={"id": str(subclient["clientId"]), "name": client or "client"}
                if subclient.get("clientId") else None,
            ))
        # only runs that need explaining, newest first, so one sync stays a bounded number of requests
        wanted = sorted((j for j in jobs if j.state in ("failed", "warning", "running")),
                        key=lambda j: j.last_run or "", reverse=True)
        for job in wanted[:DETAILS_PER_SYNC]:
            try:
                job.native.update(self._details(job.run_id, job.raw_status))
            except SourceError as err:
                if err.status in (401, 403, 404):
                    break  # this account or release does not give job details
        return jobs
