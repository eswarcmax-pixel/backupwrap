"""Integrations: add, test, pause and remove backup server connections. Secrets are entered on the agent."""

import secrets
from datetime import datetime, timedelta, timezone
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field

from .. import db
from ..audit import audit
from ..connections import METHODS, check_destination, for_agent, health
from ..deps import admin, tenant
from ..iam import access, approvals
from ..security import digest, limit, new_id

router = APIRouter(prefix="/api")
STALE_MINUTES = 15


@router.post("/agent/connections")
def agent_connections(request: Request):
    """For the agent's `credential` command."""
    token = request.headers.get("authorization", "").removeprefix("Bearer ")
    agent = token and db.one("select id from agent where token_hash = %s", digest(token))
    if not agent:
        raise HTTPException(401, "unauthorized")
    return {"connections": for_agent(agent["id"])}


def listing(org_id):
    """Managed connections and servers still configured in an agent's file, each with its health."""
    now = datetime.now(timezone.utc)
    agents = {a["id"]: a for a in db.all_rows(
        "select a.id, a.name, a.parent_id, a.actions_allowed, a.last_seen, s.name as site, a.site_id from agent a "
        "left join site s on s.id = a.site_id where a.org_id = %s", org_id)}
    online = lambda a: bool(a["last_seen"]) and now - a["last_seen"] < timedelta(minutes=3)
    servers = {(s["agent_id"], s["source"]): s for s in db.all_rows(
        "select *, last_success is null or last_success < now() - make_interval(mins => %s) as stale from server "
        "where org_id = %s", STALE_MINUTES, org_id)}
    problems = {(r["agent_id"], r["source"]): r["problems"] for r in db.all_rows(
        "select distinct on (agent_id, source) agent_id, source, problems from inventory_sync where org_id = %s "
        "order by agent_id, source, at desc", org_id)}
    counts = {}
    for table, column in (("job", "jobs"), ("component", "components"), ("asset", "workloads")):
        for r in db.all_rows(f"select agent_id, source, count(*) as n from {table} where org_id = %s "
                             f"{'' if table == 'job' else 'and present '}group by 1, 2", org_id):
            counts.setdefault((r["agent_id"], r["source"]), {})[column] = r["n"]
    repositories = {(r["agent_id"], r["source"]): r["n"] for r in db.all_rows(
        "select agent_id, source, count(*) as n from component where org_id = %s and present "
        "and total_bytes is not null group by 1, 2", org_id)}

    def describe(key, c, reader, server):
        server = server and {**server, "problems": problems.get(key, [])}
        state, why = health(c, server, online(reader))
        if c.get("adopted") and state == "needs_credentials":
            why += " Until then it is still read from the agent's config file."
        return {"health": state, "why": why, "api_version": server and server["api_version"],
                "last_success": server and server["last_success"], "capabilities": server["capabilities"] if server else {},
                "problems": server["problems"] if server else [],
                "counts": {"jobs": 0, "workloads": 0, "components": 0, **counts.get(key, {}),
                           "storage": repositories.get(key, 0)},
                "site": reader["site"], "agent": reader["name"], "actions_allowed": reader["actions_allowed"]}

    found, managed = [], set()
    for c in db.all_rows("select * from connection where org_id = %s order by lower(name)", org_id):
        key = (c["data_agent_id"], c["vendor"])
        managed.add(key)
        reader, data = agents[c["agent_id"]], agents[c["data_agent_id"]]
        c.pop("org_id")
        entry = {**c, **describe(key, c, reader, servers.get(key)), "managed": True}
        entry.update(site=data["site"], site_id=data["site_id"],
                     actions_allowed=reader["actions_allowed"] and c["access_mode"] == "operations")
        found.append(entry)
    for key, server in servers.items():
        if key in managed or key[0] not in agents:
            continue
        reader = agents[key[0]]
        c = {"paused": False, "credential": "present"}
        found.append({"id": None, "managed": False, "vendor": key[1], "name": f"{key[1].title()} at {reader['name']}",
                      "agent_id": key[0], "simulator": server["simulator"],
                      **describe(key, c, reader, server)})
    return found


