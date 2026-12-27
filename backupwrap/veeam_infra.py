"""Read-only Veeam infrastructure and repository capacity.

References (field names are taken from the documented response samples):
https://helpcenter.veeam.com/references/vbr/13/rest/1.3-rev3/tag/Managed-Servers
https://helpcenter.veeam.com/references/vbr/13/rest/1.3-rev3/tag/Proxies
https://helpcenter.veeam.com/references/vbr/13/rest/1.3-rev3/tag/Repositories
https://helpcenter.veeam.com/references/vbr/13/rest/1.3-rev3/tag/Agents
"""

import time

from .common import SourceError

PAGE_SIZE = 200
BASE = "/api/v1/backupInfrastructure"
GB = 1024 ** 3  # the documentation says "GB" without defining it; binary units are assumed
CLOUD = ("azure", "amazon", "s3", "google", "ibmcloud", "wasabi", "veeamvault", "veeamdatacloud", "cloud")


def _all(source, path, **query):
    items, skip = [], 0
    while True:
        body = source._call("GET", path, query={**query, "skip": skip, "limit": PAGE_SIZE})
        data = body.get("data")
        if not isinstance(data, list):
            raise SourceError(f"unexpected response from {path}")
        items += data
        if len(data) < PAGE_SIZE:
            return items
        skip += PAGE_SIZE


def storage_kind(kind):
    lower = (kind or "").lower()
    if lower == "linuxhardened":
        return "hardened"
    if lower == "extendablerepository":
        return "scale-out"
    if any(word in lower for word in CLOUD):
        return "object"
    return "disk"


def _component(item, kind, status, raw_status, meta=None, links=None, capacity=None):
    return {"id": f"{kind}:{item.get('id')}", "type": kind, "name": item.get("name") or "(unnamed)",
            "status": status, "raw_status": raw_status, "meta": {k: v for k, v in (meta or {}).items() if v},
            "links": [{"to": to, "kind": why} for to, why in links or []], "capacity": capacity}


def _host(item, why):
    return [(f"server:{item['hostId']}", why)] if item.get("hostId") else []


def _capacity(item):
    total, free = item.get("capacityGB"), item.get("freeGB")
    # Object storage and unreachable repositories report no capacity; zero is not "full".
    if not isinstance(total, (int, float)) or not isinstance(free, (int, float)) or total <= 0:
        return None
    used = item.get("usedSpaceGB")
    return {"total_bytes": int(total * GB), "free_bytes": int(free * GB),
            "backup_bytes": int(used * GB) if isinstance(used, (int, float)) else None,
            "vendor": {"capacityGB": total, "freeGB": free, "usedSpaceGB": used}}


def _online(item):
    if item.get("isOnline") is False:
        return "offline"
    if item.get("isDisabled"):
        return "maintenance"
    if item.get("isOutOfDate"):
        return "degraded"
    return "online" if item.get("isOnline") else "unknown"


def _flags(item):
    words = ["Online" if item.get("isOnline") else "Offline"]
    words += [word for key, word in (("isDisabled", "Disabled"), ("isOutOfDate", "Out of date")) if item.get(key)]
    return ", ".join(words)


