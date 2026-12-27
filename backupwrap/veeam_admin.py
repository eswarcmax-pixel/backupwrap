"""Infrastructure operations from the Veeam REST specification (1.3-rev3). Tried only against our simulator.

Each one is confirmed by reading the server again, or by the session Veeam returns. Nothing here adds, removes,
upgrades or moves anything.
"""

import time
import urllib.parse

from .common import SourceError

CONFIRMED, NOT_CONFIRMED = "Confirmed", "Not confirmed"
BASE = "/api/v1/backupInfrastructure"
# operation -> the component type it applies to
OPERATIONS = {"proxy_enable": "proxy", "proxy_disable": "proxy", "repository_rescan": "repository",
              "server_rescan": "server", "maintenance_on": "scaleout", "maintenance_off": "scaleout",
              "failover_now": "replica", "failover_undo": "replica",
              "failover_planned": "replica", "failover_permanent": "replica", "failback_start": "replica",
              "failback_switch": "replica", "failback_commit": "replica", "failback_undo": "replica",
              "instant_recovery": "restorepoint", "instant_recovery_stop": "restorepoint"}
DISRUPTIVE = ("proxy_disable", "maintenance_on", "failover_now", "failover_undo", "instant_recovery",
              "failover_planned", "failover_permanent", "failback_start", "failback_switch", "failback_commit",
              "failback_undo")  # second person
# Each family has its own permission and its own switch on the connection: allowing one allows no other.
PERMISSION = {name: "recovery.execute" if kind == "restorepoint" else "dr.failover" if kind == "replica"
              else "infrastructure.operate" for name, kind in OPERATIONS.items()}
MODE = {name: {"recovery.execute": "allow_recovery", "dr.failover": "allow_failover",
               "infrastructure.operate": "allow_infrastructure"}[permission] for name, permission in PERMISSION.items()}
POLLS = 10


def _session(source, started, what):
    """Wait a little for the session Veeam started, and say how it ended."""
    key = started.get("id")
    for attempt in range(POLLS):
        if not key:
            break
        session = source._call("GET", f"/api/v1/sessions/{urllib.parse.quote(key, safe='')}")
        if session.get("state") == "Stopped":
            result = (session.get("result") or {}).get("result")
            word = CONFIRMED if result in ("Success", "Warning") else NOT_CONFIRMED
            return f"{word}: Veeam's {what} session ended with {result or 'no result'}"
        if attempt < POLLS - 1:
            time.sleep(3)
    return f"{NOT_CONFIRMED}: Veeam started the {what}, but it had not finished when last checked"


def _listed(source, path, key):
    found = source._call("GET", path, query={"limit": 500}).get("data")
    if not isinstance(found, list):
        raise SourceError(f"unexpected response from {path}")
    return next((item for item in found if item.get("id") == key), None)


# operation: (path under /api/v1, the states that show it happened). The state changes between them are our reading
# of the product's behaviour; the specification lists the states, not which operation leads to which.
REPLICA = {
    "failover_now": ("failover/failoverNow", ("Failover",)),
    "failover_planned": ("failover/plannedFailover", ("Failover",)),
    "failover_undo": ("failover/undoFailover", ("Ready",)),
    "failover_permanent": ("failover/permanentFailover", ("PermanentFailover",)),
    "failback_start": ("failback/failbackToProduction", ("ReadyToSwitch", "Failback")),
    "failback_switch": ("failback/switchToProduction", ("Failback",)),
    "failback_commit": ("failback/commitFailback", ("Ready",)),
    "failback_undo": ("failback/undoFailback", ("Failover",)),
}


def _failover(source, key, operation):
    """Act on the newest point of a snapshot replica and read the replica's state back."""
    quoted = urllib.parse.quote(key, safe="")
    points = source._call("GET", f"/api/v1/replicas/{quoted}/replicaPoints", query={"limit": 500}).get("data")
    if not points:
        raise SourceError("the replica has no restore points")
    newest = max(points, key=lambda p: p.get("creationTime") or "")
    path, wanted = REPLICA[operation]
    if operation == "failback_start":  # back to the original machine
        body = {"restorePointFailbackItems": [{"replicaPointId": newest["id"], "settings": {"type": "OriginalVM"}}],
                "generalSettings": {"reason": "Requested through BackupWrap", "powerOnTargetVM": True}}
    else:
        body = {"replicaPointIds": [newest["id"]]}
        if path.startswith("failover/"):
            body["reason"] = "Requested through BackupWrap"
    source._call("POST", f"/api/v1/{path}/vSphere/snapshot", json_body=body)
    for attempt in range(POLLS):
        state = source._call("GET", f"/api/v1/replicas/{quoted}").get("state")
        if state in wanted:
            return f"{CONFIRMED}: the replica is in state {state}, using the point of {newest.get('creationTime')}"
        if attempt < POLLS - 1:
            time.sleep(3)
    return f"{NOT_CONFIRMED}: Veeam accepted the request, but the replica is in state {state}"


