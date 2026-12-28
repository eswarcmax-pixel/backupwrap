"""Connections added in the app, signed in with credentials that only this agent holds.

The app says where a server is. The credential is bound, on this machine, to that destination: if the
app later names another address, or turns certificate checking off, the agent refuses to use it until
someone re-enters it here. So nobody who only controls the app can have a password sent elsewhere.
"""

import base64
import ipaddress
import json
import os
import socket
import ssl
import time

from .common import Http, SourceError, describe_certificate
from .commvault import Commvault
from . import component_ops
from .core import _describe, collect, read_inventory
from .diagnostics import network_kind
from .veeam import Veeam


def origin(connection):
    return f"https://{connection['host'].lower()}:{int(connection['port'])}{connection.get('path') or ''}"


def _dpapi(data, protect):
    """Windows encrypts for the account the agent runs as."""
    import ctypes
    from ctypes import wintypes

    class Blob(ctypes.Structure):
        _fields_ = [("size", wintypes.DWORD), ("data", ctypes.POINTER(ctypes.c_char))]

    source = Blob(len(data), ctypes.cast(ctypes.create_string_buffer(data, len(data)), ctypes.POINTER(ctypes.c_char)))
    result = Blob()
    call = ctypes.windll.crypt32.CryptProtectData if protect else ctypes.windll.crypt32.CryptUnprotectData
    if not call(ctypes.byref(source), None, None, None, None, 0, ctypes.byref(result)):
        raise SourceError("Windows could not protect or open the stored credential")
    try:
        return ctypes.string_at(result.data, result.size)
    finally:
        ctypes.windll.kernel32.LocalFree(result.data)


class CredentialStore:
    """A file only the agent's account can read. Secrets are also encrypted on Windows; elsewhere the
    file permissions are the protection."""

    def __init__(self, path):
        self.path = path

    def _read(self):
        try:
            with open(self.path, encoding="utf-8") as handle:
                return json.load(handle)
        except FileNotFoundError:
            return {}

    def modified(self):
        try:
            return os.stat(self.path).st_mtime_ns
        except OSError:
            return 0

    def get(self, key):
        entry = self._read().get(key)
        if entry and entry.get("sealed"):
            entry = {**entry, "secrets": json.loads(_dpapi(base64.b64decode(entry["sealed"]), False))}
        return entry

    def put(self, key, entry):
        entry = dict(entry)
        if os.name == "nt":
            entry["sealed"] = base64.b64encode(_dpapi(json.dumps(entry.pop("secrets")).encode(), True)).decode()
        self._write({**self._read(), key: entry})

    def remove(self, key):
        found = self._read()
        if found.pop(key, None) is not None:
            self._write(found)

    def _write(self, data):
        temporary = self.path + ".new"
        with os.fdopen(os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w", encoding="utf-8") as out:
            json.dump(data, out)
        os.replace(temporary, self.path)


def credential_state(connection, credential):
    """"present", or why the stored credential must not be used."""
    if not credential:
        return "missing"
    if credential["origin"] != origin(connection):
        return "destination_changed"
    if credential["method"] != connection["auth_method"]:
        return "method_changed"
    if not connection["verify_tls"] and not credential.get("allow_insecure_tls"):
        return "insecure_tls_not_allowed"
    return "present"


def addresses(host, port):
    """Resolve, refusing destinations a backup server is never at."""
    try:
        found = {info[4][0] for info in socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)}
    except OSError as err:
        raise SourceError(f"the name {host} does not resolve: {err}", kind="dns") from None
    for address in found:
        ip = ipaddress.ip_address(address.split("%")[0])
        if ip.is_loopback or ip.is_link_local or ip.is_multicast or ip.is_unspecified:
            raise SourceError(f"{host} resolves to {address}, which is not allowed", kind="unreachable")
    return found


def build(connection, credential, allow_actions, store=None, key=None):
    state = credential_state(connection, credential)
    if state != "present":
        raise SourceError(f"credential {state.replace('_', ' ')}", kind="auth")
    verify = connection["verify_tls"] or not credential.get("allow_insecure_tls")
    actions = allow_actions and connection["access_mode"] == "operations"
    # In monitor mode the HTTP layer itself refuses everything but reading and signing in.
    http = Http(origin(connection), verify, credential.get("ca_file"), read_only=not actions,
                ca_data=credential.get("ca_data"), guard=credential.get("guard"))
    secrets = credential["secrets"]
    configure = actions and bool(connection.get("allow_configuration"))
    infrastructure = actions and bool(connection.get("allow_infrastructure"))
    recovery = actions and bool(connection.get("allow_recovery"))
    failover = actions and bool(connection.get("allow_failover"))
    if connection["vendor"] == "veeam":
        client = credential["method"] == "client"
        return Veeam(http, None if client else credential["username"], secrets["secret"],
                     client_id=credential["username"] if client else None, allow_actions=actions,
                     allow_configuration=configure, allow_infrastructure=infrastructure,
                     allow_recovery=recovery, allow_failover=failover)
    if credential["method"] == "token":
        def renewed(access, refresh):  # the old pair stops working, so keep the new one at once
            kept = {k: v for k, v in credential.items() if k != "guard"}
            store.put(key, {**kept, "secrets": {"secret": access, "refresh": refresh}})
            secrets.update(secret=access, refresh=refresh)

        return Commvault(http, None, None, allow_actions=actions, allow_configuration=configure, allow_infrastructure=infrastructure, allow_recovery=recovery, access_token=secrets["secret"],
                         refresh_token=secrets.get("refresh"), on_renewed=renewed)
    return Commvault(http, credential["username"], secrets["secret"], allow_actions=actions,
                     allow_configuration=configure, allow_infrastructure=infrastructure, allow_recovery=recovery)