def infrastructure(source):
    """Everything readable. A part that fails is listed in `problems`, the rest is still returned."""
    components, problems, categories, hosts = {}, [], [], {}

    def part(name, kind, work):
        http = getattr(source, "http", None)
        started, sent = time.monotonic(), getattr(http, "requests", 0)
        record = {"category": name, "type": kind, "ok": True}
        try:
            for component in work():
                for link in component["links"]:
                    link["via"] = name  # which vendor list stated the relationship
                components[component["id"]] = component
        except SourceError as err:
            problems.append({"part": name, "error": str(err), "kind": err.kind})
            record.update(ok=False, error=str(err), error_kind=err.kind)
        if kind == "malwareevent":
            record["complete"] = False
        record.update(seconds=round(time.monotonic() - started, 2), requests=getattr(http, "requests", 0) - sent)
        categories.append(record)

    def servers():
        for item in _all(source, f"{BASE}/managedServers"):
            hosts[item.get("id")] = item.get("name")
            status = {"available": "online", "unavailable": "offline"}.get(str(item.get("status")).lower(), "unknown")
            yield _component(item, "server", status, item.get("status"),
                             {"vendorType": item.get("type"), "description": item.get("description")})

    def proxies():
        for item in _all(source, f"{BASE}/proxies/states"):
            yield _component(item, "proxy", _online(item), _flags(item),
                             {"vendorType": item.get("type"), "host": item.get("hostName"),
                              "description": item.get("description")}, _host(item, "runs on"))

    def repositories():
        states = _all(source, f"{BASE}/repositories/states")
        standalone = {r.get("id") for r in _all(source, f"{BASE}/repositories/states", excludeExtents="true")}
        for item in states:
            yield _component(item, "repository", _online(item), _flags(item),
                             {"vendorType": item.get("type"), "storage": storage_kind(item.get("type")),
                              "host": item.get("hostName"), "path": item.get("path"),
                              "extent": item.get("id") not in standalone,
                              "immutability": "Hardened repository type" if item.get("type") == "LinuxHardened" else None,
                              "description": item.get("description")},
                             _host(item, "hosted on"), _capacity(item))

    def scale_out():
        for item in _all(source, f"{BASE}/scaleOutRepositories"):
            extents = _all(source, f"{BASE}/repositories/states", sobrIdFilter=item.get("id"))
            known = [components.get(f"repository:{e.get('id')}") for e in extents]
            for repository in filter(None, known):
                repository["links"].append({"to": f"scaleout:{item.get('id')}", "kind": "extent of"})
            sizes = [r["capacity"] for r in known if r and r["capacity"]]
            total = None
            if sizes and len(sizes) == len(extents):
                total = {key: sum(s[key] or 0 for s in sizes) for key in ("total_bytes", "free_bytes", "backup_bytes")}
                total["vendor"] = {"summedFromExtents": len(sizes)}
            statuses = {r["status"] for r in known if r}
            status = ("unknown" if not statuses else "online" if statuses == {"online"}
                      else "offline" if statuses == {"offline"} else "degraded")
            yield _component(item, "scaleout", status, f"{len(extents)} extents",
                             {"storage": "scale-out", "description": item.get("description"),
                              "capacityTier": "Enabled" if (item.get("capacityTier") or {}).get("isEnabled") else None,
                              "archiveTier": "Enabled" if (item.get("archiveTier") or {}).get("isEnabled") else None},
                             capacity=total)

    def groups():
        for item in _all(source, "/api/v1/agents/protectionGroups"):
            yield _component(item, "protectiongroup", "unknown", "No status reported",
                             {"vendorType": item.get("type"), "description": item.get("description")})

    def mount_servers():
        for item in _all(source, f"{BASE}/mountServers"):  # its id is the managed server's id
            yield _component(item | {"name": hosts.get(item.get("id")) or f"{item.get('type')} mount server"},
                             "mountserver", "unknown", "No status reported",
                             {"vendorType": item.get("type"), "default": item.get("isDefault")},
                             [(f"server:{item.get('id')}", "runs on")] if item.get("id") in hosts else [])

    def wan_accelerators():
        for item in _all(source, f"{BASE}/wanAccelerators"):
            server, cache = item.get("server") or {}, item.get("cache") or {}
            yield _component(item, "wanaccelerator", "unknown", "No status reported",
                             {"description": server.get("description"), "streams": server.get("streamsCount"),
                              "trafficPort": server.get("trafficPort"),
                              "cacheSize": cache.get("cacheSize") and f"{cache['cacheSize']} {cache.get('cacheSizeUnit') or ''}".strip()},
                             _host(server, "runs on"))

    def replicas():
        for item in _all(source, "/api/v1/replicas"):
            yield _component(item, "replica", "unknown", item.get("state"),
                             {"vendorType": item.get("type"), "platform": item.get("platformName"),
                              "job": item.get("jobId"), "restorePoints": item.get("restorePointsCount"),
                              "sizeBytes": item.get("replicaSizeBytes"), "created": item.get("creationTime")})

    def license_():
        item = source._call("GET", "/api/v1/license")
        if not item.get("status"):
            raise SourceError("unexpected response from /api/v1/license")
        instances = item.get("instanceLicenseSummary") or {}
        yield _component({"id": "installed", "name": f"{item.get('edition')} license"}, "license",
                         "online" if item["status"] == "Valid" else "degraded", item["status"],
                         {"vendorType": item.get("type"), "licensedInstances": instances.get("licensedInstancesNumber"),
                          "usedInstances": instances.get("usedInstancesNumber"),
                          "expires": instances.get("expirationDate"),
                          "supportExpires": instances.get("supportExpirationDate")})

    def malware():
        # The list only grows, so just the newest page is read and nothing is ever marked as removed from it.
        body = source._call("GET", "/api/v1/malwareDetection/events",
                            query={"orderColumn": "DetectionTimeUtc", "orderAsc": "false", "skip": 0, "limit": PAGE_SIZE})
        if not isinstance(body.get("data"), list):
            raise SourceError("unexpected response from /api/v1/malwareDetection/events")
        for item in body["data"]:
            machine = item.get("machine") or {}
            bad = item.get("state") != "FalsePositive" and item.get("severity") in ("Suspicious", "Infected")
            yield _component(item | {"name": f"{item.get('typeDisplayName') or item.get('type')}: {machine.get('displayName')}"},
                             "malwareevent", "degraded" if bad else "unknown",
                             f"{item.get('severity')} / {item.get('state')}",
                             {"detected": item.get("detectionTimeUtc"), "machine": machine.get("displayName"),
                              "detectedBy": item.get("engine") or item.get("source"), "description": item.get("details")})

    # managed servers come first: mount servers take their names from them
    for name, kind, work in (("managed servers", "server", servers), ("proxies", "proxy", proxies),
                             ("repositories", "repository", repositories),
                             ("scale-out repositories", "scaleout", scale_out),
                             ("protection groups", "protectiongroup", groups),
                             ("mount servers", "mountserver", mount_servers),
                             ("WAN accelerators", "wanaccelerator", wan_accelerators),
                             ("replicas", "replica", replicas), ("license", "license", license_),
                             ("malware events", "malwareevent", malware)):
        part(name, kind, work)
    return {"components": list(components.values()), "problems": problems, "categories": categories}
