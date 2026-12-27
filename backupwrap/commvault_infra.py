"""Read-only discovery of a CommServe: clients, client groups, MediaAgents, libraries, storage policies and plans.

Paths and reply fields are those Commvault's own Python SDK uses (github.com/Commvault/cvpysdk, Apache-2.0).
None has been tried against a real CommServe, so every reply is checked and a list that does not look as
expected is reported as unreadable instead of being treated as empty.
"""

from .common import SourceError

# (category, component type, path, query, where the list is, where the entry is, id field, name field)
LISTS = (
    ("clients", "client", "/Client", None, "clientProperties", ("client", "clientEntity"), "clientId", "clientName"),
    ("client groups", "clientgroup", "/ClientGroup", None, "groups", (), "Id", "name"),
    ("MediaAgents", "mediaagent", "/V2/MediaAgents", None, "mediaAgentList", ("mediaAgent",),
     "mediaAgentId", "mediaAgentName"),
    ("libraries", "library", "/Library", None, "response", ("entityInfo",), "id", "name"),
    ("storage policies", "storagepolicy", "/StoragePolicy", {"getAll": "TRUE"}, "policies", (),
     "storagePolicyId", "storagePolicyName"),
    ("plans", "plan", "/V2/Plan", None, "plans", ("plan",), "planId", "planName"),
)


def _component(kind, key, name, raw_status="", meta=None):
    return {"id": f"{kind}:{key}", "type": kind, "name": str(name or "(unnamed)"), "status": "unknown",
            "raw_status": raw_status, "meta": {k: v for k, v in (meta or {}).items() if v}, "links": []}


def _list(source, kind, path, query, container, inside, id_field, name_field):
    body = source._call("GET", path, **({"query": query} if query else {}))
    rows = body.get(container) if isinstance(body, dict) else None
    if not isinstance(rows, list):
        raise SourceError(f"unexpected response from {path}: no '{container}' list")
    found = []
    for row in rows:
        entry = row
        for step in inside:
            entry = entry.get(step) if isinstance(entry, dict) else None
        if not isinstance(entry, dict) or entry.get(id_field) is None:
            raise SourceError(f"unexpected response from {path}: an entry has no '{id_field}'")
        meta, raw = {}, ""
        if kind == "client":
            meta = {"host": entry.get("hostName"), "displayName": entry.get("displayName")}
        elif kind == "mediaagent":
            meta = {"os": ((row.get("osInfo") or {}).get("OsDisplayInfo") or {}).get("OSName")}
            raw = "" if row.get("status") is None else f"Reported status {row['status']}"
        found.append(_component(kind, entry[id_field], entry.get(name_field), raw, meta))
    return found


def discover(source, seen_clients):
    """Every list is read on its own, so one that fails does not hide the others.

    `seen_clients` ({id: name}) are the clients named by recent jobs; they are kept even if /Client cannot be read.
    """
    components, problems, categories = {}, [], []
    for category, kind, *where in LISTS:
        record = {"category": category, "type": kind, "ok": True, "complete": True}
        try:
            for component in _list(source, kind, *where):
                components[component["id"]] = component
        except SourceError as err:
            problems.append({"part": category, "error": str(err), "kind": err.kind})
            record.update(ok=False, complete=False, error=str(err), error_kind=err.kind)
        categories.append(record)
    for key, name in seen_clients.items():
        components.setdefault(f"client:{key}", _component("client", key, name, "Seen in recent jobs"))
    return {"components": list(components.values()), "problems": problems, "categories": categories}
