"""Backup set and subclient operations, built from Commvault's API pages and its Python SDK (cvpysdk).

Tried only against our simulator. A backup is reported as started, never as done: the job says how it ended.
Nothing here edits or deletes what already exists.
"""

import urllib.parse

from .common import SourceError
from .veeam_admin import CONFIRMED, NOT_CONFIRMED

# operation -> the component type it applies to
LEVELS = {"cv_backup_incremental": "Incremental", "cv_backup_full": "Full", "cv_backup_differential": "Differential",
          "cv_backup_synthetic_full": "Synthetic_Full", "cv_backup_log": "Transaction_Log"}
OPERATIONS = {**{name: "subclient" for name in LEVELS}, "cv_backupset_backup": "backupset",
              "cv_create_subclient": "backupset", "cv_create_backupset": "instance",
              "cv_assign_plan": "subclient", "cv_remove_plan": "subclient", "cv_aux_copy": "storagepolicy"}
CREATES = ("cv_create_subclient", "cv_create_backupset")
CONFIGURES = (*CREATES, "cv_assign_plan", "cv_remove_plan")
DISRUPTIVE = CONFIGURES  # a second person: they change what is configured
PERMISSION = {name: "infrastructure.operate" if name == "cv_aux_copy" else "jobs.create" if name in CREATES else "jobs.edit" if name in CONFIGURES else
              "jobs.full" if name in ("cv_backup_full", "cv_backup_synthetic_full") else "jobs.start"
              for name in OPERATIONS}
MODE = {name: "allow_configuration" if name in CONFIGURES else "allow_infrastructure" if name == "cv_aux_copy" else None for name in OPERATIONS}  # None: operations access
DATABASES = ("sql", "oracle", "sap", "postgres", "mysql", "db2", "informix", "sybase")


def offered(kind, meta):
    """What a component offers. A transaction log backup exists only for databases."""
    log = any(word in str(meta.get("agentType", "")).lower() for word in DATABASES)
    return [name for name, applies in OPERATIONS.items() if applies == kind and (name != "cv_backup_log" or log)]


def _accepted(body):
    """Commvault can report a failure inside a successful reply."""
    stack, codes = [body], []
    while stack:
        item = stack.pop()
        if isinstance(item, dict):
            codes += [item["errorCode"]] if "errorCode" in item else []
            stack += item.values()
        elif isinstance(item, list):
            stack += item
    refused = [c for c in codes if str(c) not in ("0", "")]
    if refused:
        raise SourceError(f"Commvault refused the request (error {refused[0]})")
    return codes


def _backup(source, path, query=None):
    body = source._call("POST", path, query=query)
    _accepted(body)
    ids = [str(i) for i in body.get("jobIds") or []]
    if not ids:
        raise SourceError("Commvault's reply did not name a job, so it is not known whether one started")
    return f"{CONFIRMED}: Commvault started job {', '.join(ids)}. Its outcome is shown with the jobs, not here"


def _list(source, path, key, client_id):
    return source._call("GET", path, query={"clientId": client_id}).get(key) or []


def _names(target, *keys):
    if not all(target.get(k) for k in keys):
        raise SourceError("BackupWrap has not read enough about this component to configure it. Wait for the next read.")
    return {k: target[k] for k in keys}


def _create_backupset(source, target, name):
    at = _names(target, "client", "clientId", "agentType", "instance")
    mine = lambda: [e.get("backupSetEntity") or {} for e in _list(source, "/Backupset", "backupsetProperties", at["clientId"])]
    same = lambda e: e.get("backupsetName", "").lower() == name.lower() and e.get("appName") == at["agentType"]
    if any(map(same, mine())):
        raise SourceError("a backup set with that name already exists")
    _accepted(source._call("POST", "/Backupset", json_body={
        "association": {"entity": [{"clientName": at["client"], "appName": at["agentType"],
                                    "instanceName": at["instance"], "backupsetName": name}]},
        "backupSetInfo": {"commonBackupSet": {"onDemandBackupset": False}}}))
    if any(map(same, mine())):
        return f"{CONFIRMED}: the backup set {name} is listed for {at['client']}"
    return f"{NOT_CONFIRMED}: Commvault accepted the request, but the backup set is not listed. Check before retrying"


