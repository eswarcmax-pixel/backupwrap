"""Store what the agent read about infrastructure and capacity."""

from datetime import datetime, timezone

from psycopg.types.json import Jsonb

MOST = 200_000  # more than this in one report is said to be left out, never dropped silently

STATUSES = ("online", "offline", "degraded", "maintenance", "unknown")
TYPES = ("server", "proxy", "repository", "scaleout", "protectiongroup", "mountserver", "wanaccelerator",
         "replica", "license", "malwareevent", "commserve", "client", "clientgroup", "mediaagent", "library",
         "storagepool", "tapedrive", "storagepolicy", "storagecopy", "ddb", "ddbpartition", "plan", "ida", "instance",
         "backupset", "subclient", "subclientpolicy", "hypervisor", "accessnode", "indexserver",
         "schedulepolicy", "schedule", "alertrule", "consolealert", "cvevent",
         "cvuser", "cvusergroup", "cvrole", "organization", "cvworkflow", "keyprovider", "cvlicense", "replicationgroup", "failovergroup", "recoverygroup", "recoverytarget", "drdestination", "operationwindow", "vm")


def _text(value, size=300):
    return value[:size] if isinstance(value, str) else ""


def _size(value):
    return value if isinstance(value, int) and not isinstance(value, bool) and 0 <= value < 2 ** 62 else None


def store(conn, agent, source, report):
    ok = report.get("ok") is True
    items = report.get("components") if isinstance(report.get("components"), list) else []
    problems = report.get("problems") if isinstance(report.get("problems"), list) else []
    if not ok:
        problems = [{"part": "inventory", "error": _text(report.get("error"), 500)}]
    seen, added = [], {}
    cut = ok and len(items) > MOST
    if cut:
        problems = problems[:19] + [{"part": "inventory", "kind": "limit",
                                     "error": f"Only {MOST} of {len(items)} objects were stored."}]
    before_all = {r["component_id"]: r for r in conn.execute(
        "select component_id, status, meta, links from component where agent_id = %s and source = %s",
        (agent["id"], source)).fetchall()} if ok else {}
    for item in items[:MOST] if ok else []:
        if not isinstance(item, dict) or item.get("type") not in TYPES or not _text(item.get("id")):
            continue
        key = (agent["id"], source, _text(item["id"]))
        status = item.get("status") if item.get("status") in STATUSES else "unknown"
        capacity = item.get("capacity") if isinstance(item.get("capacity"), dict) else {}
        total, free = _size(capacity.get("total_bytes")), _size(capacity.get("free_bytes"))
        if not total or free is None or free > total:
            total = free = None
        backup = _size(capacity.get("backup_bytes"))
        meta = {_text(k, 40): v[:500] if isinstance(v, str) else v for k, v in (item.get("meta") or {}).items()
                if isinstance(v, (str, bool, int, float))}
        # Every link is what the vendor's own data states; none is inferred here, and none has been
        # compared with the vendor console.
        links = [{"to": _text(link.get("to")), "kind": _text(link.get("kind"), 40), "via": _text(link.get("via"), 60),
                  "seen": datetime.now(timezone.utc).isoformat(timespec="seconds"), "verification": "vendor-reported"}
                 for link in (item.get("links") or [])[:500] if isinstance(link, dict)]
        vendor = capacity.get("vendor") if isinstance(capacity.get("vendor"), dict) else None
        before = before_all.get(key[2])
        if before and item.get("partial") is True:  # not asked about this time: what was read before still stands
            meta = {**before["meta"], **meta}
            have = {(link["to"], link["kind"]) for link in links}
            links += [link for link in before["links"] if (link["to"], link["kind"]) not in have][:500 - len(links)]
        conn.execute(
            "insert into component (agent_id, org_id, source, component_id, type, name, status, raw_status, meta, "
            "links, total_bytes, free_bytes, backup_bytes, vendor_capacity) "
            "values (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s) "
            "on conflict (agent_id, source, component_id) do update set type = excluded.type, name = excluded.name, "
            "status = excluded.status, raw_status = excluded.raw_status, meta = excluded.meta, "
            "links = excluded.links, total_bytes = excluded.total_bytes, free_bytes = excluded.free_bytes, "
            "backup_bytes = excluded.backup_bytes, vendor_capacity = excluded.vendor_capacity, present = true, "
            "last_seen = now()",
            (agent["id"], agent["org_id"], source, key[2], item["type"], _text(item.get("name")), status,
             _text(item.get("raw_status"), 200), Jsonb(meta), Jsonb(links), total, free, backup,
             Jsonb(vendor) if vendor else None))
        if not before or before["status"] != status:
            conn.execute("insert into health_event (org_id, agent_id, source, component_id, status, raw_status) "
                         "values (%s, %s, %s, %s, %s, %s)",
                         (agent["org_id"], agent["id"], source, key[2], status, _text(item.get("raw_status"), 200)))
        if total:
            conn.execute("insert into capacity_snapshot values (%s, %s, %s, %s, date_trunc('hour', now()), %s, %s, %s) "
                         "on conflict (agent_id, source, component_id, hour) do update set total_bytes = "
                         "excluded.total_bytes, free_bytes = excluded.free_bytes, backup_bytes = excluded.backup_bytes",
                         (agent["id"], agent["org_id"], source, key[2], total, free, backup))
        seen.append(key[2])
        if not before:
            added[item["type"]] = added.get(item["type"], 0) + 1
    categories = [{**c, "complete": False, "gone_after_seconds": None} if cut else c
                  for c in report.get("categories") or [] if isinstance(c, dict) and c.get("type") in TYPES][:40] \
        if ok else []
    if categories:  # each category answers for its own kind of resource
        for category in categories:
            store_category(conn, agent, source, category, seen, added.get(category["type"], 0))
    elif ok and not problems:  # an older collector: gone only if every part was read and it was not there
        conn.execute("update component set present = false where agent_id = %s and source = %s "
                     "and not (component_id = any(%s))", (agent["id"], source, seen))
    if ok and isinstance(report.get("objects"), list):
        store_objects(conn, agent, source, report["objects"])
    if ok and isinstance(report.get("configurations"), list):
        store_configurations(conn, agent, source, report["configurations"])
    conn.execute("insert into inventory_sync (agent_id, org_id, source, ok, components, problems) "
                 "values (%s, %s, %s, %s, %s, %s)",
                 (agent["id"], agent["org_id"], source, ok, len(seen), Jsonb(problems[:20])))
    conn.execute("delete from inventory_sync where agent_id = %s and at < now() - interval '14 days'", (agent["id"],))


