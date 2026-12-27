"""Creating a VMware backup job through Veeam's REST API (1.3-rev3: POST /api/v1/jobs, JobSpec), and reading the
virtual infrastructure to choose from (GET /api/v1/inventory/vmware/hosts). Written from the specification and
tried only against our simulator: the connector refuses to create anything on another server.

Deliberately not sent: application-aware processing (it needs guest credentials, which BackupWrap does not
handle), encryption, secondary destinations and GFS. The backup server applies its own defaults to them.
"""

import re
import urllib.parse

from .common import SourceError

MAX_OBJECTS = 5000
MATCHES = "Veeam created the job, and it matches what was approved"
KINDS = ("VirtualMachine", "Folder", "Cluster", "Host", "Datastore", "ResourcePool", "VirtualApp", "Datacenter")


def objects(source):
    """Virtual machines and containers of each vCenter or host the backup server knows."""
    found = []
    roots = source._call("GET", "/api/v1/inventory/vmware/hosts", query={"limit": 200}).get("data")
    if not isinstance(roots, list):
        raise SourceError("unexpected response from /api/v1/inventory/vmware/hosts")
    for root in roots:
        name = root.get("name")
        if not name:
            continue
        path = f"/api/v1/inventory/vmware/hosts/{urllib.parse.quote(name, safe='')}"
        skip = 0
        while len(found) < MAX_OBJECTS:
            data = source._call("GET", path, query={"skip": skip, "limit": 200}).get("data")
            if not isinstance(data, list):
                raise SourceError(f"unexpected response from {path}")
            found += [{"host": item.get("hostName") or name, "name": item["name"], "type": item["type"],
                       "object_id": item.get("objectId") or ""}
                      for item in data if item.get("name") and item.get("type") in KINDS]
            if len(data) < 200:
                break
            skip += 200
    return found[:MAX_OBJECTS]


def spec(request):
    """The JobSpec for a request. Raises ValueError for anything missing or out of range."""
    name = str(request.get("name") or "").strip()
    if not name or len(name) > 60 or re.search(r'[\\/:*?"<>|]', name):
        raise ValueError("Give the job a name of up to 60 characters, without \\ / : * ? \" < > |.")
    chosen = request.get("objects") or []
    if not 0 < len(chosen) <= 200 or any(not o.get("name") or not o.get("host") or o.get("type") not in KINDS
                                         for o in chosen):
        raise ValueError("Choose between 1 and 200 virtual machines or containers.")
    if not request.get("repository_id"):
        raise ValueError("Choose a backup repository.")
    kind, quantity = request.get("retention_type"), request.get("retention")
    if kind not in ("RestorePoints", "Days") or not isinstance(quantity, int) or not 1 <= quantity <= 999:
        raise ValueError("Retention is between 1 and 999 restore points or days.")
    time = str(request.get("time") or "")
    scheduled = request.get("scheduled") is True
    if scheduled and not re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", time):
        raise ValueError("Give the start time as HH:MM.")
    if request.get("days") not in ("Everyday", "WeekDays"):
        raise ValueError("Run every day or on weekdays.")
    retries = request.get("retries")
    if not isinstance(retries, int) or not 0 <= retries <= 10:
        raise ValueError("Retries are between 0 and 10.")
    return {
        "name": name, "type": "VSphereBackup", "isHighPriority": False,
        "description": str(request.get("description") or "Created by BackupWrap")[:250],
        "virtualMachines": {"includes": [{"platform": "VSphere", "hostName": o["host"], "name": o["name"],
                                          "type": o["type"], **({"objectId": o["object_id"]} if o.get("object_id") else {})}
                                         for o in chosen]},
        "storage": {"backupRepositoryId": request["repository_id"], "backupProxies": {"autoSelectEnabled": True},
                    "retentionPolicy": {"type": kind, "quantity": quantity}},
        "guestProcessing": {"appAwareProcessing": {"isEnabled": False},
                            "guestFSIndexing": {"isEnabled": request.get("indexing") is True}},
        "schedule": {"runAutomatically": scheduled,
                     **({"daily": {"isEnabled": True, "localTime": time, "dailyKind": request["days"]},
                         "retry": {"isEnabled": retries > 0, "retryCount": retries or 1, "awaitMinutes": 10}}
                        if scheduled else {})},
    }


def differences(sent, made):
    """What the backup server holds that is not what was approved."""
    def pick(job):
        storage, schedule = job.get("storage") or {}, job.get("schedule") or {}
        return {
            "name": job.get("name"),
            "workloads": sorted(str(o.get("name")) for o in (job.get("virtualMachines") or {}).get("includes") or []),
            "repository": storage.get("backupRepositoryId"),
            "retention": storage.get("retentionPolicy"),
            "schedule": bool(schedule.get("runAutomatically")),
            "start time": (schedule.get("daily") or {}).get("localTime"),
        }
    wanted, got = pick(sent), pick(made)
    return [key for key in wanted if wanted[key] != got[key]]


def create(source, request):
    """Returns (what happened, the new job's id). The job is read back and compared with what was sent."""
    try:
        body = spec(request)
    except ValueError as err:
        raise SourceError(str(err)) from None
    made = source._call("POST", "/api/v1/jobs", json_body=body)
    job_id = made.get("id")
    if not job_id:
        raise SourceError("the backup server did not return the new job; check it before trying again")
    try:
        read = source._call("GET", f"/api/v1/jobs/{urllib.parse.quote(job_id, safe='')}")
    except SourceError as err:
        return f"Veeam created the job, but it could not be read back to compare: {err}", job_id
    wrong = differences(body, read)
    if wrong:
        return f"Veeam created the job, but its {', '.join(wrong)} differ from what was approved", job_id
    return MATCHES, job_id
