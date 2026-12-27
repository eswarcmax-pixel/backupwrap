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
              "server_rescan": "server", "maintenance_on": "scaleout", "maintenance_off": "scaleout"}
DISRUPTIVE = ("proxy_disable", "maintenance_on")  # these need a second person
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


def operate(source, component_id, operation):
    kind, _, key = component_id.partition(":")
    if OPERATIONS.get(operation) != kind or not key:
        raise SourceError("that operation does not apply to this component")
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
    mode = "enable" if operation == "maintenance_on" else "disable"
    started = source._call("POST", f"{BASE}/scaleOutRepositories/{quoted}/{mode}MaintenanceMode",
                           json_body={"repositoryIds": extents})
    return _session(source, started, "maintenance mode change")
