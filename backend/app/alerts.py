"""Slack and Microsoft Teams webhooks."""

import ipaddress
import json
import re
import ssl
import urllib.request
from urllib.parse import urlparse

from backupwrap.common import SourceError, GuardedHandler

from . import db, vault
from .terms import term

# Only known chat services, so the server cannot be pointed at internal addresses.
ALLOWED = [r"hooks\.slack\.com", r".+\.webhook\.office\.com", r".+\.logic\.azure\.com"]


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def valid_webhook(url):
    parts = urlparse(url)
    return parts.scheme == "https" and any(re.fullmatch(p, parts.hostname or "") for p in ALLOWED)


def _public(address):
    """A chat service is on the internet; a name that resolves inside our network is not one."""
    if not ipaddress.ip_address(address.split("%")[0]).is_global:
        raise SourceError(f"{address} is not a public address", kind="unreachable")


def post_webhook(url, message):
    if not valid_webhook(url):
        return False
    request = urllib.request.Request(url, json.dumps({"text": message}).encode(),
                                     {"Content-Type": "application/json"})
    try:
        handler = GuardedHandler(ssl.create_default_context(), _public)
        with urllib.request.build_opener(handler, urllib.request.ProxyHandler({}), _NoRedirect).open(request, timeout=5):
            return True
    except (OSError, ValueError, SourceError):
        return False  # an alert failure must never break the agent's sync


def send_alerts(org_id, agent_name, changes):
    setting = db.one("select * from alert_setting where org_id = %s", org_id)
    if not setting:
        return
    wanted = [c for c in changes if (c["state"] == "failed" and setting["on_failed"])
              or (c["state"] == "warning" and setting["on_warning"])]
    if not wanted:
        return
    lines = [f"• {c['state'].upper()} {c['source'].title()} {term('job', c['source']).lower()}: {c['name']}" for c in wanted[:20]]
    if len(wanted) > 20:
        lines.append(f"…and {len(wanted) - 20} more")
    post_webhook(vault.reveal("webhook", org_id, setting["webhook_url"]) or "", f"Backup alert from {agent_name}\n" + "\n".join(lines))
