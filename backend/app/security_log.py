"""Security events on the service log, one JSON object per line, for whoever collects the container logs.

The audit log in the database records what members of an organization did. This also sees what has no
organization: unknown accounts, rate limits, refused requests. Never pass a password, code or token.
"""

import json
import logging
from datetime import datetime, timezone

log = logging.getLogger("backupwrap.security")
if not log.handlers:
    handler = logging.StreamHandler()
    handler.setFormatter(logging.Formatter("%(message)s"))
    log.addHandler(handler)
    log.setLevel(logging.INFO)
    log.propagate = False


def event(name, **fields):
    clean = {k: str(v)[:200] for k, v in fields.items()}
    log.info(json.dumps({"at": datetime.now(timezone.utc).isoformat(), "security": name, **clean}))
