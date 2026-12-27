"""The caller's address, behind proxies we run. Standard library only, so it can be tested anywhere."""

import ipaddress
import os


def _networks(value):
    return [ipaddress.ip_network(part.strip()) for part in value.split(",") if part.strip()]


TRUSTED_PROXIES = _networks(os.environ.get("BACKUPWRAP_TRUSTED_PROXIES", ""))


def client_address(peer, forwarded, trusted=None):
    """Who is calling. X-Forwarded-For counts only as far as it was written by proxies we run: read from the
    right, the first address that is not one of them. Anyone can send the header; the peer cannot be faked."""
    trusted = TRUSTED_PROXIES if trusted is None else trusted

    def known(address):
        try:
            return any(ipaddress.ip_address(address) in network for network in trusted)
        except ValueError:
            return False

    if not peer or not known(peer):
        return peer or "?"
    for address in reversed([part.strip() for part in (forwarded or "").split(",") if part.strip()]):
        try:
            ipaddress.ip_address(address)
        except ValueError:
            break  # nonsense: stop at what is known
        peer = address
        if not known(address):
            break
    return peer
