"""Protected objects and their restore points from Veeam, read-only.

References (revision 1.3-rev3; field names still need confirming against a real server):
https://helpcenter.veeam.com/references/vbr/13/rest/1.3-rev3/tag/Backup-Objects
https://helpcenter.veeam.com/references/vbr/13/rest/1.3-rev3/tag/Backups
https://helpcenter.veeam.com/references/vbr/13/rest/1.3-rev3/tag/Restore-Points
"""

from .common import SourceError
from .veeam_infra import _all

MAX_OBJECTS = 2000  # one restore point request each
MAX_POINTS = 100    # newest per object and backup

KINDS = {"vmware": "VMware VM", "hyperv": "Hyper-V VM", "windowsphysical": "Physical server",
         "linuxphysical": "Physical server", "unstructureddata": "File share", "microsoftsql": "Database",
         "oracle": "Database", "saphana": "Database", "clouddirector": "Cloud Director VM", "nutanix": "Nutanix VM",
         "aws": "Cloud machine", "azurecompute": "Cloud machine", "gce": "Cloud machine", "entraid": "Entra ID"}


def protection(source):
    """Every object in a backup, with the jobs it belongs to and its newest restore points.

    `complete` is only true when everything was read: the app may then say something is absent.
    """
    try:
        backups = {b.get("id"): b for b in _all(source, "/api/v1/backups")}
        objects = _all(source, "/api/v1/backupObjects")
    except SourceError as err:
        return {"ok": False, "problems": [str(err)]}
    problems, assets, names = [], {}, {}
    if len(objects) > MAX_OBJECTS:
        problems.append(f"Only the first {MAX_OBJECTS} of {len(objects)} objects were read.")
    for item in objects[:MAX_OBJECTS]:
        object_id, backup = item.get("objectId"), backups.get(item.get("backupId")) or {}
        key = f"{item.get('platformId')}:{object_id}" if object_id else str(item.get("id"))
        # The same platform id under a different name is kept apart rather than merged.
        if names.setdefault(key, item.get("name")) != item.get("name"):
            key = f"{key}:{item.get('id')}"
        platform = item.get("platformName") or ""
        asset = assets.setdefault(key, {
            "id": key, "name": item.get("name") or "(unnamed)", "platform": platform,
            "kind": KINDS.get(platform.lower(), item.get("type") or platform or "Object"),
            "meta": {k: v for k, v in (("objectType", item.get("type")), ("viType", item.get("viType")),
                                       ("path", item.get("path")), ("vendorObjectId", object_id)) if v},
            "jobs": [], "points": [], "all_points": True})
        if backup.get("jobId") and backup["jobId"] not in asset["jobs"]:
            asset["jobs"].append(backup["jobId"])
        try:
            data = source._call("GET", "/api/v1/restorePoints", query={
                "backupObjectIdFilter": item.get("id"), "orderColumn": "CreationTime", "orderAsc": "false",
                "limit": MAX_POINTS}).get("data")
            if not isinstance(data, list):
                raise SourceError("unexpected response from /api/v1/restorePoints")
        except SourceError as err:
            problems.append(f"Restore points of {asset['name']}: {err}")
            asset["all_points"], asset["points_collected"] = False, False
            continue
        asset["all_points"] = asset["all_points"] and len(data) < MAX_POINTS
        for point in data:
            used = backups.get(point.get("backupId")) or backup
            asset["points"].append({
                "id": point.get("id"), "created": point.get("creationTime"), "type": point.get("type"),
                "backup_id": point.get("backupId"), "backup_name": used.get("name"), "job_id": used.get("jobId"),
                "repository_id": used.get("repositoryId"), "repository_name": used.get("repositoryName"),
                "malware": point.get("malwareStatus"), "operations": point.get("allowedOperations") or []})
    for asset in assets.values():
        asset["points"] = sorted(asset["points"], key=lambda p: str(p["created"]), reverse=True)[:MAX_POINTS]
    return {"ok": True, "complete": not problems, "points_collected": True,
            "problems": problems[:20], "assets": list(assets.values())}