def preflight(connection, credential, allow_actions=False, store=None, key=None):
    """Each check in order; after a failure the rest are skipped."""
    steps, failed = [], False

    def step(name, work):
        nonlocal failed
        if failed:
            steps.append({"step": name, "status": "skipped", "detail": "", "kind": None})
            return
        try:
            status, detail = work()
            steps.append({"step": name, "status": status, "detail": detail, "kind": None})
        except SourceError as err:
            failed = True
            steps.append({"step": name, "status": "fail", "detail": str(err), "kind": err.kind})
        except Exception as err:
            failed = True
            steps.append({"step": name, "status": "fail", "detail": f"unexpected error: {type(err).__name__}", "kind": "error"})

    found = {}

    def dns():
        found["addresses"] = addresses(connection["host"], connection["port"])
        for address in found["addresses"] if (credential or {}).get("guard") else ():
            credential["guard"](address)
        found["address"] = sorted(found["addresses"])[0]
        return "pass", ", ".join(sorted(found["addresses"])[:4])

    def tcp():
        try:
            # the address that was just checked, so the name cannot resolve to another one in between
            socket.create_connection((found["address"], connection["port"]), timeout=10).close()
        except OSError as err:
            raise SourceError(f"cannot connect to port {connection['port']}: {err}", kind=network_kind(err)) from None
        return "pass", f"port {connection['port']} is open"

    def certificate():
        if not connection["verify_tls"]:
            return "warn", "certificate checking is turned off for this connection"
        context = ssl.create_default_context(cafile=(credential or {}).get("ca_file"))
        if (credential or {}).get("ca_data"):
            context.load_verify_locations(cadata=credential["ca_data"])
        try:
            with socket.create_connection((found["address"], connection["port"]), timeout=10) as raw:
                with context.wrap_socket(raw, server_hostname=connection["host"]) as secure:
                    cert = describe_certificate(secure.getpeercert())
                    return "pass", f"{secure.version()}, certificate trusted until {cert['expires'][:10]}, issued by {cert['issuer']}"
        except ssl.SSLError as err:
            raise SourceError(f"certificate not trusted: {getattr(err, 'verify_message', None) or err.reason}", kind=network_kind(err)) from None
        except OSError as err:
            raise SourceError(f"TLS handshake failed: {err}", kind="tls") from None

    def authentication():
        source = found["source"] = build(connection, credential, allow_actions, store, key)
        if connection["vendor"] == "veeam" or credential["method"] == "password":
            source._login()
            return "pass", "signed in"
        return "pass", "the access token is checked by the next step"

    def compatibility():
        source = found["source"]
        version, product = getattr(source, "api_version", None), source.product_version()
        if version:
            return "pass", f"API revision {version}" + (f", product version {product}" if product else
                                                        "; product version not readable with this account")
        if product:
            return "warn", f"product version {product}; the call that reports it has not been verified"
        return "warn", "the vendor's version could not be read"

    def permissions():
        found["jobs"] = found["source"].jobs()
        return "pass", f"job list readable ({len(found['jobs'])} jobs)"

    def discovery():
        inventory = found["source"].inventory()
        problems = inventory.get("problems") or []
        count = len(inventory.get("components") or [])
        if problems:
            return "warn", f"{count} components; not readable: " + ", ".join(str(p.get("part")) for p in problems)
        return "pass", f"{count} components"

    for name, work in (("DNS resolution", dns), ("TCP connection", tcp), ("TLS certificate", certificate),
                       ("Authentication", authentication), ("API compatibility", compatibility),
                       ("Read permissions", permissions), ("Read-only discovery", discovery)):
        step(name, work)
    return steps


def permitted(credential, job_id, actions):
    """What this machine's owner allows for a connection, whatever the app says. None means no limit set here."""
    jobs, allowed = credential.get("allowed_jobs"), credential.get("allowed_actions")
    if jobs is not None and job_id not in jobs:
        return []
    return [a for a in actions if allowed is None or a in allowed]


def identity(credential):
    """The vendor account an operation is carried out as. A name, never a secret."""
    return credential.get("username") or "the holder of the stored access token"