def _create_subclient(source, target, name, paths, policy):
    at = _names(target, "client", "clientId", "agentType", "backupset", "backupsetId")
    if not paths or not policy:
        raise SourceError("a subclient needs content and a storage policy")

    def find():
        for row in _list(source, "/Subclient", "subClientProperties", at["clientId"]):
            entity = row.get("subClientEntity") or {}
            if entity.get("subclientName", "").lower() == name.lower() and str(entity.get("backupsetId")) == at["backupsetId"]:
                return entity.get("subclientId")

    if find():
        raise SourceError("a subclient with that name already exists in this backup set")
    _accepted(source._call("POST", "/Subclient", json_body={"subClientProperties": {
        "contentOperationType": 2,  # add, as the SDK sends it
        "subClientEntity": {"clientName": at["client"], "appName": at["agentType"], "backupsetName": at["backupset"],
                            "subclientName": name},
        "content": [{"path": p} for p in paths],
        "commonProperties": {"enableBackup": True, "storageDevice": {
            "dataBackupStoragePolicy": {"storagePolicyName": policy}}}}}))
    made = find()
    if not made:
        return f"{NOT_CONFIRMED}: Commvault accepted the request, but the subclient is not listed. Check before retrying"
    read = source._call("GET", f"/Subclient/{urllib.parse.quote(str(made), safe='')}").get("subClientProperties") or [{}]
    content = sorted(c["path"] for c in read[0].get("content") or [] if c.get("path"))
    if content != sorted(paths):
        return f"{NOT_CONFIRMED}: the subclient exists, but its content is not what was approved. Check it in Commvault"
    return f"{CONFIRMED}: the subclient {name} is listed with the approved content"


def _plan(source, key, plan):
    """Assign a plan to a subclient, or with no plan remove it, as the SDK's plan setter does; then read it back."""
    path = f"/Subclient/{urllib.parse.quote(key, safe='')}"
    change = {"planEntity": {"planName": plan}, "useContentFromPlan": True} if plan else {"removePlanAssociation": True}
    _accepted(source._call("POST", path, json_body={"subClientProperties": change}))
    read = source._call("GET", path).get("subClientProperties")
    if not read:
        return f"{NOT_CONFIRMED}: Commvault accepted the request, but the subclient could not be read back"
    now = (read[0].get("planEntity") or {}).get("planName") or ""
    if now != plan:
        return f"{NOT_CONFIRMED}: the subclient shows {'plan ' + now if now else 'no plan'}. Check it in Commvault"
    return f"{CONFIRMED}: the subclient shows {'plan ' + plan if plan else 'no plan'}"


def _aux_copy(source, policy):
    """Copy what waits on every copy of a storage policy, as the SDK's run_aux_copy does. It deletes nothing."""
    if not policy:
        raise SourceError("the storage policy's name has not been read")
    body = source._call("POST", "/CreateTask", json_body={"taskInfo": {
        "associations": [{"copyName": "", "storagePolicyName": policy}],
        "task": {"initiatedFrom": 2, "taskType": 1, "policyType": 0, "taskFlags": {"disabled": False}},
        "subTasks": [{"subTaskOperation": 1, "subTask": {"subTaskType": 1, "operationType": 4003}, "options": {
            "backupOpts": {"mediaOpt": {"auxcopyJobOption": {
                "maxNumberOfStreams": 0, "useMaximumStreams": True, "useScallableResourceManagement": True,
                "totalJobsToProcess": 1000, "allCopies": True, "mediaAgent": {"mediaAgentName": ""}}}},
            "commonOpts": {"jobDescription": "Requested through BackupWrap"}}}]}})
    _accepted(body)
    if not body.get("jobIds"):
        raise SourceError("Commvault's reply did not name a job, so it is not known whether one started")
    return f"{CONFIRMED}: Commvault started auxiliary copy job {body['jobIds'][0]}. Its outcome is shown in Commvault"


def operate(source, component_id, operation, request=None):
    kind, _, key = component_id.partition(":")
    if OPERATIONS.get(operation) != kind or not key:
        raise SourceError("that operation does not apply to this component")
    quoted = urllib.parse.quote(key, safe="")
    if operation in LEVELS:
        return _backup(source, f"/Subclient/{quoted}/action/backup", {"backupLevel": LEVELS[operation]})
    if operation == "cv_backupset_backup":
        return _backup(source, f"/Backupset/{quoted}/action/backup")
    request = request or {}
    if operation == "cv_aux_copy":
        return _aux_copy(source, (request.get("target") or {}).get("name"))
    if operation in ("cv_assign_plan", "cv_remove_plan"):
        plan = "" if operation == "cv_remove_plan" else str(request.get("plan") or "").strip()
        if operation == "cv_assign_plan" and not plan:
            raise SourceError("choose a plan")
        return _plan(source, key, plan)
    target, name = request.get("target") or {}, str(request.get("name") or "").strip()
    if not name or len(name) > 80:
        raise SourceError("a name is needed")
    if operation == "cv_create_backupset":
        return _create_backupset(source, target, name)
    paths = [str(p).strip() for p in request.get("paths") or [] if str(p).strip()]
    return _create_subclient(source, {**target, "backupsetId": key}, name, paths, str(request.get("policy") or "").strip())
