"""Browsing a subclient's backed-up files and restoring chosen ones, as Commvault's Python SDK does it
(POST /DoBrowse and POST /CreateTask). Tried only against BackupWrap's simulator.

A restore goes to a new folder on the same client and never overwrites. It is reported as started, never as done.
"""

from .common import SourceError

IDS = ("clientName", "clientId", "appName", "applicationId", "instanceName", "instanceId", "backupsetName",
       "backupsetId", "subclientName", "subclientId")
PAGE = 200


def _ready(source, subclient):
    if not (source.allow_actions and source.allow_recovery):
        raise SourceError("this connection does not allow restores")
    if not source._simulated():
        raise SourceError("Commvault file restore is not validated on a real CommServe yet")
    if not all(subclient.get(k) not in (None, "") for k in IDS):
        raise SourceError("BackupWrap has not read enough about this subclient. Wait for the next read.")
    return {k: int(v) if k.endswith("Id") else v for k, v in subclient.items() if k in IDS}


def browse(source, subclient, path="\\", skip=0):
    at = _ready(source, subclient)
    body = source._call("POST", "/DoBrowse", json_body={
        "opType": 0, "mode": {"mode": 2}, "paths": [{"path": path or "\\"}],
        "options": {"showDeletedFiles": False, "restoreIndex": True, "vsDiskBrowse": False, "vsFileBrowse": False,
                    "includeMetadata": False, "hideUserHidden": False},
        "entity": {k: at[k] for k in ("clientName", "clientId", "applicationId", "instanceId", "backupsetId",
                                      "subclientId")},
        "timeRange": {"fromTime": 0, "toTime": 0}, "advOptions": {"copyPrecedence": 0}, "ma": {"clientName": ""},
        "queries": [{"type": 0, "queryId": "dataQuery", "dataParam": {
            "sortParam": {"ascending": False, "sortBy": [0]},
            "paging": {"pageSize": PAGE, "skipNode": skip, "firstNode": 0}}}]})
    responses = body.get("browseResponses")
    if not isinstance(responses, list) or not responses:
        raise SourceError("unexpected response while browsing")
    result = responses[0].get("browseResult")
    if not result:
        messages = responses[0].get("messages") or [{}]
        raise SourceError(messages[0].get("errorMessage") or "Commvault returned nothing to browse")
    found = result.get("dataResultSet") or []
    items = []
    for row in found if isinstance(found, list) else [found]:
        is_file = str((row.get("flags") or {}).get("file", "")).lower() in ("true", "1")
        items.append({"name": row.get("displayName") or row.get("name"), "type": "File" if is_file else "Folder",
                      "size": row.get("size"), "modified": row.get("modificationTime"), "location": row.get("path")})
    return {"path": path, "items": items}


def destination_of(text):
    """A folder of its own: absolute, not a root, and nothing that climbs out of it."""
    folder = text.strip()
    parts = [p for p in folder.replace("\\", "/").split("/") if p]
    absolute = folder.startswith("/") or (len(folder) > 2 and folder[1] == ":")
    if not absolute or ".." in parts or len(parts) < (2 if folder[1:2] == ":" else 1):
        raise SourceError("give a full path to a folder, not a drive or the root")
    return folder


def restore(source, subclient, paths, destination):
    at = _ready(source, subclient)
    if not paths:
        raise SourceError("choose what to restore")
    folder = destination_of(destination)
    commcell = (source._call("GET", "/CommServ").get("commcell") or {}).get("commCellId")
    if commcell is None:
        raise SourceError("the CommCell could not be identified")
    client = {"clientName": at["clientName"]}
    body = source._call("POST", "/CreateTask", json_body={"taskInfo": {
        "associations": [at],
        "task": {"initiatedFrom": 2, "taskType": 1, "policyType": 0, "taskFlags": {"disabled": False}},
        "subTasks": [{"subTaskOperation": 1, "subTask": {"subTaskType": 3, "operationType": 1001}, "options": {
            "commonOpts": {},
            "restoreOptions": {
                "impersonation": {"useImpersonation": False, "user": {"userName": "", "password": ""}},
                "browseOption": {"commCellId": commcell, "listMedia": False, "useExactIndex": False, "noImage": False,
                                 "liveBrowse": False, "timeRange": {},
                                 "mediaOption": {"mediaAgent": {"mediaAgentName": ""}, "library": {}, "drivePool": {},
                                                 "proxyForSnapClients": {"clientName": ""},
                                                 "copyPrecedence": {"copyPrecedenceApplicable": False,
                                                                    "copyPrecedence": 0}},
                                 "backupset": {**client, "appName": at["appName"]}},
                "commonOptions": {"systemStateBackup": False, "clusterDBBackedup": False, "powerRestore": False,
                                  "restoreToDisk": False, "indexFreeRestore": False, "offlineMiningRestore": False,
                                  "onePassRestore": False, "detectRegularExpression": True, "wildCard": False,
                                  "preserveLevel": 1, "restoreToExchange": False, "stripLevel": 0,
                                  "skipErrorsAndContinue": False, "restoreACLs": True, "stripLevelType": 0,
                                  "allVersion": False, "unconditionalOverwrite": False, "includeAgedData": False,
                                  "validateOnly": False},
                "destination": {"isLegalHold": False, "inPlace": False, "destPath": [folder], "destClient": client,
                                "destinationInstance": {"instanceName": at["instanceName"]}, "noOfStreams": 10},
                "fileOption": {"sourceItem": paths, "browseFilters": []},
                "virtualServerRstOption": {"isFileBrowse": False},
                "sharePointRstOption": {"is90OrUpgradedClient": False},
                "volumeRstOption": {"volumeLeveRestore": False, "volumeLevelRestoreType": "PHYSICAL_VOLUME"}}}}]}})
    if body.get("errorCode") or not body.get("jobIds"):
        raise SourceError(f"Commvault did not start a restore job (error {body.get('errorCode') or 'none given'})")
    return f"Commvault started restore job {body['jobIds'][0]} into {folder}. Its outcome is shown with the jobs."
