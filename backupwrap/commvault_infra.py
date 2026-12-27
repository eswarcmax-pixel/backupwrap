"""Read-only discovery of a CommServe: clients, client groups, MediaAgents, libraries, storage policies and plans.

Paths and reply fields are those Commvault's own Python SDK uses (github.com/Commvault/cvpysdk, Apache-2.0).
None has been tried against a real CommServe, so every reply is checked and a list that does not look as
expected is reported as unreadable instead of being treated as empty.
"""

import urllib.parse

from .common import SourceError

DETAIL_LIMIT = 500  # clients, and groups, read one by one in a single sync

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


def _dig(value, *keys):
    for key in keys:
        value = value.get(key) if isinstance(value, dict) else (
            value[key] if isinstance(value, list) and isinstance(key, int) and len(value) > key else None)
    return value


def _commserve(source):
    body = source._call("GET", "/CommServ")
    name = _dig(body, "commcell", "commCellName")
    if name is None:
        raise SourceError("unexpected response from /CommServ: no CommCell name")
    meta = {"host": body.get("hostName"), "commcellId": _dig(body, "commcell", "commCellId"),
            "version": body.get("csVersionInfo"), "servicePack": body.get("currentSPVersion"),
            "release": body.get("releaseName"), "timeZone": _dig(body, "csTimeZone", "TimeZoneName")}
    return _component("commserve", "commserve", name, meta=meta)


def _client_facts(source, key):
    body = source._call("GET", f"/Client/{urllib.parse.quote(key, safe='')}")
    found = _dig(body, "clientProperties", 0)
    if not isinstance(found, dict):
        raise SourceError("unexpected response from /Client/{clientID}: no client properties")
    return {"os": _dig(found, "client", "osInfo", "OsDisplayInfo", "OSName"),
            "release": _dig(found, "client", "versionInfo", "GalaxyRelease", "ReleaseString"),
            "version": _dig(found, "client", "versionInfo", "version"),
            "networkReadiness": _dig(found, "clientProps", "networkReadiness", "status")}


def _agents(source, client):
    key = client["id"].split(":", 1)[1]
    body = source._call("GET", "/Agent", query={"clientId": key})
    # an empty reply means no agents; any other reply without the list is not understood
    rows = [] if body == {} else body.get("agentProperties") if isinstance(body, dict) else None
    if not isinstance(rows, list):
        raise SourceError("unexpected response from /Agent")
    for row in rows:
        ida, name = _dig(row, "idaEntity", "applicationId"), _dig(row, "idaEntity", "appName")
        if ida is None:
            raise SourceError("unexpected response from /Agent: an entry has no 'applicationId'")
        agent = _component("ida", f"{key}-{ida}", f"{name} on {client['name']}", meta={"agentType": name})
        agent["links"] = [{"to": client["id"], "kind": "installed on"}]
        yield agent


def _members(source, group, by_name):
    key = urllib.parse.quote(group["id"].split(":", 1)[1], safe="")
    detail = _dig(source._call("GET", f"/ClientGroup/{key}"), "clientGroupDetail")
    if not isinstance(detail, dict):
        raise SourceError("unexpected response from /ClientGroup/{clientGroupId}")
    names = [c.get("clientName") for c in detail.get("associatedClients") or []]
    group["meta"]["members"] = str(len(names))
    group["links"] = [{"to": by_name[n.lower()], "kind": "has member"} for n in names if n and n.lower() in by_name]


def _details(source, components, problems, categories):
    """What needs one request per client or group. A failure stops that pass and is reported."""
    clients = [c for c in components.values() if c["type"] == "client"]
    groups = [c for c in components.values() if c["type"] == "clientgroup"]
    by_name = {c["name"].lower(): c["id"] for c in clients}

    def run(part, work):
        try:
            work()
            return None
        except SourceError as err:
            problems.append({"part": part, "error": str(err), "kind": err.kind})
            return err

    def client_details():
        for client in clients[:DETAIL_LIMIT]:
            facts = _client_facts(source, client["id"].split(":", 1)[1])
            client["meta"].update({k: str(v) for k, v in facts.items() if v})

    def agents():
        for client in clients[:DETAIL_LIMIT]:
            for agent in _agents(source, client):
                components[agent["id"]] = agent

    def members():
        for group in groups[:DETAIL_LIMIT]:
            _members(source, group, by_name)

    run("client details", client_details)
    record = {"category": "installed agents", "type": "ida", "ok": True, "complete": len(clients) <= DETAIL_LIMIT}
    err = run("installed agents", agents)
    if err:
        record.update(ok=False, complete=False, error=str(err), error_kind=err.kind)
    # without a readable client list, agents of unlisted clients were never asked for
    if any(c["type"] == "client" and not c["ok"] for c in categories):
        record["complete"] = False
    categories.append(record)
    run("client group members", members)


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
    record = {"category": "CommServe", "type": "commserve", "ok": True, "complete": True}
    try:
        server = _commserve(source)
        components[server["id"]] = server
    except SourceError as err:
        problems.append({"part": "CommServe", "error": str(err), "kind": err.kind})
        record.update(ok=False, complete=False, error=str(err), error_kind=err.kind)
    categories.append(record)
    for key, name in seen_clients.items():
        components.setdefault(f"client:{key}", _component("client", key, name, "Seen in recent jobs"))
    _details(source, components, problems, categories)
    return {"components": list(components.values()), "problems": problems, "categories": categories}
