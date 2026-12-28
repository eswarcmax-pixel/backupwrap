"""A stand-in for a Veeam or Commvault server, for testing on this computer.

Answers only the REST calls BackupWrap's connectors make, with made-up jobs and infrastructure.
Response shapes follow the samples in the vendor documentation where it has them; the Commvault
job shapes are the connector's own assumptions. It is not the vendor's software, and passing
against it does not prove a real server behaves the same way.

    VENDOR=veeam|commvault PASSWORD=... python server.py
"""

import re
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

TOKEN_SECONDS = int(os.environ.get("TOKEN_SECONDS", "900"))
tokens = {}  # token -> when it stops working
lock = threading.Lock()
access_pair = ["sim-access-token", "sim-refresh-token"]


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
        session = SESSIONS_BY_JOB[job["id"]][0]
        if not running and session["ended"] is None:  # the run finished or was stopped
            session.update(ended=job["last"], result=job["result"])
        rows.append({"id": job["id"], "name": job["name"], "type": job["type"],
                     "status": "Disabled" if job.get("disabled") else "Running" if running else "Inactive",
                     "lastResult": job["result"], "lastRun": iso(job["last"]), "nextRun": None,
                     "sessionId": session["id"], "repositoryId": job["repository"],
                     "progressPercent": progress(session) if running else 100})
    return rows


# Sessions: one per run, newest first.
SESSIONS_BY_JOB = {}
MESSAGES = {"Failed": "Sample failure: the guest could not be quiesced.",
            "Warning": "Sample warning: one file was locked and skipped.", "Success": "", "None": ""}
REPOSITORY_OF = ("rep-main", "ext-01", "rep-hardened", "ext-02")


def add_session(job, started, result=None, ended=None):
    session = {"id": f"{job['id']}-run-{len(SESSIONS_BY_JOB.get(job['id'], [])) + 1}", "job": job,
               "started": started, "ended": ended, "result": result or "None"}
    SESSIONS_BY_JOB.setdefault(job["id"], []).insert(0, session)
    return session


for index, job in enumerate(VEEAM.values()):
    job["repository"] = REPOSITORY_OF[index]
    add_session(job, job["last"] - 1500, job["result"], job["last"])


def progress(session):
    return 100 if session["ended"] else min(int(100 * (time.time() - session["started"]) / RUN_SECONDS), 99)


def session_body(session):
    return {"id": session["id"], "jobId": session["job"]["id"], "name": session["job"]["name"],
            "sessionType": "BackupJob", "creationTime": iso(session["started"]),
            "endTime": iso(session["ended"]) if session["ended"] else None,
            "state": "Stopped" if session["ended"] else "Working", "progressPercent": progress(session),
            "result": {"result": session["result"], "message": MESSAGES.get(session["result"], ""),
                       "isCanceled": False}}


def session_logs(session):
    records = [{"id": 1, "status": "Succeeded", "startTime": iso(session["started"]), "updateTime": None,
                "title": "Job started (simulator)", "description": ""}]
    if session["result"] in ("Failed", "Warning"):
        records.append({"id": 2, "status": session["result"], "startTime": iso(session["ended"]), "updateTime": None,
                        "title": MESSAGES[session["result"]], "description": ""})
    return {"totalRecords": len(records), "records": records}


def task_sessions(session):
    names = [f"{session['job']['name'].split()[0].lower()}-vm{n:02}" for n in (1, 2)]
    return [{"id": f"{session['id']}-{n}", "sessionId": session["id"], "name": name,
             "state": "Stopped" if session["ended"] else "Working",
             "result": {"result": session["result"] if n else "Success",
                        "message": MESSAGES.get(session["result"], "") if n else ""}}
            for n, name in enumerate(names)]


# Infrastructure, with the field names of the documented response samples.
MANAGED = [{"type": "WindowsHost", "id": "srv-vbr", "name": "vbr01.sim.local", "status": "Available"},
           {"type": "LinuxHost", "id": "srv-proxy", "name": "proxy02.sim.local", "status": "Available"},
           {"type": "LinuxHost", "id": "srv-hard", "name": "hardened01.sim.local", "status": "Available"}]
PROXIES = [{"type": "ViProxy", "id": "proxy-1", "name": "VMware proxy 1", "hostId": "srv-vbr",
            "hostName": "vbr01.sim.local", "isDisabled": False, "isOnline": True, "isOutOfDate": False},
           {"type": "ViProxy", "id": "proxy-2", "name": "VMware proxy 2", "hostId": "srv-proxy",
            "hostName": "proxy02.sim.local", "isDisabled": False, "isOnline": False, "isOutOfDate": False}]


def repository(key, name, kind, host, capacity, free, used):
    return {"type": kind, "id": key, "name": name, "hostId": host, "hostName": next(
        (s["name"] for s in MANAGED if s["id"] == host), ""), "path": f"/backups/{key}", "capacityGB": capacity,
        "freeGB": free, "usedSpaceGB": used, "isOnline": True, "isOutOfDate": False}


