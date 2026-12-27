"""Configuration and merging of all sources."""

import json
import os
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict
from datetime import datetime, timedelta, timezone

from .common import STATES, Http, Job, SourceError
from .commvault import Commvault
from .veeam import Veeam

KINDS = {"veeam": (Veeam, "api_version"), "commvault": (Commvault, "lookback_hours")}


class DemoSource:
    """Made-up jobs, so the tool can be tried without any backup server."""

    def __init__(self, name):
        self.name = name
        self.changed = {}  # job id -> state after a pretend action
        self.started = datetime.now(timezone.utc)

    def act(self, job, action):
        self.changed[job.id] = "idle" if action == "stop" else "running"
        return f"Demo only: pretended to {action} the job"

    def jobs(self):
        now = self.started
        rows = {
            "veeam": [
                ("Prod VMs - daily", "VSphereBackup", "success", 6),
                ("SQL servers", "VSphereBackup", "failed", 5),
                ("File server copy", "BackupCopy", "warning", 11),
                ("DR replica", "VSphereReplica", "running", 0),
            ],
            "commvault": [
                ("ora-db01 / Oracle / default", "Backup", "success", 8),
                ("fs01 / File System / default", "Backup", "failed", 30),
                ("exch01 / Exchange Database / default", "Backup", "success", 9),
            ],
        }[self.name]
        jobs = []
        for i, (name, kind, state, hours) in enumerate(rows):
            job_id = f"demo-{self.name}-{i}"
            state = self.changed.get(job_id, state)
            actions = {"running": ["stop"], "failed": ["retry", "start"],
                       "warning": ["retry", "start"]}.get(state, ["start"])
            jobs.append(Job(self.name, job_id, name, kind, state, "demo data",
                            (now - timedelta(hours=hours)).isoformat(), actions=actions))
        return jobs


def load_sources(path, environ=os.environ, ask=None):
    """Build sources from a JSON file. Passwords come from environment variables."""
    try:
        with open(path, encoding="utf-8-sig") as handle:
            config = json.load(handle)
    except (OSError, ValueError) as err:
        raise SourceError(f"cannot read config {path}: {err}") from None
    sources = []
    for kind, (cls, extra) in KINDS.items():
        entry = config.get(kind)
        if not entry:
            continue
        missing = [k for k in ("url", "username", "password_env") if not entry.get(k)]
        if missing:
            raise SourceError(f"{kind}: missing {', '.join(missing)} in config")
        password = environ.get(entry["password_env"])
        if not password and ask:
            password = ask(f"{kind} password for {entry['username']}: ")
        if not password:
            raise SourceError(
                f"{kind}: environment variable {entry['password_env']} is not set"
            )
        http = Http(entry["url"], entry.get("verify_tls", True), entry.get("ca_file"))
        options = {extra: entry[extra]} if extra in entry else {}
        options["allow_actions"] = entry.get("allow_actions") is True
        sources.append(cls(http, entry["username"], password, **options))
    if not sources:
        raise SourceError("config has no 'veeam' or 'commvault' section")
    return sources


def demo_sources():
    return [DemoSource("veeam"), DemoSource("commvault")]


def _read(source):
    try:
        return source.name, source.jobs(), None
    except SourceError as err:
        return source.name, [], str(err)
    except Exception as err:  # one bad source must not hide the others
        return source.name, [], f"unexpected error: {type(err).__name__}"


def collect(sources):
    with ThreadPoolExecutor(max_workers=len(sources)) as pool:
        results = list(pool.map(_read, sources))
    jobs = sorted(
        (job for _, found, _ in results for job in found),
        key=lambda j: (STATES.index(j.state), j.source, j.name.lower()),
    )
    return {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "sources": {name: {"ok": error is None, "error": error} for name, _, error in results},
        "summary": {state: sum(j.state == state for j in jobs) for state in STATES},
        "jobs": [asdict(job) for job in jobs],
    }


def check(sources):
    """Read-only connection test. The lines hold no job, client or server names."""
    lines, passed = [], True
    for source in sources:
        try:
            jobs = source.jobs()
        except SourceError as err:
            lines.append(f"{source.name}: FAILED - {err}")
            passed = False
            continue
        except Exception as err:
            lines.append(f"{source.name}: FAILED - unexpected {type(err).__name__}")
            passed = False
            continue
        lines.append(f"{source.name}: OK - signed in and read {len(jobs)} jobs")
        counts = Counter((job.raw_status, job.state) for job in jobs)
        for (raw, state), count in sorted(counts.items()):
            lines.append(f"    {count:>5}  '{raw}' shown as {state}")
        missing = sum(job.last_run is None for job in jobs)
        if missing:
            lines.append(f"    {missing} jobs have no last-run time")
    return lines, passed


class Cache:
    """Avoid logging in to the backup servers on every page refresh."""

    def __init__(self, sources, seconds=60):
        self.sources = sources
        self.seconds = seconds
        self.value = None
        self.expires = 0

    def get(self):
        if self.value is None or time.monotonic() >= self.expires:
            self.value = collect(self.sources)
            self.expires = time.monotonic() + self.seconds
        return self.value

    def act(self, source_name, job_id, action):
        """Run an action, but only one the job offers according to a fresh read."""
        self.value = None
        for entry in self.get()["jobs"]:
            if entry["source"] == source_name and entry["id"] == job_id:
                break
        else:
            raise SourceError("job not found")
        if action not in entry["actions"]:
            raise SourceError(f"'{action}' is not available for this job right now")
        source = next(s for s in self.sources if s.name == source_name)
        try:
            return source.act(Job(**entry), action)
        finally:
            self.value = None