@router.get("/connections")
def connections(t=Depends(tenant)):
    org = t["org_id"]
    return {
        "connections": listing(org),
        "agents": db.all_rows("select a.id, a.name, a.site_id, coalesce(a.last_seen > now() - interval '3 minutes', false) "
                              "as online from agent a where a.org_id = %s and a.parent_id is null order by a.name", org),
        "sites": db.all_rows("select id, name from site where org_id = %s order by name", org),
    }


@router.get("/connections/{connection_id}")
def connection(connection_id: str, t=Depends(tenant)):
    found = next((c for c in listing(t["org_id"]) if c["id"] == connection_id), None)
    if not found:
        raise HTTPException(404, "Connection not found.")
    return {**found, "history": db.all_rows("select at, ok, detail from sync_log where connection_id = %s "
                                            "order by at desc, id desc limit 50", connection_id)}


class Connection(BaseModel):
    vendor: Literal["veeam", "commvault"]
    name: str = Field(min_length=1, max_length=60)
    host: str = Field(min_length=1, max_length=253)
    port: int = Field(ge=1, le=65535)
    path: str = Field(default="", max_length=120)
    agent_id: str = Field(max_length=64)
    site: str = Field(default="", max_length=80)
    auth_method: str = Field(max_length=20)
    access_mode: Literal["monitor", "operations"] = "monitor"
    verify_tls: bool = True
    adopt: bool = False  # take over a server already configured in this agent's file


def validated(body):
    body.host, body.path, body.name = body.host.strip(), body.path.strip().rstrip("/"), body.name.strip()
    if body.auth_method not in METHODS[body.vendor]:
        raise HTTPException(400, "That sign-in method is not available for this vendor.")
    try:
        check_destination(body.host, body.path)
    except ValueError as err:
        raise HTTPException(400, str(err)) from None
    if not body.name:
        raise HTTPException(400, "Give the connection a name.")


def site_id(conn, org_id, name):
    name = name.strip()
    if not name:
        return None
    return conn.execute("insert into site (id, org_id, name) values (%s, %s, %s) on conflict (org_id, name) "
                        "do update set name = excluded.name returning id", (new_id(), org_id, name)).fetchone()["id"]


def taken(org_id, name, connection_id=""):
    if db.one("select 1 from connection where org_id = %s and lower(name) = lower(%s) and id <> %s",
              org_id, name, connection_id):
        raise HTTPException(409, "A connection with that name already exists.")


@router.post("/connections")
def add(body: Connection, t=Depends(admin)):
    org = t["org_id"]
    validated(body)
    taken(org, body.name)
    agent = db.one("select * from agent where id = %s and org_id = %s and parent_id is null", body.agent_id, org)
    if not agent:
        raise HTTPException(404, "Site agent not found.")
    if body.adopt and db.one("select 1 from connection where data_agent_id = %s and vendor = %s", agent["id"], body.vendor):
        raise HTTPException(409, "That server is already managed here.")
    connection_id = new_id()
    with db.transaction() as conn:
        site = site_id(conn, org, body.site)
        data_agent = agent["id"]
        if not body.adopt:
            data_agent = new_id()
            conn.execute("insert into agent (id, org_id, name, token_hash, parent_id, site_id) "
                         "values (%s, %s, %s, %s, %s, %s)",  # its token is never given out, so nothing can sign in as it
                         (data_agent, org, body.name, digest(secrets.token_urlsafe(32)), agent["id"], site))
        conn.execute("insert into connection (id, org_id, agent_id, data_agent_id, vendor, name, host, port, path, "
                     "auth_method, access_mode, verify_tls, adopted) values (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)",
                     (connection_id, org, agent["id"], data_agent, body.vendor, body.name, body.host, body.port,
                      body.path, body.auth_method, body.access_mode, body.verify_tls, body.adopt))
    audit(org, t["user"]["email"], "connection.add", body.name,
          detail=f"{body.vendor} {body.host}:{body.port}, {body.access_mode}, TLS check {'on' if body.verify_tls else 'OFF'}")
    return {"id": connection_id}


def own(org_id, connection_id):
    row = db.one("select * from connection where id = %s and org_id = %s", connection_id, org_id)
    if not row:
        raise HTTPException(404, "Connection not found.")
    return row