def _recovery(source, point_id, operation, request):
    """Instant Recovery of a VM as a copy under a new name, with its network disconnected. It never overwrites."""
    base = "/api/v1/restore/instantRecovery/vSphere/vm"

    def mount():
        found = source._call("GET", base, query={"limit": 500}).get("data") or []
        return next((m for m in found if (m.get("spec") or {}).get("restorePointId") == point_id
                     and m.get("state") != "Unpublished"), None)

    if operation == "instant_recovery_stop":
        running = mount()
        if not running:
            raise SourceError("no Instant Recovery of this restore point is running")
        session = source._call("POST", f"{base}/{urllib.parse.quote(running['id'], safe='')}/unmount")
        return _session(source, session, "stop publishing")
    name = str(request.get("name") or "").strip()
    if not name or len(name) > 80:
        raise SourceError("the recovered machine needs a new name")
    if mount():
        raise SourceError("this restore point is already published")
    scan = request.get("scan") is True
    session = source._call("POST", base, json_body={
        "restorePointId": point_id, "type": "Customized", "nicsEnabled": False, "powerUp": request.get("power_on") is True,
        "reason": str(request.get("reason") or "Requested through BackupWrap")[:200],
        "secureRestore": {"antivirusScanEnabled": scan, **({"virusDetectionAction": "AbortRecovery"} if scan else {})},
        "destination": {"restoredVmName": name}, "datastore": {"redirectEnabled": False}})
    for attempt in range(POLLS):
        running = mount()
        if running and running.get("state") == "Mounted":
            return f"{CONFIRMED}: Veeam reports {name} mounted, with its network disconnected"
        if running and running.get("state") == "Failed":
            return f"{NOT_CONFIRMED}: the mount failed. {running.get('errorMessage') or ''}"
        if attempt < POLLS - 1:
            time.sleep(3)
    return f"{NOT_CONFIRMED}: Veeam started session {session.get('id')}, but no mount was reported yet"


def operate(source, component_id, operation, request=None):
    kind, _, key = component_id.partition(":")
    if OPERATIONS.get(operation) != kind or not key:
        raise SourceError("that operation does not apply to this component")
    if kind == "replica":
        return _failover(source, key, operation)
    if kind == "restorepoint":
        return _recovery(source, key, operation, request or {})
    quoted = urllib.parse.quote(key, safe="")
    if operation in ("proxy_enable", "proxy_disable"):
        wanted = operation == "proxy_disable"
        source._call("POST", f"{BASE}/proxies/{quoted}/{'disable' if wanted else 'enable'}")
        proxy = _listed(source, f"{BASE}/proxies/states", key)
        ok = proxy is not None and bool(proxy.get("isDisabled")) == wanted
        return f"{CONFIRMED if ok else NOT_CONFIRMED}: the proxy {'is' if ok else 'is not reported as'} " \
               f"{'disabled' if wanted else 'enabled'}"
    if operation == "repository_rescan":
        return _session(source, source._call("POST", f"{BASE}/repositories/rescan", json_body={"repositoryIds": [key]}),
                        "rescan")
    if operation == "server_rescan":
        return _session(source, source._call("POST", f"{BASE}/managedServers/{quoted}/rescan"), "rescan")
    scale = _listed(source, f"{BASE}/scaleOutRepositories", key)
    extents = [e["id"] for e in ((scale or {}).get("performanceTier") or {}).get("performanceExtents") or [] if e.get("id")]
    if not extents:
        raise SourceError("the scale-out repository has no performance extents to act on")
    mode = "enableMaintenanceMode" if operation == "maintenance_on" else "disableMaintenanceMode"
    started = source._call("POST", f"{BASE}/scaleOutRepositories/{quoted}/{mode}",
                           json_body={"repositoryIds": extents})
    return _session(source, started, "maintenance mode change")
