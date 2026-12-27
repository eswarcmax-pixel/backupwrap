"""Shared job model and a small JSON-over-HTTPS helper."""

import http.client
import ipaddress
import json
import ssl
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Optional

from .diagnostics import network_kind, status_kind

# Every vendor status is reduced to one of these. Worst first: used for sorting.
STATES = ("failed", "warning", "unknown", "running", "success", "idle", "disabled")


class SourceError(Exception):
    """A backup server could not be read. `status` is the HTTP status, when there was one."""

    def __init__(self, message, status=None, kind=None):
        super().__init__(message)
        self.status = status
        self.kind = kind or (status_kind(status) if status else "error")  # see diagnostics.CATEGORIES


# The only requests other than GET that a read-only connection may send: signing in.
SIGN_IN_PATHS = ("/api/oauth2/token", "/Login", "/V4/AccessToken/Renew")


@dataclass
class Job:
    source: str
    id: str
    name: str
    type: str
    state: str
    raw_status: str
    last_run: Optional[str] = None  # ISO 8601, UTC or with offset
    next_run: Optional[str] = None
    actions: list = field(default_factory=list)  # subset of start, stop, retry
    ref: Optional[str] = None  # vendor id needed to start, if not the job id
    # `id` identifies the job itself and stays the same between runs; `run_id` is the latest execution.
    run_id: Optional[str] = None
    progress: Optional[int] = None  # percent, while running
    message: Optional[str] = None  # the vendor's own explanation, when it gives one
    runs: list = field(default_factory=list)  # recent executions, newest first
    workload: Optional[dict] = None  # {"id", "name"} when the vendor gives a stable id
    repository_id: Optional[str] = None
    native: dict = field(default_factory=dict)  # the vendor's own fields, keyed by terminology registry id


class NoRedirect(urllib.request.HTTPRedirectHandler):
    """Never follow redirects, so tokens are not re-sent to another host."""

    def redirect_request(self, *args, **kwargs):
        return None


def describe_certificate(cert):
    """Who a verified certificate is for, who issued it and until when. None if it was not verified."""
    if not cert:
        return None
    named = lambda parts: next((value for group in parts for key, value in group if key == "commonName"), None) or \
        next((value for group in parts for key, value in group if key == "organizationName"), "")
    expires = datetime.fromtimestamp(ssl.cert_time_to_seconds(cert["notAfter"]), timezone.utc)
    return {"subject": named(cert.get("subject", ())), "issuer": named(cert.get("issuer", ())),
            "expires": expires.isoformat()}


class GuardedHandler(urllib.request.HTTPSHandler):
    """Notes the certificate presented and, with a guard, refuses a connection by the peer's real address
    before anything is sent over it."""

    def __init__(self, context, guard, seen=lambda found: None):
        super().__init__(context=context)
        self.context, self.guard, self.seen = context, guard, seen

    def https_open(self, request):
        guard, seen = self.guard, self.seen

        class Connection(http.client.HTTPSConnection):
            def connect(self):
                super().connect()
                try:
                    if guard:
                        guard(self.sock.getpeername()[0])
                except SourceError:
                    self.close()
                    raise
                seen(describe_certificate(self.sock.getpeercert()))

        return self.do_open(Connection, request, context=self.context)


def network_guard(networks, own=lambda: ()):
    """A check on an address about to be used. Fails closed: with no networks listed, nothing is allowed."""
    allowed = [ipaddress.ip_network(n.strip()) for n in (networks or "").split(",") if n.strip()]

    def guard(address):
        ip = ipaddress.ip_address(address.split("%")[0])
        ip = getattr(ip, "ipv4_mapped", None) or ip
        if ip.is_loopback or ip.is_link_local or ip.is_multicast or ip.is_unspecified or str(ip) in own():
            raise SourceError(f"{ip} is not allowed as a backup server address", kind="unreachable")
        if not any(ip in network for network in allowed):
            raise SourceError(f"{ip} is outside the networks allowed for backup servers", kind="unreachable")

    guard.networks = allowed
    return guard


# Operations no real server has been validated for. A connector offers and sends them only to our simulators,
# which say what they are in a response header.
UNVALIDATED = ("full", "suspend", "resume", "clone", "create", "edit",
               "proxy_enable", "proxy_disable", "repository_rescan", "server_rescan", "maintenance_on", "maintenance_off",
                "failover_now", "failover_undo", "failover_planned", "failover_permanent",
               "failback_start", "failback_switch", "failback_commit", "failback_undo", "instant_recovery", "instant_recovery_stop")


class Http:
    def __init__(self, base_url, verify_tls=True, ca_file=None, timeout=30, read_only=False, ca_data=None,
                 guard=None):
        if not base_url.lower().startswith("https://"):
            raise SourceError("URL must start with https://")
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout
        self.read_only = read_only
        self.verify_tls = verify_tls
        self.simulator = False  # our simulators say so themselves, in a response header
        context = ssl.create_default_context(cafile=ca_file)
        if ca_data:
            context.load_verify_locations(cadata=ca_data)
        if not verify_tls:
            context.check_hostname = False
            context.verify_mode = ssl.CERT_NONE
        self.certificate = None
        self.requests = 0  # sent so far, for the collection record
        handlers = (GuardedHandler(context, guard, lambda found: setattr(self, "certificate", found)),)
        if guard:  # no environment proxy either: the address checked must be the server's
            handlers += (urllib.request.ProxyHandler({}),)
        self.opener = urllib.request.build_opener(*handlers, NoRedirect)

    def request(self, method, path, headers=None, query=None, json_body=None, form=None):
        if self.read_only and method != "GET" and path not in SIGN_IN_PATHS:
            raise SourceError(f"{method} {path} refused: this connection is read-only")
        self.requests += 1
        url = self.base_url + path
        if query:
            url += "?" + urllib.parse.urlencode(query)
        headers = {"Accept": "application/json", **(headers or {})}
        data = None
        if json_body is not None:
            data = json.dumps(json_body).encode()
            headers["Content-Type"] = "application/json"
        elif form is not None:
            data = urllib.parse.urlencode(form).encode()
            headers["Content-Type"] = "application/x-www-form-urlencoded"
        req = urllib.request.Request(url, data=data, headers=headers, method=method)
        try:
            with self.opener.open(req, timeout=self.timeout) as response:
                self.simulator = response.headers.get("X-BackupWrap-Simulator") == "1"
                return json.loads(response.read() or b"{}")
        except urllib.error.HTTPError as err:
            # The response body is left out: it can echo request details.
            raise SourceError(f"{method} {path} returned HTTP {err.code}", err.code) from None
        except (urllib.error.URLError, OSError) as err:
            reason = getattr(err, "reason", err)
            raise SourceError(f"{method} {path} failed: {reason}", kind=network_kind(reason)) from None
        except ValueError:
            raise SourceError(f"{method} {path} did not return JSON") from None