REPOSITORIES = [repository("rep-main", "Main repository", "WinLocal", "srv-vbr", 10240.0, 3174.4, 6605.1),
                repository("rep-hardened", "Hardened repository", "LinuxHardened", "srv-hard", 20480.0, 1433.6, 17100.0),
                repository("ext-01", "SOBR extent 1", "LinuxLocal", "srv-proxy", 8192.0, 4915.2, 3000.0),
                repository("ext-02", "SOBR extent 2", "LinuxLocal", "srv-proxy", 8192.0, 5734.4, 2100.0),
                repository("rep-s3", "Object storage", "AmazonS3", None, 0, 0, 1240.5)]
SCALE_OUT = [{"id": "sobr-1", "name": "Scale-out repository", "performanceTier": {"performanceExtents": [
    {"id": "ext-01", "name": "SOBR extent 1"}, {"id": "ext-02", "name": "SOBR extent 2"}]},
    "capacityTier": {"isEnabled": False}, "archiveTier": {"isEnabled": False}}]
GROUPS = [{"type": "IndividualComputers", "id": "pg-1", "name": "Physical servers"}]


# Protected objects, with the field names of the documented response samples.
STARTED = time.time()
BACKUPS = {  # backup id -> (job id or None for a job since removed, name, repository)
    "bk-prod": ("7a1f0c52-prod-vms", "Prod VMs - daily", "rep-main"),
    "bk-sql": ("3b9e4d10-sql", "SQL servers", "ext-01"),
    "bk-files": ("c04d7e88-files", "File server copy", "rep-hardened"),
    "bk-old": ("0f0f0f0f-removed", "Retired lab job", "rep-main"),
}
OBJECTS = [  # id, backup, object id, name, platform, hours since the newest restore point, hours between points
    ("obj-1", "bk-prod", "vm-101", "prod-vm01", "VMware", 6, 24),
    ("obj-2", "bk-prod", "vm-102", "prod-vm02", "VMware", 6, 24),
    ("obj-3", "bk-prod", "vm-103", "prod-web01", "VMware", 6, 24),
    ("obj-4", "bk-sql", "vm-201", "sql-vm01", "VMware", 29, 24),
    ("obj-5", "bk-sql", "vm-202", "sql-vm02", "VMware", 29, 24),
    ("obj-6", "bk-files", "host-7", "files01", "WindowsPhysical", 11, 24),
    ("obj-7", "bk-old", "vm-900", "lab-vm07", "VMware", 400, 24),
]


def veeam_backups():
    return [{"id": key, "jobId": job, "name": name, "jobType": "Backup", "platformName": "VMware",
             "creationTime": iso(hours_ago(24 * 30)), "repositoryId": repository,
             "repositoryName": next(r["name"] for r in REPOSITORIES if r["id"] == repository)}
            for key, (job, name, repository) in BACKUPS.items()]


def veeam_objects():
    return [{"id": key, "backupId": backup, "objectId": object_id, "name": name, "type": "VM",
             "platformName": platform, "platformId": platform.lower(), "restorePointsCount": 10}
            for key, backup, object_id, name, platform, _, _ in OBJECTS]


def veeam_points(object_key):
    veeam_states()
    found = next((o for o in OBJECTS if o[0] == object_key), None)
    if not found:
        return []
    key, backup, _, name, platform, newest, every = found
    times = [STARTED - (newest + n * every) * 3600 for n in range(10)]
    # A run that succeeds while the simulator is up creates a new restore point.
    times += [s["ended"] for s in SESSIONS_BY_JOB.get(BACKUPS[backup][0], [])
              if s["ended"] and s["ended"] > STARTED and s["result"] in ("Success", "Warning")]
    return [{"id": f"{key}-rp-{int(at)}", "name": name, "backupId": backup, "platformName": platform,
             "platformId": platform.lower(), "creationTime": iso(at), "type": "Full" if n % 7 == 6 else "Increment",
             "malwareStatus": "Clean", "allowedOperations": ["StartViVMInstantRecovery"], "backupFileId": f"file-{n}"}
            for n, at in enumerate(sorted(times, reverse=True))]


def veeam_infrastructure(path, query):
    """The list behind an infrastructure path, or None if this is not one."""
    base = "/api/v1/backupInfrastructure"
    if path == f"{base}/repositories/states":
        if query.get("sobrIdFilter"):
            return [r for r in REPOSITORIES if r["id"].startswith("ext-")] if query["sobrIdFilter"] == "sobr-1" else []
        if query.get("excludeExtents") == "true":
            return [r for r in REPOSITORIES if not r["id"].startswith("ext-")]
        return REPOSITORIES
    if path == f"{base}/mountServers":  # the id is the managed server's id
        return [{"id": MANAGED[0]["id"], "type": "Windows", "isDefault": True}]
    if path == f"{base}/wanAccelerators":
        return [{"id": "wan-1", "name": "wan01", "server": {"hostId": MANAGED[0]["id"], "streamsCount": 5,
                 "trafficPort": 6165}, "cache": {"cacheSize": 100, "cacheSizeUnit": "GB"}}]
    if path == "/api/v1/replicas":
        return [{"id": "rep-dr-web01", "type": "Snapshot", "jobId": "dr", "name": "prod-web01_replica",
                 "platformName": "VMware", "creationTime": iso(hours_ago(24 * 20)), "state": REPLICA_STATE["rep-dr-web01"],
                 "restorePointsCount": 7, "replicaSizeBytes": 42 * 1024 ** 3}]
    if path == "/api/v1/malwareDetection/events":
        return [{"id": "mw-1", "type": "EncryptedData", "typeDisplayName": "Encrypted data", "severity": "Suspicious",
                 "state": "Created", "detectionTimeUtc": iso(hours_ago(30)), "source": "InternalVeeamDetector",
                 "machine": {"displayName": "files01"}, "details": "Simulated event"}]
    return {f"{base}/managedServers": MANAGED, f"{base}/proxies/states": PROXIES,
            f"{base}/scaleOutRepositories": SCALE_OUT, "/api/v1/agents/protectionGroups": GROUPS}.get(path)