@router.put("/connections/{connection_id}")
def edit(connection_id: str, body: Connection, t=Depends(admin)):
    org = t["org_id"]
    row = own(org, connection_id)
    validated(body)
    taken(org, body.name, connection_id)
    if body.vendor != row["vendor"] or body.agent_id != row["agent_id"]:
        raise HTTPException(400, "Vendor and agent cannot change. Add a new connection instead.")
    with db.transaction() as conn:
        conn.execute("update connection set name = %s, host = %s, port = %s, path = %s, auth_method = %s, "
                     "access_mode = %s, verify_tls = %s, revision = revision + 1, test_result = null where id = %s",
                     (body.name, body.host, body.port, body.path, body.auth_method, body.access_mode,
                      body.verify_tls, connection_id))
        if not row["adopted"]:
            conn.execute("update agent set name = %s, site_id = %s where id = %s",
                         (body.name, site_id(conn, org, body.site), row["data_agent_id"]))
    audit(org, t["user"]["email"], "connection.edit", body.name,
          detail=f"{body.host}:{body.port}, {body.access_mode}, TLS check {'on' if body.verify_tls else 'OFF'}")
    return {"ok": True}


@router.post("/connections/{connection_id}/test")
def test(connection_id: str, t=Depends(admin)):
    """The agent runs the checks on its next contact."""
    row = own(t["org_id"], connection_id)
    limit(f"test:{connection_id}", 12, 300)
    db.run("update connection set test_requested = now(), test_result = null where id = %s", connection_id)
    audit(t["org_id"], t["user"]["email"], "connection.test", row["name"])
    return {"ok": True}


@router.post("/connections/{connection_id}/reconnect")
def reconnect(connection_id: str, t=Depends(admin)):
    """Sign in again from scratch and run the checks."""
    row = own(t["org_id"], connection_id)
    db.run("update connection set revision = revision + 1, paused = false, test_requested = now(), test_result = null "
           "where id = %s", connection_id)
    audit(t["org_id"], t["user"]["email"], "connection.reconnect", row["name"])
    return {"ok": True}


class Pause(BaseModel):
    paused: bool


@router.post("/connections/{connection_id}/pause")
def pause(connection_id: str, body: Pause, t=Depends(admin)):
    row = own(t["org_id"], connection_id)
    db.run("update connection set paused = %s where id = %s", body.paused, connection_id)
    audit(t["org_id"], t["user"]["email"], "connection.pause" if body.paused else "connection.resume", row["name"])
    return {"ok": True}


@router.delete("/connections/{connection_id}")
def disconnect(connection_id: str, t=Depends(admin)):
    """Removes BackupWrap's own copy only. Nothing is ever sent to the backup server."""
    org = t["org_id"]
    row = own(org, connection_id)
    resource = access.resource_for(org, row["data_agent_id"], row["vendor"])
    approvals.authorize(t, "connections.delete", resource, "disconnect",
                        {"server": f"{row['data_agent_id']}:{row['vendor']}", "connection_id": connection_id,
                         "revision": row["revision"]}, f"Disconnect {row['name']}")
    remove_connection(t, row)
    return {"ok": True}


@approvals.handler("disconnect")
def approved_disconnect(t, payload):
    row = own(t["org_id"], payload["connection_id"])
    if row["revision"] != payload["revision"]:
        raise HTTPException(409, "The connection changed after the request was made. Ask again.")
    decision = t["principal"].decide("connections.delete",
                                     access.resource_for(t["org_id"], row["data_agent_id"], row["vendor"]))
    if not decision["allowed"]:
        raise HTTPException(403, decision["reason"])
    remove_connection(t, row)
    return f"{row['name']} disconnected."


def remove_connection(t, row):
    org, connection_id = t["org_id"], row["id"]
    with db.unscoped(), db.transaction() as conn:
        if row["adopted"]:
            for table in ("job", "execution", "server", "component", "asset", "discovery"):
                conn.execute(f"delete from {table} where agent_id = %s and source = %s",
                             (row["data_agent_id"], row["vendor"]))
            conn.execute("delete from connection where id = %s", (connection_id,))
        else:
            conn.execute("delete from agent where id = %s", (row["data_agent_id"],))
        conn.execute("update action_request set status = 'expired' where agent_id = %s and source = %s and "
                     "status in ('requested', 'authorized', 'queued')", (row["data_agent_id"], row["vendor"]))
    audit(org, t["user"]["email"], "connection.disconnect", row["name"])
