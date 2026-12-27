"""Direct connections: this server talks to each backup server itself, with the same connectors a site
agent uses. Every connection is read on its own schedule, so one that is slow or down delays no other.
"""

import ipaddress
import logging
import os
import socket
import time
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import urlparse

from backupwrap.common import SourceError
from backupwrap.managed import Manager

from . import db, vault
from .alerts import send_alerts
from .config import DATABASE_URL
from .incidents import evaluate
from .operations import move
from .protection import evaluate as classify_assets
from .routers.agents import claim_actions, ingest_connection
from .security import digest, new_id, secrets

POLL = max(15, int(os.environ.get("BACKUPWRAP_POLL_SECONDS", "60")))
WORKERS = max(1, int(os.environ.get("BACKUPWRAP_SYNC_WORKERS", "10")))
# The equivalent of an agent's --actions: off means no direct connection can change anything.
OPERATIONS = os.environ.get("BACKUPWRAP_DIRECT_OPERATIONS", "").lower() == "true"
# Test laboratories only. Without it a direct connection always verifies certificates.
INSECURE_TLS = os.environ.get("BACKUPWRAP_ALLOW_INSECURE_TLS", "").lower() == "true"
# When set (comma-separated CIDRs), direct connections may only go to these networks.
NETWORKS = [ipaddress.ip_network(n.strip()) for n in os.environ.get("BACKUPWRAP_ALLOWED_NETWORKS", "").split(",")
            if n.strip()]
MAX_BACKOFF = 900
AUTH_ATTEMPTS = 3  # then wait for a new credential or a test, so a service account is not locked out

log = logging.getLogger("uvicorn.error")


def _own_addresses():
    """This server and its database are never backup servers."""
    found = set()
    for host in (socket.gethostname(), urlparse(DATABASE_URL).hostname):
        try:
            found |= {info[4][0].split("%")[0] for info in socket.getaddrinfo(host, None)}
        except OSError:
            pass
    return found


def guard(address):
    """Checked on the address actually connected to, so a name cannot resolve differently after the check."""
    ip = ipaddress.ip_address(address.split("%")[0])
    ip = getattr(ip, "ipv4_mapped", None) or ip
    if ip.is_loopback or ip.is_link_local or ip.is_multicast or ip.is_unspecified or str(ip) in _own_addresses():
        raise SourceError(f"{ip} is not allowed as a backup server address", kind="unreachable")
    if NETWORKS and not any(ip in network for network in NETWORKS):
        raise SourceError(f"{ip} is outside the networks this server may connect to", kind="unreachable")


def extra():
    return {"guard": guard, "allow_insecure_tls": INSECURE_TLS}


def collector(conn, org_id):
    """The organization's own "agent": it stands for this server. No token for it exists."""
    row = conn.execute("select id from agent where org_id = %s and direct", (org_id,)).fetchone()
    if row:
        return row["id"]
    agent_id = new_id()
    conn.execute("insert into agent (id, org_id, name, token_hash, direct, last_seen, actions_allowed) "
                 "values (%s, %s, %s, %s, true, now(), %s)",
                 (agent_id, org_id, "Direct connection", digest(secrets.token_urlsafe(32)), OPERATIONS))
    return agent_id


def heartbeat():
    db.run("update agent set last_seen = now(), actions_allowed = %s where direct", OPERATIONS)
    db.run("update agent a set last_seen = now(), actions_allowed = %s and c.access_mode = 'operations' "
           "from connection c, agent d where c.data_agent_id = a.id and c.agent_id = d.id and d.direct", OPERATIONS)


class Collector:
    def __init__(self):
        self.pool = ThreadPoolExecutor(max_workers=WORKERS, thread_name_prefix="collector")
        self.state = {}  # connection id -> schedule and signed-in connector

    def due(self):
        """Hand every connection that is due to a worker. Returns at once."""
        heartbeat()
        rows = db.all_rows(
            "select c.id, c.org_id, c.data_agent_id, c.name, c.vendor, c.host, c.port, c.path, c.auth_method, "
            "c.access_mode, c.verify_tls, c.paused, c.adopted, c.revision, c.test_requested is not null as test, "
            "c.sync_requested is not null as sync, c.agent_id, "
            "(select updated_at from connection_credential k where k.connection_id = c.id) as credential_at, "
            "exists (select 1 from action_request r where r.agent_id = c.data_agent_id and r.source = c.vendor "
            "and r.status = 'queued') as queued from connection c join agent a on a.id = c.agent_id where a.direct")
        now = time.monotonic()
        for row in rows:
            entry = self.state.setdefault(row["id"], {"next": 0, "failures": 0, "auth": 0, "mark": None, "busy": False,
                                                      "manager": None})
            mark = (row["revision"], row["credential_at"])
            if mark != entry["mark"]:  # changed address, mode or credential: start afresh
                entry.update(mark=mark, next=0, failures=0, auth=0, manager=None)
            asked = row["test"] or row["sync"]
            if entry["busy"] or (row["paused"] and not row["test"]):
                continue
            if not (asked or row["queued"]) and (now < entry["next"] or entry["auth"] >= AUTH_ATTEMPTS):
                continue
            entry["busy"] = True
            self.pool.submit(self.sync, row, entry)
        for gone in set(self.state) - {r["id"] for r in rows}:
            del self.state[gone]

    def sync(self, row, entry):
        try:
            ok, kind = self.read(row, entry)
        except Exception:  # one connection must never stop the others
            log.exception("direct sync failed for connection %s", row["id"])
            ok, kind = False, "error"
        entry["failures"] = 0 if ok else entry["failures"] + 1
        entry["auth"] = entry["auth"] + 1 if kind == "auth" else 0
        delay = POLL if ok else MAX_BACKOFF if kind == "auth" else min(POLL * 2 ** entry["failures"], MAX_BACKOFF)
        entry["next"] = time.monotonic() + delay
        entry["busy"] = False

    def read(self, row, entry):
        org, key = row["org_id"], row["id"]
        db.run("update connection set sync_requested = null where id = %s", key)
        if not entry["manager"]:
            entry["manager"] = Manager(vault.Store(key, extra()), OPERATIONS)
        manager = entry["manager"]
        manager.update([row])
        if row["queued"] and not row["paused"]:
            self.operate(row, manager)
        report = manager.reports()[0]
        changes = ingest_connection({"id": row["agent_id"], "org_id": org}, OPERATIONS, report)
        send_alerts(org, row["name"], changes)
        classify_assets(org)
        evaluate(org)
        status = report.get("status")
        if status is None:  # no usable credential: nothing was contacted
            return report.get("credential") == "present", None
        return status.get("ok") is True, status.get("error_kind")

    def operate(self, row, manager):
        for request in claim_actions(row["org_id"], "agent_id = %s and source = %s",
                                     (row["data_agent_id"], row["vendor"]), "Sending to the backup server."):
            run_id = None
            try:
                if not OPERATIONS:
                    raise SourceError("operations are turned off on this server")
                detail, run_id = manager.act(row["id"], request["job_id"], request["action"])
                ok = True
            except SourceError as err:
                detail, ok = str(err), False
            except Exception as err:
                detail, ok = f"unexpected error: {type(err).__name__}", False
            with db.transaction() as conn:
                if move(conn, "id = %s and status = 'dispatched'", (request["id"],),
                        "accepted" if ok else "failed", detail[:500]) and ok and run_id:
                    conn.execute("update action_request set run_id = %s where id = %s", (str(run_id)[:100], request["id"]))

    def stop(self):
        self.pool.shutdown(wait=False, cancel_futures=True)