class Manager:
    """The signed-in sources for the app's connections, rebuilt when the settings or credential change."""

    def credential(self, key):
        entry = self.store.get(key)
        return {**entry, "guard": self.guard} if entry and self.guard and not entry.get("guard") else entry

    def __init__(self, store, allow_actions=False, inventory_interval=300, guard=None):
        self.guard = guard
        self.store, self.allow_actions, self.interval = store, allow_actions, inventory_interval
        self.connections, self.sources, self.next_inventory, self.tests = [], {}, {}, {}

    def update(self, connections):
        self.connections = [c for c in connections if isinstance(c, dict) and c.get("id")]

    def source(self, connection):
        """(source or None, credential state)."""
        key = connection["id"]
        credential = self.credential(key)
        state = credential_state(connection, credential)
        mark = (origin(connection), connection["auth_method"], connection["access_mode"], connection["verify_tls"],
                connection.get("revision"), connection.get("allow_configuration"), connection.get("allow_infrastructure"),
                    connection.get("allow_recovery"), connection.get("allow_failover"),
                    self.store.modified())
        if state != "present":
            self.sources.pop(key, None)
            return None, state
        if self.sources.get(key, (None, None))[0] != mark:
            addresses(connection["host"], connection["port"])
            made = build(connection, credential, self.allow_actions, self.store, key)
            if isinstance(connection.get("checkpoint"), dict) and hasattr(made, "checkpoint"):
                made.checkpoint = connection["checkpoint"]
            self.sources[key] = (mark, made)
            self.next_inventory.pop(key, None)  # collect straight after connecting
        return self.sources[key][1], state

    def reports(self):
        found = []
        for connection in self.connections:
            key, report = connection["id"], {"id": connection["id"]}
            try:
                source, report["credential"] = self.source(connection)
                if connection.get("test"):
                    report["test"] = preflight(connection, self.credential(key), self.allow_actions, self.store, key)
                    self.next_inventory.pop(key, None)
                if source and not connection.get("paused"):
                    read = collect([source])
                    local = self.store.get(key)
                    for job in read["jobs"]:  # do not offer what would be refused here
                        job["actions"] = permitted(local, job["id"], job["actions"])
                    read["sources"][source.name]["certificate"] = source.http.certificate
                    report.update(status=read["sources"][source.name], jobs=read["jobs"],
                                  simulator=source.http.simulator)
                    if report["status"]["ok"] and time.monotonic() >= self.next_inventory.get(key, 0):
                        report["inventory"] = read_inventory([source]).get(source.name)
                        report["checkpoint"] = getattr(source, "checkpoint", None)
                        self.next_inventory[key] = time.monotonic() + max(self.interval, 60)
            except SourceError as err:
                report.setdefault("credential", "present")
                report["status"] = {"ok": False, "error": str(err), "error_kind": err.kind}
            found.append(report)
        return found

    def act(self, key, job_id, action, payload=None):
        connection = next((c for c in self.connections if c["id"] == key and not c.get("paused")), None)
        source = connection and self.source(connection)[0]
        if not source:
            raise SourceError("this connection is not available")
        if action in component_ops.OPERATIONS:
            credential = self.credential(key)
            if not permitted(credential, job_id, [action]):
                raise SourceError("this operation is not allowed by this agent's local settings")
            if not hasattr(source, "operate"):
                raise SourceError("BackupWrap cannot operate this vendor's infrastructure")
            self.next_inventory.pop(key, None)
            return f"{source.operate(job_id, action, payload)} (as {identity(credential)})", None
        if action in ("create", "edit", "clone"):
            self.next_inventory.pop(key, None)  # read the settings again now, not at the next interval
        if action == "edit":
            credential = self.credential(key)
            if not permitted(credential, job_id, ["edit"]):
                raise SourceError("changing this job is not allowed by this agent's local settings")
            if not hasattr(source, "edit_job"):
                raise SourceError("BackupWrap cannot change this vendor's backup configuration")
            return f"{source.edit_job(job_id, payload or {})} (as {identity(credential)})", None
        if action == "create":
            credential = self.credential(key)
            # a machine owner who limited jobs has not allowed new ones
            if credential.get("allowed_jobs") is not None or not permitted(credential, job_id, ["create"]):
                raise SourceError("creating jobs is not allowed by this agent's local settings")
            if not hasattr(source, "create_job"):
                raise SourceError("BackupWrap cannot create this vendor's backup configuration")
            detail, new = source.create_job(payload or {})
            return f"{detail} (as {identity(credential)})", new
        job = next((j for j in source.jobs() if j.id == job_id), None)
        if not job or action not in job.actions:
            raise SourceError(f"'{action}' is not available for this job right now")
        credential = self.credential(key)
        if not permitted(credential, job_id, [action]):
            raise SourceError(f"'{action}' on this job is not allowed by this agent's local settings")
        try:
            detail, run_id = source.act(job, action)
        except SourceError as err:
            raise SourceError(f"{err} (as {identity(credential)})", kind=err.kind) from None
        return f"{detail} (as {identity(credential)})", run_id
