"""Site agent: sends job states to the cloud app and runs the actions queued there.

    python -m backupwrap.agent pair --url https://app.example.com --code CODE
    python -m backupwrap.agent run [--demo] [--actions]

It only makes outbound requests. Vendor passwords are never sent.
"""

import argparse
import getpass
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

from .common import NoRedirect, SourceError
from .core import Cache, demo_sources, load_sources, read_inventory


def check_url(url):
    parts = urllib.parse.urlparse(url)
    local = parts.hostname in ("localhost", "127.0.0.1")
    if parts.scheme != "https" and not (parts.scheme == "http" and local):
        raise SourceError("the app URL must use https://")
    return url.rstrip("/")


def post(url, body, token=None):
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    request = urllib.request.Request(url, json.dumps(body).encode(), headers)
    try:
        with urllib.request.build_opener(NoRedirect).open(request, timeout=60) as response:
            return json.load(response)
    except urllib.error.HTTPError as err:
        try:
            detail = json.load(err).get("error", "")
        except ValueError:
            detail = ""
        raise SourceError(f"HTTP {err.code} {detail}".strip()) from None
    except (OSError, ValueError) as err:
        raise SourceError(f"cannot reach the app: {getattr(err, 'reason', err)}") from None


def cycle(cache, state, pending, actions_allowed, inventory=None):
    """One sync. `pending` holds action results until the app has received them."""
    cache.value = None
    report = cache.get()
    reply = post(state["url"] + "/api/agent/sync", {
        "actions_allowed": actions_allowed,
        "sources": report["sources"],
        "jobs": report["jobs"],
        "results": pending,
        **({"inventory": inventory} if inventory else {}),
    }, state["token"])
    pending.clear()
    for item in reply.get("actions", []):
        if not actions_allowed:
            break  # the local switch wins over anything the cloud says
        try:
            (detail, run_id), ok = cache.act(item["source"], item["job_id"], item["action"]), True
        except SourceError as err:
            detail, ok, run_id = str(err), False, None
        except Exception as err:
            detail, ok, run_id = f"unexpected error: {type(err).__name__}", False, None
        print(f"action {item['action']}: {detail}", flush=True)
        pending.append({"id": item["id"], "ok": ok, "detail": detail, "run_id": run_id})


def main(argv=None):
    parser = argparse.ArgumentParser(prog="backupwrap.agent")
    parser.add_argument("command", choices=["pair", "run"])
    parser.add_argument("--url")
    parser.add_argument("--code")
    parser.add_argument("--name", default=os.environ.get("COMPUTERNAME", "site agent"))
    parser.add_argument("--state", default="agent.json", help="where the agent token is kept")
    parser.add_argument("--config", default="config.json")
    parser.add_argument("--demo", action="store_true")
    parser.add_argument("--actions", action="store_true", help="let the app start, stop and retry jobs")
    parser.add_argument("--interval", type=int, default=60)
    parser.add_argument("--inventory-interval", type=int, default=300,
                        help="seconds between infrastructure and capacity collections")
    parser.add_argument("--once", action="store_true", help="sync once and exit")
    args = parser.parse_args(argv)

    try:
        if args.command == "pair":
            if not args.url or not args.code:
                parser.error("pair needs --url and --code")
            url = check_url(args.url)
            reply = post(url + "/api/agent/pair", {"code": args.code, "name": args.name})
            with open(args.state, "w", encoding="utf-8") as handle:
                json.dump({"url": url, "token": reply["token"]}, handle)
            print(f"Paired. The agent token is in {args.state}; keep that file private.")
            return 0

        with open(args.state, encoding="utf-8") as handle:
            state = json.load(handle)
        check_url(state["url"])
        sources = demo_sources() if args.demo else load_sources(
            args.config, ask=getpass.getpass if sys.stdin.isatty() else None)
    except (SourceError, OSError, ValueError, KeyError) as err:
        print(f"error: {err}", file=sys.stderr)
        return 2

    cache, pending, next_inventory = Cache(sources), [], 0
    while True:
        try:
            inventory = None
            if time.monotonic() >= next_inventory:
                inventory = read_inventory(sources)
                next_inventory = time.monotonic() + max(args.inventory_interval, 60)
            cycle(cache, state, pending, args.actions, inventory)
            if args.once and not pending:
                return 0
        except SourceError as err:
            print(f"sync failed: {err}", file=sys.stderr, flush=True)
            if args.once:
                return 2
        except KeyboardInterrupt:
            return 0
        try:
            # Report action results quickly, otherwise wait for the next round.
            time.sleep(2 if pending else max(args.interval, 10))
        except KeyboardInterrupt:
            return 0


if __name__ == "__main__":
    sys.exit(main())