def store_category(conn, agent, source, category, seen, added):
    """Record how one category was read. Only a complete, successful read can show that something is gone."""
    kind, ok = category["type"], category.get("ok") is True
    complete = ok and category.get("complete") is not False
    removed = 0
    if complete:
        removed = conn.execute("update component set present = false where agent_id = %s and source = %s and type = %s "
                               "and present and not (component_id = any(%s))",
                               (agent["id"], source, kind, seen)).rowcount
    elif ok and isinstance(category.get("gone_after_seconds"), int):  # read in turns, and a whole turn has passed
        removed = conn.execute("update component set present = false where agent_id = %s and source = %s and type = %s "
                               "and present and not (component_id = any(%s)) and last_seen < now() - "
                               "make_interval(secs => %s)", (agent["id"], source, kind, seen,
                                                             category["gone_after_seconds"])).rowcount
    found = conn.execute("select count(*) as n from component where agent_id = %s and source = %s and type = %s "
                         "and component_id = any(%s)", (agent["id"], source, kind, seen)).fetchone()["n"]
    seconds = category.get("seconds")
    conn.execute(
        "insert into resource_sync (agent_id, org_id, source, category, ok, complete, found, added, removed, seconds, "
        "requests, error, error_kind, last_success) values (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, "
        "case when %s then now() end) on conflict (agent_id, source, category) do update set ok = excluded.ok, "
        "complete = excluded.complete, found = excluded.found, added = excluded.added, removed = excluded.removed, "
        "seconds = excluded.seconds, requests = excluded.requests, error = excluded.error, "
        "error_kind = excluded.error_kind, at = now(), "
        "last_success = coalesce(excluded.last_success, resource_sync.last_success)",
        (agent["id"], agent["org_id"], source, _text(category.get("category"), 60), ok, complete, found, added, removed,
         seconds if isinstance(seconds, (int, float)) else None, _size(category.get("requests")),
         _text(category.get("error"), 500) or None, _text(category.get("error_kind"), 40) or None, ok))
    conn.execute("update resource_sync set parents_read = %s, parents_total = %s where agent_id = %s and source = %s "
                 "and category = %s", (_size(category.get("parents_read")), _size(category.get("parents_total")),
                                       agent["id"], source, _text(category.get("category"), 60)))


def store_objects(conn, agent, source, objects):
    """Replace one server's list of virtual machines and containers. Only called after a complete read."""
    conn.execute("delete from inventory_object where agent_id = %s and source = %s", (agent["id"], source))
    for item in objects[:MOST]:
        if isinstance(item, dict) and _text(item.get("name")) and _text(item.get("host")):
            conn.execute("insert into inventory_object (agent_id, org_id, source, host, name, type, object_id) "
                         "values (%s, %s, %s, %s, %s, %s, %s) on conflict do nothing",
                         (agent["id"], agent["org_id"], source, _text(item["host"]), _text(item["name"]),
                          _text(item.get("type"), 40), _text(item.get("object_id"), 200)))


def store_configurations(conn, agent, source, found):
    """Keep what each job is set to do, and note what differs from the last read."""
    key = (agent["id"], source)
    known = {r["job_id"]: r for r in conn.execute(
        "select job_id, name, config from job_config where agent_id = %s and source = %s", key).fetchall()}
    seen = []
    for item in found[:MOST]:
        job_id, config = _text(item.get("job_id"), 200) if isinstance(item, dict) else "", None
        if job_id:
            config = item.get("config")
        if not isinstance(config, dict):
            continue
        name = _text(item.get("name"))
        seen.append(job_id)
        before = known.get(job_id)
        if before and before["config"] != config:
            ours = conn.execute("select 1 from action_request where agent_id = %s and source = %s and job_id = %s and "
                                "action = 'edit' and accepted_at > now() - interval '30 minutes'", (*key, job_id)).fetchone()
            fields = {f: [before["config"].get(f), config.get(f)] for f in set(before["config"]) | set(config)
                      if before["config"].get(f) != config.get(f)}
            conn.execute("insert into job_config_change (agent_id, org_id, source, job_id, name, origin, fields) "
                         "values (%s, %s, %s, %s, %s, %s, %s)",
                         (agent["id"], agent["org_id"], source, job_id, name, "backupwrap" if ours else "unknown",
                          Jsonb(fields)))
        conn.execute("insert into job_config (agent_id, org_id, source, job_id, name, type, config) values "
                     "(%s, %s, %s, %s, %s, %s, %s) on conflict (agent_id, source, job_id) do update set "
                     "name = excluded.name, type = excluded.type, config = excluded.config, seen = now()",
                     (agent["id"], agent["org_id"], source, job_id, name, _text(item.get("type"), 80), Jsonb(config)))
    conn.execute("delete from job_config where agent_id = %s and source = %s and not job_id = any(%s)", (*key, seen))