VM_ROOT = "vcenter01.sim.local"


def veeam_inventory():
    names = ["prod-vm01", "prod-vm02", "prod-web01", "sql-vm01", "sql-vm02", "new-app01", "test-vm09"]
    return [{"platform": "VSphere", "hostName": VM_ROOT, "name": name, "type": "VirtualMachine", "objectId": f"vm-{n + 101}"}
            for n, name in enumerate(names)]


def veeam_create(spec):
    """A new job holding what was sent, listed with the others from now on."""
    template = next(iter(VEEAM.values()))
    key = f"new-{len(VEEAM)}"
    job = {**template, "id": key, "name": spec["name"], "until": None, "result": "None", "disabled": False,
           "repository": spec["storage"]["backupRepositoryId"], "spec": {**spec, "id": key, "isDisabled": False}}
    VEEAM[key] = job
    add_session(job, time.time(), "None", time.time())
    return job["spec"]


OPERATION_SESSIONS = {}
MOUNTS = {}
REPLICA_STATE = {"rep-dr-web01": "Ready"}
REPLICA_AFTER = {"failoverNow": "Failover", "plannedFailover": "Failover", "undoFailover": "Ready",
                 "permanentFailover": "PermanentFailover", "failbackToProduction": "ReadyToSwitch",
                 "switchToProduction": "Failback", "commitFailback": "Ready", "undoFailback": "Failover"}
FILES = {"": [("C:", "Drive", 0)], "C:": [("C:\\Data", "Folder", 0), ("C:\\Windows", "Folder", 0)],
         "C:\\Data": [("C:\\Data\\ledger.xlsx", "File", 48213), ("C:\\Data\\notes.txt", "File", 912)]}
FLR = set()


def veeam_files(method, path, raw):
    """Guest file restore: mount, browse, restore, unmount."""
    parts = path.strip("/").split("/")
    if method == "POST" and path == "/api/v1/restore/flr":
        key = f"flr-{len(FLR) + 1}"
        FLR.add(key)
        return 201, {"sessionId": key, "type": "Windows", "restorePointId": json.loads(raw)["restorePointId"]}
    if method == "GET" and parts[:3] == ["api", "v1", "tasks"] and len(parts) == 4:
        return 200, {"id": parts[3], "state": "Stopped", "result": "Success"}
    session = parts[-2] if len(parts) > 3 else ""
    if method != "POST" or session not in FLR:
        return None
    if parts[-1] == "unmount":
        FLR.discard(session)
        return 201, operation_session()
    if parts[-1] == "browse":
        folder = json.loads(raw)["path"]
        items = [{"location": full, "name": full.rsplit("\\", 1)[-1], "type": kind, "size": size,
                  "modifiedDate": iso(hours_ago(30))} for full, kind, size in FILES.get(folder, [])]
        return 200, {"path": folder, "items": items, "pagination": {"total": len(items)}}
    if parts[-1] == "restore":
        return 201, {"id": "task-1", "state": "Working", "result": "None"}
    return None


VEEAM_RECOVERY = "/api/v1/restore/instantRecovery/vSphere/vm"


def operation_session():
    key = f"op-{len(OPERATION_SESSIONS) + 1}"
    OPERATION_SESSIONS[key] = {"id": key, "state": "Stopped", "result": {"result": "Success"}}
    return OPERATION_SESSIONS[key]


def veeam_recovery(method, path, raw):
    """Instant Recovery mounts and replica failover. Returns (status, body) or None if the path is neither."""
    parts = path.strip("/").split("/")
    if path == VEEAM_RECOVERY and method == "GET":
        return 200, {"data": list(MOUNTS.values())}
    if path == VEEAM_RECOVERY and method == "POST":
        spec = json.loads(raw)
        key = f"mount-{len(MOUNTS) + 1}"
        MOUNTS[key] = {"id": key, "sessionId": key, "state": "Mounted", "spec": spec,
                       "vmName": spec["destination"]["restoredVmName"]}
        return 201, operation_session()
    if method == "POST" and path.startswith(VEEAM_RECOVERY) and parts[-1] == "unmount" and parts[-2] in MOUNTS:
        del MOUNTS[parts[-2]]
        return 200, operation_session()
    if parts[:3] == ["api", "v1", "replicas"] and len(parts) >= 4 and parts[3] in REPLICA_STATE and method == "GET":
        if len(parts) == 4:
            return 200, {"id": parts[3], "state": REPLICA_STATE[parts[3]]}
        return 200, {"data": [{"id": f"{parts[3]}-p{n}", "creationTime": iso(hours_ago(24 * n + 2))} for n in range(3)]}
    if method == "POST" and parts[:2] == ["api", "v1"] and parts[2] in ("failover", "failback"):
        body = json.loads(raw)
        points = body.get("replicaPointIds") or [i["replicaPointId"] for i in body["restorePointFailbackItems"]]
        for point in points:
            REPLICA_STATE[point.rsplit("-p", 1)[0]] = REPLICA_AFTER[parts[3]]
        return 201, {"data": [operation_session()]}
    return None


