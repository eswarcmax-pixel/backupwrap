"""Veeam guest file restore: mount a restore point of a Windows machine, look through it, and put chosen items back
without overwriting anything. Unverified on a real server, so it runs only against BackupWrap's simulators."""

import time
import urllib.parse

from .common import SourceError

BROWSE = "/api/v1/backupBrowser/flr"
POLLS = 5
PAGE = 200


def _session(source, session_id):
    if not (source.allow_actions and source.allow_recovery):
        raise SourceError("this connection does not allow restores")
    if not source._simulated():
        raise SourceError("file restore is not validated on a real server yet")
    return urllib.parse.quote(session_id, safe="")


def open_session(source, point_id, reason):
    _session(source, "")
    found = source._call("POST", "/api/v1/restore/flr", json_body={
        "restorePointId": point_id, "type": "Windows", "mountMode": "Automatic", "reason": reason[:200],
        "autoUnmount": {"isEnabled": True, "noActivityPeriodInMinutes": 30}})
    if not found.get("sessionId"):
        raise SourceError("the backup server did not return a restore session")
    return found["sessionId"]


def browse(source, session_id, path, skip=0):
    found = source._call("POST", f"{BROWSE}/{_session(source, session_id)}/browse",
                         json_body={"path": path, "pagination": {"skip": skip, "limit": PAGE}})
    if not isinstance(found.get("items"), list):
        raise SourceError("unexpected response while browsing")
    items = [{"name": i.get("name"), "type": i.get("type"), "size": i.get("size"), "modified": i.get("modifiedDate"),
              "location": i.get("location")} for i in found["items"]]
    return {"path": found.get("path", path), "items": items, "total": (found.get("pagination") or {}).get("total")}


def restore(source, session_id, paths):
    """To the original place, keeping what is there: restored copies are added beside existing files."""
    task = source._call("POST", f"{BROWSE}/{_session(source, session_id)}/restore",
                        json_body={"sourcePath": paths, "restoreType": "Keep"})
    key = urllib.parse.quote(str(task.get("id") or ""), safe="")
    for attempt in range(POLLS):
        if task.get("state") == "Stopped":
            return task.get("result") == "Success", f"The restore task ended with {task.get('result')}."
        if attempt < POLLS - 1:
            time.sleep(3)
        task = source._call("GET", f"/api/v1/tasks/{key}")
    return False, "Veeam accepted the restore, but it had not finished. Check it in the Veeam console."


def close(source, session_id):
    source._call("POST", f"/api/v1/restore/flr/{_session(source, session_id)}/unmount")
