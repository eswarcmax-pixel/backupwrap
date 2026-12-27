"""Integrations: add, test, pause and remove backup server connections.

A direct connection's credential is sent once, encrypted at rest and never returned. A site agent's
credential is entered on the agent and never reaches this server.
"""

import secrets
import ssl
from datetime import datetime, timedelta, timezone
from fnmatch import fnmatch
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field, SecretStr

from backupwrap.common import SourceError
from backupwrap.diagnostics import explain
from backupwrap.managed import build, origin, preflight

from .. import db, direct, vault
from ..config import PLATFORM_ADMINS
from ..audit import audit
from ..connections import METHODS, certificate_status, check_destination, for_agent, health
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


ACTIONS = ("start", "stop", "retry", "enable", "disable", "full", "suspend", "resume", "clone")


def capabilities(c, server):
    """What the connector reported, adjusted for this connection's operating mode."""
    found = dict(server["capabilities"]) if server else {}
    if c.get("access_mode") == "monitor":
        for key in ACTIONS:
            if found.get(key, {}).get("status") == "available":
                found[key] = {"status": "configuration", "reason": "The connection is read-only."}
    return found


def listing(org_id):
    """Managed connections and servers still configured in an agent's file, each with its health."""
    now = datetime.now(timezone.utc)
    agents = {a["id"]: a for a in db.all_rows(
        "select a.id, a.name, a.parent_id, a.direct, a.actions_allowed, a.last_seen, s.name as site, a.site_id from agent a "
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
        state, why = health({**c, "direct": reader["direct"]}, server, online(reader))
        if c.get("adopted") and state == "needs_credentials":
            why += " Until then it is still read from the agent's config file."
        return {"health": state, "why": why, "api_version": server and server["api_version"],
                "last_success": server and server["last_success"], "capabilities": capabilities(c, server), "direct": reader["direct"],
                "problems": server["problems"] if server else [],
                "diagnosis": explain(server["error_kind"]) if server and not server["ok"] else None,
                "certificate": certificate_status(c, server), "last_attempt": server and server["last_attempt"],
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


def advised(steps):
    """Each failed check with its category and what to look at."""
    return [{**s, **explain(s["kind"])} if s["status"] == "fail" else s for s in steps]


def is_platform_admin(t):
    """Who may decide what this server connects to. Owning an organization is not enough."""
    if t["kind"] != "user":
        return False
    email = t["user"]["email"].lower()
    return bool(t["user"].get("platform_admin")) or any(fnmatch(email, pattern) for pattern in PLATFORM_ADMINS)


def platform(t=Depends(admin)):
    if not is_platform_admin(t):
        audit(t["org_id"], t["user"]["email"], "connection.denied", "", "denied", "not a platform administrator")
        raise HTTPException(403, "Only a platform administrator can decide what this server connects to.")
    return t


@router.get("/connections")
def connections(t=Depends(tenant)):
    org = t["org_id"]
    return {
        "connections": listing(org),
        "agents": db.all_rows("select a.id, a.name, a.site_id, coalesce(a.last_seen > now() - interval '3 minutes', false) "
                              "as online from agent a where a.org_id = %s and a.parent_id is null and not a.direct "
                              "order by a.name", org),
        "platform_admin": is_platform_admin(t),
        "direct": {"available": vault.enabled() and bool(direct.guard.networks), "operations": direct.OPERATIONS, "insecure_tls": direct.INSECURE_TLS},
        "sites": db.all_rows("select id, name from site where org_id = %s order by name", org),
    }


@router.get("/connections/{connection_id}")
def connection(connection_id: str, t=Depends(tenant)):
    found = next((c for c in listing(t["org_id"]) if c["id"] == connection_id), None)
    if not found:
        raise HTTPException(404, "Connection not found.")
    attributes = db.one("select environment, tags from resource_attribute where org_id = %s and resource_type = 'server' "
                        "and resource_id = %s", t["org_id"], f"{found['data_agent_id']}:{found['vendor']}")
    if found.get("test_result"):
        found["test_result"] = advised(found["test_result"])
    return {**found, **(attributes or {"environment": "", "tags": []}), "history": db.all_rows("select at, ok, detail from sync_log where connection_id = %s "
                                            "order by at desc, id desc limit 50", connection_id)}


class Credential(BaseModel):
    username: str = Field(default="", max_length=200)
    secret: SecretStr = Field(min_length=1, max_length=8000)
    refresh: SecretStr = Field(default=SecretStr(""), max_length=8000)
    ca_pem: str = Field(default="", max_length=30000)


class Connection(BaseModel):
    vendor: Literal["veeam", "commvault"]
    name: str = Field(min_length=1, max_length=60)
    host: str = Field(min_length=1, max_length=253)
    port: int = Field(ge=1, le=65535)
    path: str = Field(default="", max_length=120)
    agent_id: str = Field(default="", max_length=64)  # empty: this server connects directly
    site: str = Field(default="", max_length=80)
    auth_method: str = Field(max_length=20)
    access_mode: Literal["monitor", "operations"] = "monitor"
    allow_configuration: bool = False
    allow_infrastructure: bool = False
    allow_recovery: bool = False
    allow_failover: bool = False  # only meaningful with operations
    verify_tls: bool = True
    adopt: bool = False  # take over a server already configured in this agent's file
    console_url: str = Field(default="", max_length=300)
    environment: str = Field(default="", max_length=40)
    tags: list[str] = Field(default=[], max_length=20)
    credential: Credential | None = None  # direct connections only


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
    body.console_url = body.console_url.strip()
    if body.console_url and not body.console_url.lower().startswith("https://"):
        raise HTTPException(400, "The console address starts with https://.")


def direct_allowed(body):
    if not vault.enabled():
        raise HTTPException(409, "This server has no credential key, so it cannot store vendor credentials. "
                                 "See DEPLOYMENT.md.")
    refused = direct.refusal(body.host, body.port)
    if refused:
        raise HTTPException(409, refused)
    if not body.verify_tls and not direct.INSECURE_TLS:
        raise HTTPException(400, "Direct connections verify certificates. Add the authority's certificate instead.")


def credential_entry(body, vendor_method, at):
    """Check what was typed and shape it like the agent's stored entry."""
    given = body
    if vendor_method != "token" and not given.username.strip():
        raise HTTPException(400, "Enter the user name or client id.")
    pem = given.ca_pem.strip()
    if pem:
        if "PRIVATE KEY" in pem:
            raise HTTPException(400, "Paste only the certificate of the authority, never a private key.")
        try:
            ssl.create_default_context().load_verify_locations(cadata=pem)
        except (ssl.SSLError, ValueError):
            raise HTTPException(400, "That is not a PEM certificate.") from None
    secret = {"secret": given.secret.get_secret_value()}
    if vendor_method == "token":
        secret["refresh"] = given.refresh.get_secret_value()
    return {"origin": at, "method": vendor_method, "username": given.username.strip(), "ca_data": pem or None,
            "secrets": secret}


class Nothing:
    """A store for a connection that is not saved: nothing is kept."""

    def put(self, key, entry):
        pass


@router.post("/connections/validate")
def validate(body: Connection, t=Depends(platform)):
    """Run the checks on a direct connection before saving it. Read only, and nothing is stored."""
    validated(body)
    direct_allowed(body)
    if not body.credential:
        raise HTTPException(400, "Enter the credential to check.")
    limit(f"validate:{t['org_id']}", 20, 300)
    draft = {"id": "draft", "vendor": body.vendor, "host": body.host, "port": body.port, "path": body.path,
             "auth_method": body.auth_method, "access_mode": "monitor", "verify_tls": body.verify_tls}
    entry = credential_entry(body.credential, body.auth_method, origin(draft))
    if body.auth_method == "token":
        entry["secrets"]["refresh"] = ""  # renewing would retire the pair before it is saved
    audit(t["org_id"], t["user"]["email"], "connection.validate", body.name, detail=f"{body.host}:{body.port}")
    try:
        steps = preflight(draft, {**entry, **direct.extra()}, False, Nothing(), "draft")
    except SourceError as err:
        raise HTTPException(400, str(err)) from None
    failed = next((x for x in steps if x["status"] == "fail"), None)
    audit(t["org_id"], t["user"]["email"], "connection.validated", body.name, "denied" if failed else "ok",
          f"{body.host}:{body.port}: " + (f"{failed['step']} failed" if failed else "all checks passed"))
    detected = None
    if not failed:  # what the connector can do, in the operating mode asked for; nothing more is contacted
        source = build(draft, {**entry, **direct.extra()}, False, Nothing(), "draft")
        detected = capabilities({"access_mode": body.access_mode}, {"capabilities": source.capabilities()})
    return {"steps": advised(steps), "ok": not failed, "capabilities": detected}


def server_attributes(conn, org_id, data_agent, vendor, body):
    tags = sorted({x.strip()[:40] for x in body.tags if x.strip()})
    conn.execute("insert into resource_attribute values (%s, 'server', %s, %s, %s) on conflict (org_id, resource_type, "
                 "resource_id) do update set environment = excluded.environment, tags = excluded.tags",
                 (org_id, f"{data_agent}:{vendor}", body.environment.strip(), tags))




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
def add(body: Connection, t=Depends(platform)):
    org = t["org_id"]
    validated(body)
    taken(org, body.name)
    if body.agent_id:
        agent = db.one("select * from agent where id = %s and org_id = %s and parent_id is null and not direct",
                       body.agent_id, org)
        if not agent:
            raise HTTPException(404, "Site agent not found.")
        if body.credential:
            raise HTTPException(400, "A site agent's credential is entered on the agent, not here.")
    else:
        direct_allowed(body)
        if not body.credential:
            raise HTTPException(400, "Enter the credential.")
        if body.adopt:
            raise HTTPException(400, "A server in an agent's file can only be taken over by that agent.")
    if body.adopt and db.one("select 1 from connection where data_agent_id = %s and vendor = %s", agent["id"], body.vendor):
        raise HTTPException(409, "That server is already managed here.")
    if not body.agent_id:
        credential_entry(body.credential, body.auth_method, origin(body.model_dump()))
    connection_id = new_id()
    with db.transaction() as conn:
        site = site_id(conn, org, body.site)
        reader = body.agent_id or direct.collector(conn, org)
        data_agent = reader
        if not body.adopt:
            data_agent = new_id()
            conn.execute("insert into agent (id, org_id, name, token_hash, parent_id, site_id) "
                         "values (%s, %s, %s, %s, %s, %s)",  # its token is never given out, so nothing can sign in as it
                         (data_agent, org, body.name, digest(secrets.token_urlsafe(32)), reader, site))
        conn.execute("insert into connection (id, org_id, agent_id, data_agent_id, vendor, name, host, port, path, "
                     "auth_method, access_mode, verify_tls, adopted, console_url, allow_configuration, allow_infrastructure, allow_recovery, allow_failover) values (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)",
                     (connection_id, org, reader, data_agent, body.vendor, body.name, body.host, body.port,
                      body.path, body.auth_method, body.access_mode, body.verify_tls, body.adopt, body.console_url,
                      body.allow_configuration and body.access_mode == "operations",
               body.allow_infrastructure and body.access_mode == "operations",
               body.allow_recovery and body.access_mode == "operations",
               body.allow_failover and body.access_mode == "operations"))
        server_attributes(conn, org, data_agent, body.vendor, body)
    if not body.agent_id:  # after the connection exists, which the credential row refers to
        entry = credential_entry(body.credential, body.auth_method, origin(body.model_dump()))
        vault.Store(connection_id, {}).put(connection_id, entry)
        db.run("update connection set credential = 'present' where id = %s", connection_id)
    audit(org, t["user"]["email"], "connection.add", body.name,
          detail=f"{body.vendor} {body.host}:{body.port}, {body.access_mode}, TLS check {'on' if body.verify_tls else 'OFF'}", resource=connection_id)
    return {"id": connection_id}


def own(org_id, connection_id):
    row = db.one("select * from connection where id = %s and org_id = %s", connection_id, org_id)
    if not row:
        raise HTTPException(404, "Connection not found.")
    return row


@router.put("/connections/{connection_id}")
def edit(connection_id: str, body: Connection, t=Depends(platform)):
    org = t["org_id"]
    row = own(org, connection_id)
    validated(body)
    taken(org, body.name, connection_id)
    is_direct = db.one("select direct from agent where id = %s", row["agent_id"])["direct"]
    if body.vendor != row["vendor"] or body.agent_id != ("" if is_direct else row["agent_id"]):
        raise HTTPException(400, "Vendor and agent cannot change. Add a new connection instead.")
    if body.credential:
        raise HTTPException(400, "Change the credential separately.")
    if is_direct:
        direct_allowed(body)
    with db.transaction() as conn:
        conn.execute("update connection set name = %s, host = %s, port = %s, path = %s, auth_method = %s, "
                     "access_mode = %s, verify_tls = %s, console_url = %s, allow_configuration = %s, allow_infrastructure = %s, allow_recovery = %s, allow_failover = %s, revision = revision + 1, test_result = null "
                     "where id = %s", (body.name, body.host, body.port, body.path, body.auth_method, body.access_mode,
                                       body.verify_tls, body.console_url,
                                       body.allow_configuration and body.access_mode == "operations",
           body.allow_infrastructure and body.access_mode == "operations",
           body.allow_recovery and body.access_mode == "operations",
           body.allow_failover and body.access_mode == "operations", connection_id))
        server_attributes(conn, org, row["data_agent_id"], row["vendor"], body)
        if not row["adopted"]:
            conn.execute("update agent set name = %s, site_id = %s where id = %s",
                         (body.name, site_id(conn, org, body.site), row["data_agent_id"]))
    audit(org, t["user"]["email"], "connection.edit", body.name,
          detail=f"{body.host}:{body.port}, {body.access_mode}, TLS check {'on' if body.verify_tls else 'OFF'}", resource=connection_id)
    return {"ok": True}


def direct_own(org_id, connection_id):
    row = own(org_id, connection_id)
    if not db.one("select direct from agent where id = %s", row["agent_id"])["direct"]:
        raise HTTPException(409, "This connection is read by a site agent.")
    return row


@router.put("/connections/{connection_id}/credential")
def rotate(connection_id: str, body: Credential, t=Depends(platform)):
    """Replace the stored credential. The old one is overwritten and cannot be read back."""
    row = direct_own(t["org_id"], connection_id)
    if not vault.enabled():
        raise HTTPException(409, "This server has no credential key.")
    limit(f"credential:{connection_id}", 10, 300)
    entry = credential_entry(body, row["auth_method"], origin(row))
    if not body.ca_pem.strip():  # keep the certificate already on file
        kept = db.one("select ca_pem from connection_credential where connection_id = %s", connection_id)
        entry["ca_data"] = (kept and kept["ca_pem"]) or None
    vault.Store(connection_id, {}).put(connection_id, entry)
    db.run("update connection set credential = 'present', revision = revision + 1, test_requested = now(), "
           "test_result = null where id = %s", connection_id)
    audit(t["org_id"], t["user"]["email"], "connection.credential", row["name"], detail="replaced", resource=connection_id)
    return {"ok": True}


@router.post("/connections/{connection_id}/sync")
def synchronize(connection_id: str, t=Depends(admin)):
    row = direct_own(t["org_id"], connection_id)
    limit(f"sync:{connection_id}", 12, 300)
    db.run("update connection set sync_requested = now() where id = %s", connection_id)
    audit(t["org_id"], t["user"]["email"], "connection.sync", row["name"], resource=connection_id)
    return {"ok": True}


@router.post("/connections/{connection_id}/test")
def test(connection_id: str, t=Depends(admin)):
    """The agent runs the checks on its next contact."""
    row = own(t["org_id"], connection_id)
    limit(f"test:{connection_id}", 12, 300)
    db.run("update connection set test_requested = now(), test_result = null where id = %s", connection_id)
    audit(t["org_id"], t["user"]["email"], "connection.test", row["name"], resource=connection_id)
    return {"ok": True}


@router.post("/connections/{connection_id}/reconnect")
def reconnect(connection_id: str, t=Depends(admin)):
    """Sign in again from scratch and run the checks."""
    row = own(t["org_id"], connection_id)
    db.run("update connection set revision = revision + 1, paused = false, test_requested = now(), test_result = null "
           "where id = %s", connection_id)
    audit(t["org_id"], t["user"]["email"], "connection.reconnect", row["name"], resource=connection_id)
    return {"ok": True}


class Pause(BaseModel):
    paused: bool


@router.post("/connections/{connection_id}/pause")
def pause(connection_id: str, body: Pause, t=Depends(admin)):
    row = own(t["org_id"], connection_id)
    db.run("update connection set paused = %s where id = %s", body.paused, connection_id)
    audit(t["org_id"], t["user"]["email"], "connection.pause" if body.paused else "connection.resume", row["name"], resource=connection_id)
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
    audit(org, t["user"]["email"], "connection.disconnect", row["name"], resource=row["id"])