def veeam_operation(parts):
    """proxies/{id}/enable|disable, repositories/rescan, managedServers/{id}/rescan, scale-out maintenance."""
    if parts[3] == "proxies" and len(parts) == 6 and parts[5] in ("enable", "disable"):
        proxy = next((p for p in PROXIES if p["id"] == parts[4]), None)
        if not proxy:
            return 404, None
        proxy["isDisabled"] = parts[5] == "disable"
        return 204, None
    return 201, operation_session()


def job_model(job):
    """The job's full settings, made once and kept, so that edits stay."""
    if "spec" not in job:
        names = {"Prod VMs - daily": ["prod-vm01", "prod-vm02", "prod-web01"], "SQL servers": ["sql-vm01", "sql-vm02"]}
        job["spec"] = {
            "id": job["id"], "name": job["name"], "type": job["type"], "description": "", "isHighPriority": False,
            "virtualMachines": {"includes": [{"platform": "VSphere", "hostName": VM_ROOT, "name": n, "type": "VirtualMachine"}
                                             for n in names.get(job["name"], [])]},
            "storage": {"backupRepositoryId": job["repository"], "backupProxies": {"autoSelectEnabled": True},
                        "retentionPolicy": {"type": "RestorePoints", "quantity": 14}},
            "schedule": {"runAutomatically": True, "daily": {"isEnabled": True, "localTime": "22:00", "dailyKind": "Everyday"},
                         "retry": {"isEnabled": True, "retryCount": 3, "awaitMinutes": 10}}}
    return {**job["spec"], "isDisabled": bool(job.get("disabled"))}


def veeam_clone(job):
    copy = {**job, "id": f"{job['id']}-clone{len(VEEAM)}", "name": f"{job['name']}_clone", "until": None,
            "result": "None", "disabled": True}
    VEEAM[copy["id"]] = copy
    add_session(copy, time.time(), "None", time.time())
    return {"id": copy["id"], "name": copy["name"]}


def veeam_action(job, action):
    veeam_states()
    running = job.get("until") is not None
    if action in ("enable", "disable"):
        if running:
            return 400, None
        job["disabled"] = action == "disable"
        return 204, None
    if (action == "stop") != running or job.get("disabled"):
        return 400, None
    if action == "stop":
        job.update(until=None, result="Failed", last=time.time())
        veeam_states()
        return 201, session_body(SESSIONS_BY_JOB[job["id"]][0])
    job.update(until=time.time() + RUN_SECONDS, last=time.time(), result="None")
    return 201, session_body(add_session(job, time.time()))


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
            "backupLevelName": "Incremental", "sizeOfApplication": 5368709120, "sizeOfMediaOnDisk": 734003200,
            "subclient": {"clientName": client, "appName": app, "backupsetName": "defaultBackupSet",
                          "subclientName": name, "subclientId": int(run["subclient"]),
                          "clientId": int(run["subclient"]) - 90}}})
    return rows


def start_run(subclient):
    return add_run(subclient, "Running", time.time(), time.time() + RUN_SECONDS)["id"]


CV_CLIENTS = {int(sub) - 90: (name, app) for sub, (name, app, _) in SUBCLIENTS.items()}
CV_SUBCLIENTS = {int(sub): (int(sub) - 90, name, app) for sub, (name, app, _) in SUBCLIENTS.items()}


CV_MADE = {"backupsets": [], "subclients": [], "plans": {}}  # what has been created, forgotten on restart


