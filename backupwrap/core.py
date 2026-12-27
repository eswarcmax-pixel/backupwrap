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

KINDS = {"veeam": (Veeam, ("api_version", "client_id", "history_hours")), "commvault": (Commvault, ("lookback_hours",))}


class DemoSource:
    """Made-up jobs, so the tool can be tried without any backup server."""

    def __init__(self, name):
        self.name = name
        self.changed = {}  # job id -> (state, run) after a pretend action
        self.started = datetime.now(timezone.utc)

    def act(self, job, action):
        if action == "stop":
            self.finish(job.id, "idle")
            return "Sample data: pretended to stop the job", None
        run = {"run_id": f"{job.id}-{len(self.changed) + 2}", "state": "running", "raw_status": "sample data",
               "started": datetime.now(timezone.utc).isoformat()}
        self.changed[job.id] = ("running", run)
        return f"Sample data: pretended to {action} the job", run["run_id"]

    def finish(self, job_id, state):
        """End the pretend run of a job."""
        run = self.changed.get(job_id, (None, None))[1]
        self.changed[job_id] = (state, run and {**run, "state": state,
                                                "ended": datetime.now(timezone.utc).isoformat()})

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
            state, changed = self.changed.get(job_id, (state, None))
            actions = {"running": ["stop"], "failed": ["retry", "start"],
                       "warning": ["retry", "start"]}.get(state, ["start"])
            started = (now - timedelta(hours=hours)).isoformat()
            run = {"run_id": f"{job_id}-run", "state": state, "raw_status": "sample data", "started": started}
            runs = [changed, run] if changed else [run]
            jobs.append(Job(self.name, job_id, name, kind, state, "demo data", started, actions=actions,
                            run_id=runs[0]["run_id"], runs=runs))
        return jobs


def load_sources(path, environ=os.environ, ask=None, read_only=False):
    """Build sources from a JSON file. Passwords come from environment variables."""
    try:
        with open(path, encoding="utf-8-sig") as handle:
            config = json.load(handle)
    except (OSError, ValueError) as err:
        raise SourceError(f"cannot read config {path}: {err}") from None
    sources = []
    for kind, (cls, extras) in KINDS.items():
        entry = config.get(kind)
        if not entry:
            continue
        # A Veeam registered application signs in with client_id and its secret instead of a user.
        who = "client_id" if kind == "veeam" and entry.get("client_id") else "username"
        missing = [k for k in ("url", who, "password_env") if not entry.get(k)]
        if missing:
            raise SourceError(f"{kind}: missing {', '.join(missing)} in config")
        password = environ.get(entry["password_env"])
        if not password and ask:
            password = ask(f"{kind} password for {entry[who]}: ")
        if not password:
            raise SourceError(
                f"{kind}: environment variable {entry['password_env']} is not set"
            )
        http = Http(entry["url"], entry.get("verify_tls", True), entry.get("ca_file"), read_only=read_only)
        options = {extra: entry[extra] for extra in extras if extra in entry}
        options["allow_actions"] = not read_only and entry.get("allow_actions") is True
        sources.append(cls(http, entry.get("username"), password, **options))
    if not sources:
        raise SourceError("config has no 'veeam' or 'commvault' section")
    return sources


def demo_sources():
    return [DemoSource("veeam"), DemoSource("commvault")]


def _read(source):
    try:
        return source.name, source.jobs(), None
    except SourceError as err:
        return source.name, [], err
    except Exception as err:  # one bad source must not hide the others
        return source.name, [], SourceError(f"unexpected error: {type(err).__name__}")


def _describe(source, error):
    found = {"ok": error is None, "error": error and str(error), "error_kind": error and error.kind,
             "api_version": getattr(source, "api_version", None),
             # Sample data has no server behind it; our simulators say what they are.
             "simulator": source.http.simulator if hasattr(source, "http") else True}
    if hasattr(source, "capabilities"):
        found["capabilities"] = source.capabilities()
    return found


def read_inventory(sources):
    """Infrastructure of each source. One that fails does not affect the others."""
    found = {}
    for source in sources:
        if not hasattr(source, "inventory"):
            continue
        try:
            found[source.name] = {"ok": True, **source.inventory()}
        except SourceError as err:
            found[source.name] = {"ok": False, "error": str(err)}
        except Exception as err:
            found[source.name] = {"ok": False, "error": f"unexpected error: {type(err).__name__}"}
    return found


def collect(sources):
    with ThreadPoolExecutor(max_workers=len(sources)) as pool:
        results = list(pool.map(_read, sources))
    jobs = sorted(
        (job for _, found, _ in results for job in found),
        key=lambda j: (STATES.index(j.state), j.source, j.name.lower()),
    )
    return {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "sources": {name: _describe(source, error) for source, (name, _, error) in zip(sources, results)},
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
        if getattr(source, "api_version", None):
            lines.append(f"    API revision {source.api_version}")
        lines.append(f"    {sum(len(job.runs) for job in jobs)} recent runs, "
                     f"{len(jobs) - len({job.id for job in jobs})} duplicate job ids")
        if getattr(getattr(source, "http", None), "verify_tls", True) is False:
            lines.append("    WARNING: certificate checking is off (verify_tls: false). Do not use this in production.")
        counts = Counter((job.raw_status, job.state) for job in jobs)
        for (raw, state), count in sorted(counts.items()):
            lines.append(f"    {count:>5}  '{raw}' shown as {state}")
        missing = sum(job.last_run is None for job in jobs)
        if missing:
            lines.append(f"    {missing} jobs have no last-run time")
    return lines, passed


# Commvault responses whose fields have not been verified. `probe` records their shape.
# Only GET operations listed in Commvault's API library (backend/app/catalog/commvault-operations.json).
PROBE_PATHS = ("/ClientGroup", "/MediaAgent", "/Plan", "/V2/StoragePolicy")


def _shape(value, prefix="", depth=0):
    """Field names and types only, never values."""
    if isinstance(value, dict) and depth < 5:
        return [line for key, item in value.items() for line in _shape(item, f"{prefix}.{key}", depth + 1)]
    if isinstance(value, list) and value and depth < 5:
        return _shape(value[0], f"{prefix}[]", depth + 1)
    return [f"    {prefix or '.'}: {type(value).__name__}"]


def probe(sources):
    """Read-only: the field names a CommServe returns for calls BackupWrap cannot yet parse."""
    lines = []
    for source in sources:
        if source.name != "commvault" or not hasattr(source, "_call"):
            continue
        for path in PROBE_PATHS:
            try:
                body = source._call("GET", path)
                lines += [f"GET {path}: answered"] + _shape(body)[:200]
            except SourceError as err:
                lines.append(f"GET {path}: {err}")
    return lines or ["Nothing to probe: no Commvault server is configured."]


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
