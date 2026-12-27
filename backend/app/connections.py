"""What a site agent is told about its connections, and what it reports back."""

import ipaddress
import re
from datetime import datetime, timezone

from psycopg.types.json import Jsonb

from . import db

METHODS = {"veeam": ("password", "client"), "commvault": ("password", "token")}
CREDENTIAL_STATES = ("present", "missing", "destination_changed", "method_changed", "insecure_tls_not_allowed")
HOST = re.compile(r"^(?=.{1,253}$)[A-Za-z0-9_]([A-Za-z0-9_-]{0,62})(\.[A-Za-z0-9_-]{1,63})*\.?$")
PATH = re.compile(r"^(/[A-Za-z0-9_-][A-Za-z0-9_.-]*)*$")


def check_destination(host, path):
    """Names and ordinary addresses only: never this machine, link-local (cloud metadata) or multicast.
    The agent checks again against what the name resolves to."""
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        if not HOST.match(host) or host.rstrip(".").lower() == "localhost" or host.replace(".", "").isdigit():
            raise ValueError("Enter a host name or IP address, without https:// or a path.") from None
    else:
        if ip.is_loopback or ip.is_link_local or ip.is_multicast or ip.is_unspecified:
            raise ValueError("That address cannot be a backup server.")
    if not PATH.match(path):
        raise ValueError("The API path looks like /commandcenter/api, or is empty.")


def for_agent(agent_id):
    rows = db.all_rows("select id, name, vendor, host, port, path, auth_method, access_mode, allow_configuration, allow_infrastructure, allow_recovery, allow_failover, verify_tls, paused, "
                       "adopted, revision, test_requested is not null as test from connection where agent_id = %s "
                       "order by created_at", agent_id)
    return rows


def health(c, server, agent_online):
    """(state, why) for one connection, from what was last reported."""
    if c["paused"]:
        return "paused", "Synchronization is paused."
    direct = c.get("direct")
    if not agent_online:
        return "offline", ("The server's collector has not run for over 3 minutes." if direct
                           else "The site agent has not been in contact for over 3 minutes.")
    if c["credential"] != "present":
        return "needs_credentials", {
            "missing": "No credential is stored." if direct else "No credential has been entered on the site agent.",
            "destination_changed": "The address changed. Enter the credential again.",
            "method_changed": "The sign-in method changed. Enter the credential again.",
            "insecure_tls_not_allowed": "Certificate checking is off here but was not allowed on the agent.",
        }.get(c["credential"], "")
    if not server:
        return "waiting", "Waiting for the first synchronization."
    if not server["ok"]:
        state = {"auth": "auth_failed", "permission": "permission_restricted", "tls": "tls_failed",
                 "tls_expired": "tls_failed", "unsupported": "unsupported_api", "unreachable": "offline",
                 "dns": "offline", "port": "offline"}.get(server["error_kind"], "sync_failed")
        return state, server["error"] or ""
    if server["stale"]:
        return "sync_failed", "No successful synchronization for over 15 minutes."
    problems = server.get("problems") or []
    if any(p.get("kind") == "permission" for p in problems):
        return "permission_restricted", "Some parts may not be read with this account."
    if problems:
        return "degraded", "Some parts could not be read."
    return "connected", ""


def certificate_status(c, server):
    """The certificate last seen, and whether it needs attention."""
    if not c.get("verify_tls", True):  # a server set in an agent's file carries no setting here
        return {"status": "not_verified"}
    if not server or not server.get("certificate"):
        return {"status": "unknown"}
    found = server["certificate"]
    try:
        days = (datetime.fromisoformat(found["expires"]) - datetime.now(timezone.utc)).days
    except (KeyError, TypeError, ValueError):
        return {"status": "unknown"}
    return {**found, "days_left": days, "status": "expired" if days < 0 else "expiring" if days <= 30 else "valid"}


def log_sync(connection_id, ok, detail):
    """One entry when the outcome changes, and at least one every 15 minutes."""
    last = db.one("select ok, detail, at > now() - interval '15 minutes' as recent from sync_log "
                  "where connection_id = %s order by at desc, id desc limit 1", connection_id)
    if last and last["recent"] and last["ok"] == ok and last["detail"] == detail:
        return
    db.run("insert into sync_log (connection_id, ok, detail) values (%s, %s, %s)", connection_id, ok, detail)
    db.run("delete from sync_log where connection_id = %s and id not in (select id from sync_log "
           "where connection_id = %s order by at desc, id desc limit 100)", connection_id, connection_id)


def store_test(connection_id, steps):
    clean = [{k: (str(s.get(k))[:300] if s.get(k) is not None else None) for k in ("step", "status", "detail", "kind")}
             for s in steps[:10] if isinstance(s, dict)]
    db.run("update connection set test_result = %s, tested_at = now(), test_requested = null where id = %s",
           Jsonb(clean), connection_id)
