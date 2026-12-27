"""Why a backup server could not be read, in terms a server or network team can act on.

Only fixed advice is added to the error: nothing here contacts anything or looks anything up.
"""

import errno
import socket
import ssl

CATEGORIES = {
    "dns": ("DNS failure", "Check the name, and that the DNS servers BackupWrap uses can resolve it."),
    "unreachable": ("Network unreachable", "Check routing and firewalls between BackupWrap and the server, and that the address is in an allowed network."),
    "port": ("Port unavailable", "The host refused the port. Check the port number, that the API service is running and the host firewall."),
    "tls": ("TLS certificate invalid", "Add the issuing authority's certificate, and connect with a name the certificate contains."),
    "tls_expired": ("Certificate expired", "Renew the certificate on the backup server."),
    "auth": ("Authentication rejected", "Check the account and secret, and that the account is not locked or expired."),
    "permission": ("Insufficient permissions", "Grant the account read access to the part that failed."),
    "unsupported": ("API version or operation not supported", "Check the product version against the compatibility notes."),
    "rate_limited": ("Rate limited", "The server asked for fewer requests. BackupWrap waits longer before the next attempt."),
    "server_unavailable": ("Server unavailable", "The server answered with an error of its own. Check its services and logs."),
    "error": ("Synchronization failure", "Run the connection test and read the failed check."),
}

PORT_REFUSED = (errno.ECONNREFUSED, 10061)


def network_kind(reason):
    """The category of a low-level failure."""
    if isinstance(reason, ssl.SSLCertVerificationError) and reason.verify_code == 10:
        return "tls_expired"
    if isinstance(reason, ssl.SSLError):
        return "tls"
    if isinstance(reason, socket.gaierror):
        return "dns"
    if isinstance(reason, ConnectionRefusedError) or getattr(reason, "errno", None) in PORT_REFUSED:
        return "port"
    return "unreachable"


def status_kind(status):
    """The category of an HTTP error status."""
    if status == 429:
        return "rate_limited"
    if status >= 500:
        return "server_unavailable"
    return {401: "auth", 403: "permission", 404: "unsupported"}.get(status, "error")


def explain(kind):
    title, advice = CATEGORIES.get(kind, CATEGORIES["error"])
    return {"category": title, "advice": advice}