def commvault_read(method, path, query):
    """Made-up answers to BackupWrap's reads, shaped as Commvault's API pages and SDK show them."""
    if method == "POST" and path == "/JobDetails":
        return {"job": {"jobDetail": {
            "generalInfo": {"storagePolicy": {"storagePolicyName": "Gold", "storagePolicyId": 9},
                            "mediaAgent": {"mediaAgentName": "ma01"}},
            "detailInfo": {"failures": 2, "numOfStreams": 4, "numOfObjects": 1200},
            "progressInfo": {"reasonForJobDelay": "Sample delay reason"}}}}
    if method != "GET":
        return None
    if re.fullmatch(r"/V2/MediaAgents/\d+", path):
        return {"mediaAgentList": [{"mediaAgentProps": {"indexLogsCacheInfo": {"logsCachePath": {"path": "D:\\cache"}}},
                                    "powerManagementInfo": {"isPowerManagementEnabled": False}}]}
    extra = {
        "/v4/VirtualMachines": {"virtualMachines": [
            {"name": "web01", "hypervisor": {"name": "vcenter01"}, "vendor": "VMware", "displayName": "web01"},
            {"name": "sql01", "hypervisor": {"name": "vcenter01"}, "vendor": "VMware", "displayName": "sql01"}]},
        "/v4/user": {"users": [{"id": 1, "name": "admin"}, {"id": 2, "name": "operator"}]},
        "/V4/UserGroup": {"userGroups": [{"id": 1, "name": "master"}]},
        "/V4/Role": {"roles": [{"id": 3, "name": "Backup operator"}]},
        "/Organization": {"providers": [{"connectName": "Example company", "shortName": {"id": 4},
                                         "commcell": {"commCellName": "commserve"}}]},
        "/Workflow": {"container": [{"entity": {"workflowId": 11, "workflowName": "Nightly report"},
                                     "description": "Sample workflow"}]},
        "/CommCell/KeyManagementServers": {"keyProviders": [
            {"keyProviderType": 1, "provider": {"keyProviderId": 2, "keyProviderName": "Built-in"}}]},
        "/CommcellRegistrationInformation": {"commcellId": 2, "licenseMode": "Evaluation", "expiryDate": "2027-01-31",
                                             "serialNo": "not-kept"},
        "/ReplicationGroups": {"replicationGroups": [{"replicationGroup": {"replicationGroupId": 6,
                                                                           "replicationGroupName": "DR VMs"}}]},
        "/FailoverGroups": {"vApp": [{"vAppEntity": {"vAppId": 7, "vAppName": "ERP stack"}}]},
        "/RecoveryGroups": {"recoveryGroups": [{"id": 9, "name": "Tier 1"}]},
        "/V4/RecoveryTargets": {"recoveryTargets": [{"id": 5, "name": "DR cluster", "applicationType": "REPLICATION"}]},
        "/V4/DRBackup/BackupDestinations": {"backupdestinations": [
            {"planBackupDestination": {"id": 14, "name": "DR primary"}}]}}
    if path in extra:
        return extra[path]
    if path == "/OperationWindow/OpWindowList":
        return {"error": {"errorCode": 0}, "operationWindow": [
            {"ruleId": 1, "name": "No business hours", "ruleEnabled": True}] if query.get("clientId") == "12" else []}
    if path == "/Library/4":
        return {"libraryInfo": {"libraryType": 3}}
    if path == "/Library/7":
        return {"libraryInfo": {"libraryType": 1, "DriveList": [{"driveId": 1, "driveName": "Drive 1"},
                                                               {"driveId": 2, "driveName": "Drive 2"}]}}
    client = int(query.get("clientId") or 0)
    name, app = CV_CLIENTS.get(client, ("", ""))
    mine = [(sub, v) for sub, v in CV_SUBCLIENTS.items() if v[0] == client]
    parts = path.strip("/").split("/")
    task = {"task": {"taskId": 21, "taskName": "Nightly"}, "taskFlags": {"disabled": False}}
    detail = {"taskInfo": {"subTasks": [{"subTask": {"subTaskName": "Incremental"}, "pattern": {
        "description": "Every day at 9:00 PM", "timeZone": {"TimeZoneID": 1}}}]}}
    fixed = {
        "/CommServ": {"csVersionInfo": "11 SP40 (simulator)", "hostName": "cs01.sim.local", "currentSPVersion": 40,
                      "releaseName": "2024E", "commcell": {"commCellName": "SimCell", "commCellId": 2},
                      "csTimeZone": {"TimeZoneName": "UTC"}},
        "/JobStreamInfo": {"jobStreamInfo": {"highWatermark": 12, "activeStreams": 3}},
        "/Client": {"clientProperties": [{"client": {"clientEntity": {
            "clientId": key, "clientName": n, "hostName": f"{n}.sim.local", "displayName": n}}}
            for key, (n, _) in sorted(CV_CLIENTS.items())]},
        "/ClientGroup": {"groups": [{"Id": 1, "name": "File servers"}, {"Id": 2, "name": "Databases"}]},
        "/Client/VMPseudoClient": {"VSPseudoClientsList": [
            {"VSInstanceType": 101, "client": {"clientId": 40, "clientName": "vcenter01", "hostName": "vc.sim.local"}}]},
        "/VSAclientlist": {"clients": [{"clientId": 12, "clientName": "fs01", "hostName": "fs01.sim.local"}]},
        "/IndexServers": {"indexServers": [{"cloudId": 1, "clients": [{"clientId": 13, "clientName": "exch01"}]}]},
        "/V2/MediaAgents": {"mediaAgentList": [{"mediaAgent": {"mediaAgentId": 1, "mediaAgentName": "ma01"}, "status": 1,
                                                "osInfo": {"OsDisplayInfo": {"OSName": "Windows Server 2022"}}}]},
        "/Library": {"response": [{"entityInfo": {"id": 4, "name": "Disk library 1"}},
                                 {"entityInfo": {"id": 7, "name": "Tape library 1"}}]},
        "/StoragePool": {"storagePoolList": [{"storagePoolEntity": {"storagePoolId": 5, "storagePoolName": "Pool 1"}}]},
        "/StoragePolicy": {"policies": [{"storagePolicyId": 9, "storagePolicyName": "Gold"}]},
        "/SubclientPolicies": {"subClientPolicies": [{"idaType": "File System", "subclientPolicyEntity": {
            "subclientPolicyId": 6, "subclientPolicyName": "Default file policy"}}]},
        "/V2/Plan": {"plans": [{"plan": {"planId": 3, "planName": "Server plan"}}]},
        "/SchedulePolicy": {"taskDetail": [task]},
        "/AlertRule": {"alertList": [{"alert": {"id": 8, "name": "Job failures"}, "alertType": {"name": "Job"}}]},
        "/Alert": {"feedsList": [{"liveFeedId": 91, "alertName": "Job failures", "severity": 6,
                                  "client": {"clientId": 11}, "detectedTime": {"timeValue": "today"}}]},
        "/Events": {"commservEvents": [{"id": 501, "severity": 3, "eventCode": "19:857", "subsystem": "Sample",
                                        "description": "Sample event", "clientEntity": {"clientId": 11}}]},
    }
    if path in fixed:
        return fixed[path]
    if path == "/Agent":
        return {"agentProperties": [{"idaEntity": {"applicationId": 33, "appName": app}}]} if name else {}
    if path == "/instance":
        return {"instanceProperties": [{"instance": {"instanceId": client * 10, "instanceName": "default",
                                                     "appName": app}}]} if name else {}
    if path == "/Backupset":
        rows = [{"backupSetEntity": {"backupsetId": client * 100, "appName": app, "backupsetName": "defaultBackupSet"}}]
        rows += [{"backupSetEntity": b} for b in CV_MADE["backupsets"] if b["client"] == client]
        return {"backupsetProperties": rows} if name else {}
    if path == "/Subclient":
        rows = [{"subClientEntity": {"subclientId": sub, "subclientName": v[1], "appName": v[2], "applicationId": 33,
                                     "clientName": name, "instanceName": "default", "instanceId": client * 10,
                                     "backupsetName": "defaultBackupSet", "backupsetId": client * 100}}
                for sub, v in mine]
        rows += [{"subClientEntity": s["entity"]} for s in CV_MADE["subclients"] if s["client"] == client]
        return {"subClientProperties": rows} if rows else {}
    if path == "/Schedules":
        return {"taskDetail": [task]} if name else {}
    if len(parts) == 2 and parts[0] in ("SchedulePolicy", "Schedules"):
        return detail
    made = next((s for s in CV_MADE["subclients"] if parts == ["Subclient", str(s["entity"]["subclientId"])]), None)
    if made:
        return {"subClientProperties": [{"commonProperties": {"enableBackup": True}, "content": made["content"]}]}
    if len(parts) == 2 and parts[0] == "Subclient":
        plan = CV_MADE["plans"].get(parts[1])
        return {"subClientProperties": [{**({"planEntity": {"planName": plan}} if plan else {}),
            "commonProperties": {"enableBackup": True, "numberOfBackupStreams": 2,
                                 "storageDevice": {"dataBackupStoragePolicy": {"storagePolicyId": 9}}},
            "content": [{"path": "/data"}, {"excludePath": "/data/tmp"}]}]}
    if len(parts) == 2 and parts[0] == "AlertRule":
        return {"alertDetail": {"alertSeverity": 3, "alert": {"description": "Sample alert definition"}}}
    if len(parts) == 2 and parts[0] == "Client":
        return {"clientProperties": [{"client": {
            "osInfo": {"OsDisplayInfo": {"OSName": "Windows Server 2022"}},
            "versionInfo": {"version": "11.40", "GalaxyRelease": {"ReleaseString": "11.40"}}},
            "clientProps": {"networkReadiness": {"status": "Ready"}}}]}
    if len(parts) == 2 and parts[0] == "ClientGroup":
        names = ["fs01"] if parts[1] == "1" else ["ora-db01", "exch01"]
        return {"clientGroupDetail": {"associatedClients": [{"clientName": n} for n in names]}}
    if len(parts) == 2 and parts[0] == "StoragePool":
        return {"storagePoolDetails": {"libraryList": [{"library": {"libraryId": 4}}],
                                       "mediaAgents": [{"mediaAgent": {"mediaAgentId": 1}}],
                                       "dedupDBDetailsList": [{"storeId": 77}]}}
    if len(parts) == 2 and parts[0] == "DDBInformation":
        return {"dedupDBInfo": {
            "dedupDBDetails": {"storeName": "DDB 77", "status": 0, "noOfPartitions": 1, "deDupSavingPercent": 81},
            "subStoreList": [{"subStoreId": 1, "Path": "E:\\DDB", "status": 0, "totalCapacityMB": 512000,
                              "freeDiskSpaceMB": 300000, "MediaAgent": {"id": 1, "name": "ma01"}}]}}
    if parts[:2] == ["V2", "StoragePolicy"] and len(parts) == 3:
        return {"policies": [{"copies": [{
            "isDefault": 1, "copyPrecedence": 1, "StoragePolicyCopy": {"copyId": 14, "copyName": "Primary"},
            "library": {"libraryId": 4}, "mediaAgent": {"mediaAgentId": 1}, "storagePool": {"storagePoolId": 5},
            "retentionRules": {"retainBackupDataForDays": 30, "retainBackupDataForCycles": 2}}]}]}
    if parts[:2] == ["V2", "StoragePolicy"] and len(parts) == 5:
        return {"copy": {"active": 1, "retentionRules": {"retainArchiverDataForDays": 365}}}
    if parts[:2] == ["V2", "StoragePolicy"] and len(parts) == 6:
        return {"copyInfo": {"dataSizeInGB": 820, "dataWrittenInGB": 140}}
    if parts[:2] == ["v2", "Plan"]:
        return {"entities": [{"subclientId": 102}]}
    return None


