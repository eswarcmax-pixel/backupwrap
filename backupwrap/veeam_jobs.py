"""Creating a VMware backup job through Veeam's REST API (1.3-rev3: POST /api/v1/jobs, JobSpec), and reading the
virtual infrastructure to choose from (GET /api/v1/inventory/vmware/hosts). Written from the specification and
tried only against our simulator: the connector refuses to create anything on another server.

Deliberately not sent: application-aware processing (it needs guest credentials, which BackupWrap does not
handle), encryption, secondary destinations and GFS. The backup server applies its own defaults to them.
"""

import json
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


# --- reading and changing existing jobs: GET /api/v1/jobs, GET and PUT /api/v1/jobs/{id} -------------------------

EDITED = "Veeam saved the change, and it matches what was approved"
EDITABLE = ("description", "retention_type", "retention", "scheduled", "time", "days", "retries", "objects")


def settings_of(model):
    """The parts of a job that are shown, compared and, for some, changed."""
    storage, schedule = model.get("storage") or {}, model.get("schedule") or {}
    daily, retry = schedule.get("daily") or {}, schedule.get("retry") or {}
    retention = storage.get("retentionPolicy") or {}
    kind = next((name for name in ("daily", "monthly", "periodically", "continuously", "afterThisJob")
                 if (schedule.get(name) or {}).get("isEnabled")), None)
    return {
        "description": model.get("description") or "", "repository_id": storage.get("backupRepositoryId"),
        "retention_type": retention.get("type"), "retention": retention.get("quantity"),
        "gfs": bool((storage.get("gfsPolicy") or {}).get("isEnabled")),
        "scheduled": bool(schedule.get("runAutomatically")), "schedule_kind": kind,
        "time": daily.get("localTime") if kind == "daily" else None,
        "days": daily.get("dailyKind") if kind == "daily" else None,
        "retries": retry.get("retryCount", 0) if retry.get("isEnabled") else 0,
        "objects": sorted(({"host": o.get("hostName") or "", "name": o.get("name") or "", "type": o.get("type") or "",
                            "object_id": o.get("objectId") or ""}
                           for o in (model.get("virtualMachines") or {}).get("includes") or []),
                          key=lambda o: (o["host"], o["name"], o["type"])),
    }


def configurations(source):
    found, skip = [], 0
    while len(found) < MAX_OBJECTS:
        data = source._call("GET", "/api/v1/jobs", query={"skip": skip, "limit": 200}).get("data")
        if not isinstance(data, list):
            raise SourceError("unexpected response from /api/v1/jobs")
        found += [{"job_id": j["id"], "name": j.get("name") or j["id"], "type": j.get("type") or "",
                   "config": settings_of(j)} for j in data if j.get("id")]
        if len(data) < 200:
            break
        skip += 200
    return found


def check_changes(current, changes):
    """The settings the job would have. Raises ValueError for a change that cannot be made."""
    if not changes or set(changes) - set(EDITABLE):
        raise ValueError("Nothing that can be changed was changed.")
    wanted = {**current, **changes}
    if wanted["retention_type"] not in ("RestorePoints", "Days") or not isinstance(wanted["retention"], int) \
            or not 1 <= wanted["retention"] <= 999:
        raise ValueError("Retention is between 1 and 999 restore points or days.")
    if {"time", "days"} & set(changes):
        if current["schedule_kind"] != "daily":
            raise ValueError("Only a daily schedule can be changed here. Use the Veeam console.")
        if not re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", str(wanted["time"])[:5]) \
                or wanted["days"] not in ("Everyday", "WeekDays", "SelectedDays"):
            raise ValueError("Give a start time as HH:MM and choose the days.")
    if "scheduled" in changes and wanted["scheduled"] and not current["schedule_kind"]:
        raise ValueError("This job has no schedule to turn on. Set one in the Veeam console.")
    if not isinstance(wanted["retries"], int) or not 0 <= wanted["retries"] <= 10:
        raise ValueError("Retries are between 0 and 10.")
    if "objects" in changes and (not 0 < len(wanted["objects"]) <= 200 or any(
            not o.get("name") or not o.get("host") or o.get("type") not in KINDS for o in wanted["objects"])):
        raise ValueError("A job keeps between 1 and 200 virtual machines or containers.")
    return wanted


def risks(current, wanted):
    """What a change takes away. Any of these needs a second person."""
    found = []
    if wanted["retention_type"] != current["retention_type"]:
        found.append("Retention is counted differently, so existing restore points may be removed sooner.")
    elif (wanted["retention"] or 0) < (current["retention"] or 0):
        found.append("Shorter retention: older restore points will be removed.")
    if current["scheduled"] and not wanted["scheduled"]:
        found.append("The job will no longer run by itself.")
    gone = {o["name"] for o in current["objects"]} - {o["name"] for o in wanted["objects"]}
    if gone:
        found.append(f"No longer protected by this job: {', '.join(sorted(gone))}.")
    return found


def apply(model, changes, wanted):
    """The job's full model with only the changed parts replaced."""
    new = json.loads(json.dumps(model))
    if "description" in changes:
        new["description"] = str(wanted["description"])[:250]
    if {"retention", "retention_type"} & set(changes):
        new["storage"]["retentionPolicy"] = {"type": wanted["retention_type"], "quantity": wanted["retention"]}
    if "objects" in changes:
        kept = {(o.get("hostName"), o.get("name"), o.get("type")): o for o in new["virtualMachines"].get("includes") or []}
        new["virtualMachines"]["includes"] = [
            kept.get((o["host"], o["name"], o["type"])) or
            {"platform": "VSphere", "hostName": o["host"], "name": o["name"], "type": o["type"],
             **({"objectId": o["object_id"]} if o.get("object_id") else {})} for o in wanted["objects"]]
    schedule = new.setdefault("schedule", {})
    if "scheduled" in changes:
        schedule["runAutomatically"] = bool(wanted["scheduled"])
    if {"time", "days"} & set(changes):
        schedule["daily"].update(localTime=wanted["time"], dailyKind=wanted["days"])
    if "retries" in changes:
        schedule["retry"] = {**(schedule.get("retry") or {"awaitMinutes": 10}), "isEnabled": wanted["retries"] > 0,
                             "retryCount": wanted["retries"] or 1}
    return new


def edit(source, job_id, request):
    """Change a job, but only if it is still as it was when the change was approved."""
    path = f"/api/v1/jobs/{urllib.parse.quote(job_id, safe='')}"
    model = source._call("GET", path)
    current = settings_of(model)
    if current != request.get("expected"):
        raise SourceError("the job changed on the backup server after this was requested; review it and ask again")
    changes = request.get("changes") or {}
    try:
        wanted = check_changes(current, changes)
    except ValueError as err:
        raise SourceError(str(err)) from None
    source._call("PUT", path, json_body=apply(model, changes, wanted))
    made = settings_of(source._call("GET", path))
    wrong = [key for key in changes if made[key] != (sorted(wanted[key], key=lambda o: (o["host"], o["name"], o["type"]))
                                                      if key == "objects" else wanted[key])]
    if wrong:
        return f"Veeam accepted the change, but its {', '.join(wrong)} differ from what was approved"
    return EDITED
