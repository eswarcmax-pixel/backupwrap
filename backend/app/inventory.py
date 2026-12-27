"""Store what the agent read about infrastructure and capacity."""

from psycopg.types.json import Jsonb

STATUSES = ("online", "offline", "degraded", "maintenance", "unknown")
TYPES = ("server", "proxy", "repository", "scaleout", "protectiongroup", "client")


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
    seen = []
    for item in items[:10000] if ok else []:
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
        links = [{"to": _text(link.get("to")), "kind": _text(link.get("kind"), 40)}
                 for link in (item.get("links") or [])[:50] if isinstance(link, dict)]
        vendor = capacity.get("vendor") if isinstance(capacity.get("vendor"), dict) else None
        before = conn.execute("select status from component where agent_id = %s and source = %s and component_id = %s",
                              key).fetchone()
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
    # Something is only gone if every part was read successfully and it was not there.
    if ok and not problems:
        conn.execute("update component set present = false where agent_id = %s and source = %s "
                     "and not (component_id = any(%s))", (agent["id"], source, seen))
    conn.execute("insert into inventory_sync (agent_id, org_id, source, ok, components, problems) "
                 "values (%s, %s, %s, %s, %s, %s)",
                 (agent["id"], agent["org_id"], source, ok, len(seen), Jsonb(problems[:20])))
    conn.execute("delete from inventory_sync where agent_id = %s and at < now() - interval '14 days'", (agent["id"],))
