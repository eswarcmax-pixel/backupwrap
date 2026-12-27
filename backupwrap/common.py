"""Shared job model and a small JSON-over-HTTPS helper."""

import json
import ssl
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from typing import Optional

# Every vendor status is reduced to one of these. Worst first: used for sorting.
STATES = ("failed", "warning", "unknown", "running", "success", "idle", "disabled")


class SourceError(Exception):
    """A backup server could not be read."""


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


class NoRedirect(urllib.request.HTTPRedirectHandler):
    """Never follow redirects, so tokens are not re-sent to another host."""

    def redirect_request(self, *args, **kwargs):
        return None


class Http:
    def __init__(self, base_url, verify_tls=True, ca_file=None, timeout=30):
        if not base_url.lower().startswith("https://"):
            raise SourceError("URL must start with https://")
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout
        context = ssl.create_default_context(cafile=ca_file)
        if not verify_tls:
            context.check_hostname = False
            context.verify_mode = ssl.CERT_NONE
        self.opener = urllib.request.build_opener(
            urllib.request.HTTPSHandler(context=context), NoRedirect
        )

    def request(self, method, path, headers=None, query=None, json_body=None, form=None):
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
                return json.loads(response.read() or b"{}")
        except urllib.error.HTTPError as err:
            # The response body is left out: it can echo request details.
            raise SourceError(f"{method} {path} returned HTTP {err.code}") from None
        except (urllib.error.URLError, OSError) as err:
            reason = getattr(err, "reason", err)
            raise SourceError(f"{method} {path} failed: {reason}") from None
        except ValueError:
            raise SourceError(f"{method} {path} did not return JSON") from None