class Handler(BaseHTTPRequestHandler):
    def reply(self, status, body=None):
        data = b"" if status == 204 else json.dumps(body or {}).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("X-BackupWrap-Simulator", "1")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def body(self):
        return self.rfile.read(min(int(self.headers.get("Content-Length") or 0), 65536)).decode()

    def new_token(self):
        token = secrets.token_urlsafe(24)
        tokens[token] = time.time() + TOKEN_SECONDS
        return token

    def do_GET(self):
        self.handle_request("GET")

    def do_POST(self):
        self.handle_request("POST")

    def do_PUT(self):
        self.handle_request("PUT")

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
            if form.get("grant_type") == "client_credentials":
                expected = "Basic " + base64.b64encode(f"{USERNAME}:{PASSWORD}".encode()).decode()
                if self.headers.get("Authorization") != expected:
                    return self.reply(401)
            elif form.get("grant_type") == "refresh_token":
                if tokens.get("refresh:" + form.get("refresh_token", ""), 0) < time.time():
                    return self.reply(401)
            elif (form.get("username"), form.get("password")) != (USERNAME, PASSWORD):
                return self.reply(401)
            reply = {"access_token": self.new_token(), "token_type": "bearer", "expires_in": TOKEN_SECONDS}
            if form.get("grant_type") != "client_credentials":
                reply["refresh_token"] = secrets.token_urlsafe(24)
                tokens["refresh:" + reply["refresh_token"]] = time.time() + 86400
            return self.reply(200, reply)
        if tokens.get(self.headers.get("Authorization", "").removeprefix("Bearer "), 0) < time.time():
            return self.reply(401)
        if (method, url.path) == ("GET", "/api/v1/serverInfo"):
            return self.reply(200, {"name": "simulator", "buildVersion": "13.0.0 (simulator)"})
        if (method, url.path) == ("GET", "/api/v1/license"):
            return self.reply(200, {"status": "Valid", "edition": "EnterprisePlus", "type": "Subscription",
                                    "instanceLicenseSummary": {"licensedInstancesNumber": 100, "usedInstancesNumber": 37,
                                                               "expirationDate": "2027-06-30T00:00:00Z"}})
        if (method, url.path) == ("GET", "/api/v1/jobs/states"):
            query = dict(urllib.parse.parse_qsl(url.query))
            skip, limit = int(query.get("skip", 0)), int(query.get("limit", 200))
            return self.reply(200, {"data": veeam_states()[skip:skip + limit]})
        query = dict(urllib.parse.parse_qsl(url.query))
        skip, limit = int(query.get("skip", 0)), int(query.get("limit", 200))
        items = veeam_infrastructure(url.path, query) if method == "GET" else None
        parts = url.path.strip("/").split("/")  # api v1 jobs <id> <action>
        found = veeam_recovery(method, url.path, raw) or veeam_files(method, url.path, raw)
        if found:
            return self.reply(*found)
        if method == "POST" and parts[:3] == ["api", "v1", "backupInfrastructure"]:
            return self.reply(*veeam_operation(parts))
        if method == "GET" and len(parts) == 4 and parts[2] == "sessions" and parts[3] in OPERATION_SESSIONS:
            return self.reply(200, OPERATION_SESSIONS[parts[3]])
        if method == "GET" and url.path == "/api/v1/inventory/vmware/hosts":
            items = [{"platform": "VSphere", "hostName": VM_ROOT, "name": VM_ROOT, "type": "vCenterServer"}]
        if method == "GET" and url.path == f"/api/v1/inventory/vmware/hosts/{VM_ROOT}":
            items = veeam_inventory()
        if method == "GET" and len(parts) == 4 and parts[:3] == ["api", "v1", "jobs"] and parts[3] in VEEAM:
            return self.reply(200, job_model(VEEAM[parts[3]]))
        if method == "PUT" and len(parts) == 4 and parts[:3] == ["api", "v1", "jobs"] and parts[3] in VEEAM:
            VEEAM[parts[3]]["spec"] = json.loads(raw)
            return self.reply(200, job_model(VEEAM[parts[3]]))
        if method == "GET" and url.path == "/api/v1/jobs":
            items = [job_model(j) for j in VEEAM.values()]
        if method == "POST" and url.path == "/api/v1/jobs":
            return self.reply(201, veeam_create(json.loads(raw)))
        if method == "GET" and url.path == "/api/v1/backups":
            items = veeam_backups()
        if method == "GET" and url.path == "/api/v1/backupObjects":
            items = veeam_objects()
        if method == "GET" and url.path == "/api/v1/restorePoints":
            items = veeam_points(query.get("backupObjectIdFilter"))
        if method == "GET" and url.path == "/api/v1/sessions":
            veeam_states()
            every = sorted((s for found in SESSIONS_BY_JOB.values() for s in found),
                           key=lambda s: s["started"], reverse=True)
            items = [session_body(s) for s in every]
        if method == "GET" and len(parts) == 5 and parts[:3] == ["api", "v1", "sessions"]:
            key = urllib.parse.unquote(parts[3])
            session = next((s for found in SESSIONS_BY_JOB.values() for s in found if s["id"] == key), None)
            if session and parts[4] == "logs":
                return self.reply(200, session_logs(session))
            if session and parts[4] == "taskSessions":
                items = task_sessions(session)
        if items is not None:
            page = items[skip:skip + limit]
            return self.reply(200, {"data": page, "pagination": {"total": len(items), "count": len(page),
                                                                "skip": skip, "limit": limit}})
        if method == "POST" and len(parts) == 5 and parts[:3] == ["api", "v1", "jobs"] and parts[4] in (
                "start", "stop", "retry", "enable", "disable", "clone"):
            job = VEEAM.get(urllib.parse.unquote(parts[3]))
            if job and parts[4] == "clone":
                return self.reply(201, veeam_clone(job))
            if job:
                return self.reply(*veeam_action(job, parts[4]))
        return self.reply(404)

    def commvault(self, method, url, raw):
        path = url.path.removeprefix("/webconsole/api").removeprefix("/commandcenter/api")
        if (method, path) == ("POST", "/Login"):
            body = json.loads(raw or "{}")
            expected = base64.b64encode(PASSWORD.encode()).decode()
            if (body.get("username"), body.get("password")) != (USERNAME, expected):
                return self.reply(401)
            return self.reply(200, {"token": "QSDK " + self.new_token()})
        if (method, path) == ("POST", "/V4/AccessToken/Renew"):
            body = json.loads(raw or "{}")
            if (body.get("accessToken"), body.get("refreshToken")) != tuple(access_pair):
                return self.reply(401)
            access_pair[:] = [secrets.token_urlsafe(24), secrets.token_urlsafe(24)]
            tokens[access_pair[0]] = time.time() + TOKEN_SECONDS
            return self.reply(200, {"accessToken": access_pair[0], "refreshToken": access_pair[1]})
        # A fixed starting pair stands in for one an administrator would create in Command Center.
        bearer = self.headers.get("Authorization", "").removeprefix("Bearer ")
        if (tokens.get(self.headers.get("Authtoken", "").removeprefix("QSDK "), 0) < time.time()
                and not (bearer and bearer == access_pair[0])):
            return self.reply(401)
        found = commvault_read(method, path, dict(urllib.parse.parse_qsl(url.query)))
        if found is not None:
            return self.reply(200, found)
        if (method, path) == ("GET", "/Job"):
            rows = commvault_jobs()
            offset, limit = int(self.headers.get("offset", 0)), int(self.headers.get("limit", 100))
            return self.reply(200, {"totalRecordsWithoutPaging": len(rows), "jobs": rows[offset:offset + limit]})
        parts = path.strip("/").split("/")
        if method == "POST" and path in ("/Backupset", "/Subclient"):
            body = json.loads(raw)
            entity = (body["association"]["entity"][0] if path == "/Backupset"
                      else body["subClientProperties"]["subClientEntity"])
            client = next((k for k, v in CV_CLIENTS.items() if v[0] == entity["clientName"]), None)
            if not client:
                return self.reply(200, {"errorCode": 2, "errorMessage": "No such client"})
            number = 500 + len(CV_MADE["backupsets"]) + len(CV_MADE["subclients"])
            if path == "/Backupset":
                CV_MADE["backupsets"].append({"client": client, "backupsetId": number, "appName": entity["appName"],
                                              "backupsetName": entity["backupsetName"]})
                return self.reply(200, {"response": [{"errorCode": 0}]})
            sets = [{"backupsetId": client * 100, "backupsetName": "defaultBackupSet"}, *CV_MADE["backupsets"]]
            into = next(b for b in sets if b["backupsetName"] == entity["backupsetName"])
            CV_MADE["subclients"].append({"client": client, "content": body["subClientProperties"]["content"],
                                          "entity": {"subclientId": number, "subclientName": entity["subclientName"],
                                                     "appName": entity["appName"], "backupsetId": into["backupsetId"]}})
            return self.reply(200, {"response": {"errorCode": 0}})
        if method == "POST" and path == "/DoBrowse":
            at = json.loads(raw)["paths"][0]["path"]
            rows = ([{"displayName": "data", "path": "/data", "flags": {"file": False}}] if at == "\\" else
                    [{"displayName": "report.txt", "path": f"{at}/report.txt", "size": 2048, "flags": {"file": True}}])
            return self.reply(200, {"browseResponses": [{"browseResult": {"dataResultSet": rows}}]})
        if method == "POST" and path == "/CreateTask":
            return self.reply(200, {"taskId": 900, "jobIds": ["9001"]})
        if method == "POST" and len(parts) == 2 and parts[0] == "Subclient":
            change = json.loads(raw)["subClientProperties"]
            CV_MADE["plans"][parts[1]] = (change.get("planEntity") or {}).get("planName")
            return self.reply(200, {"response": [{"errorCode": 0}]})
        if method == "POST" and len(parts) == 4 and parts[2] == "action":
            commvault_jobs()
            kind, key, action = parts[0], parts[1], parts[3]
            if kind == "Subclient" and action == "backup" and key in SUBCLIENTS:
                return self.reply(200, {"jobIds": [str(start_run(key))]})
            if kind == "Backupset" and action == "backup":
                ids = [str(start_run(str(s))) for s, v in CV_SUBCLIENTS.items() if str(v[0] * 100) == key]
                return self.reply(200, {"jobIds": ids})
            run = next((r for r in RUNS if str(r["id"]) == key), None)
            if kind == "Job" and run and action == "pause" and run["until"] and run["status"] != "Suspended":
                run.update(status="Suspended", until=time.time() + 86400)
                return self.reply(200, {"errorCode": 0})
            if kind == "Job" and run and action == "resume" and run["status"] == "Suspended":
                run.update(status="Running", until=time.time() + RUN_SECONDS)
                return self.reply(200, {"errorCode": 0})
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
