"""Read-only Veeam infrastructure and repository capacity.

References (field names are taken from the documented response samples):
https://helpcenter.veeam.com/references/vbr/13/rest/1.3-rev3/tag/Managed-Servers
https://helpcenter.veeam.com/references/vbr/13/rest/1.3-rev3/tag/Proxies
https://helpcenter.veeam.com/references/vbr/13/rest/1.3-rev3/tag/Repositories
https://helpcenter.veeam.com/references/vbr/13/rest/1.3-rev3/tag/Agents
"""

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
    components, problems = {}, []

    def part(name, work):
        try:
            for component in work():
                components[component["id"]] = component
        except SourceError as err:
            problems.append({"part": name, "error": str(err), "kind": err.kind})

    def servers():
        for item in _all(source, f"{BASE}/managedServers"):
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

    for name, work in (("managed servers", servers), ("proxies", proxies), ("repositories", repositories),
                       ("scale-out repositories", scale_out), ("protection groups", groups)):
        part(name, work)
    return {"components": list(components.values()), "problems": problems}
