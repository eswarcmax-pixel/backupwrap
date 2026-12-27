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

from .common import NoRedirect, SourceError, network_guard
from .managed import CredentialStore, Manager, credential_state, origin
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


def cycle(cache, state, pending, actions_allowed, inventory=None, manager=None):
    """One sync. `pending` holds action results until the app has received them."""
    cache.value = None
    report = cache.get() if cache.sources else {"sources": {}, "jobs": []}
    # A vendor taken over by a connection from the app is no longer read from the local file,
    # once this agent holds its credential.
    taken = {c["vendor"] for c in manager.connections if c.get("adopted")
             and credential_state(c, manager.store.get(c["id"])) == "present"} if manager else set()
    report = {"sources": {k: v for k, v in report["sources"].items() if k not in taken},
              "jobs": [j for j in report["jobs"] if j["source"] not in taken]}
    inventory = {k: v for k, v in (inventory or {}).items() if k not in taken}
    reply = post(state["url"] + "/api/agent/sync", {
        "actions_allowed": actions_allowed,
        "sources": report["sources"],
        "jobs": report["jobs"],
        "results": pending,
        **({"connections": manager.reports()} if manager else {}),
        **({"inventory": inventory} if inventory else {}),
    }, state["token"])
    pending.clear()
    if manager:
        manager.update(reply.get("connections", []))
    for item in reply.get("actions", []):
        if not actions_allowed:
            break  # the local switch wins over anything the cloud says
        try:
            if item.get("connection"):
                (detail, run_id), ok = manager.act(item["connection"], item["job_id"], item["action"], item.get("payload")), True
            else:
                (detail, run_id), ok = cache.act(item["source"], item["job_id"], item["action"]), True
        except SourceError as err:
            detail, ok, run_id = str(err), False, None
        except Exception as err:
            detail, ok, run_id = f"unexpected error: {type(err).__name__}", False, None
        print(f"action {item['action']}: {detail}", flush=True)
        pending.append({"id": item["id"], "ok": ok, "detail": detail, "run_id": run_id})


def credential(args, state, store, ask=getpass.getpass, say=input):
    """Enter, replace or remove a credential on this machine. Nothing here is sent to the app."""
    if args.action == "remove" and args.connection:
        store.remove(args.connection)
        print("Removed from this agent.")
        return 0
    connections = post(state["url"] + "/api/agent/connections", {}, state["token"])["connections"]
    if args.action in (None, "list"):
        for c in connections:
            print(f"{c['id']}  {c['vendor']:<9} {origin(c)}  {c['name']}  ({'stored' if store.get(c['id']) else 'no credential'})")
        print("" if connections else "No connection has been added in the app for this agent.")
        return 0
    found = next((c for c in connections if c["id"] == args.connection), None)
    if not found:
        raise SourceError("no such connection for this agent; run: credential list")
    method = found["auth_method"]
    print(f"{found['name']}: {found['vendor']} at {origin(found)}, {method} sign-in.")
    print(f"The credential will only ever be sent to {origin(found)}. Check that this is your server.")
    if not found["verify_tls"] and not args.allow_insecure_tls:
        raise SourceError("this connection does not check certificates; add --allow-insecure-tls only in a test laboratory")
    entry = {"origin": origin(found), "method": method, "ca_file": args.ca_file,
             "allow_insecure_tls": args.allow_insecure_tls, "stored_at": int(time.time())}
    for field, given in (("allowed_actions", getattr(args, "only_actions", None)), ("allowed_jobs", getattr(args, "only_jobs", None))):
        if given is not None:
            entry[field] = [v.strip() for v in given.split(",") if v.strip()]
    if method == "token":
        entry["secrets"] = {"secret": ask("Access token: ").strip(), "refresh": ask("Refresh token (empty if none): ").strip()}
    else:
        entry["username"] = args.username or say("Client id: " if method == "client" else "User name: ").strip()
        entry["secrets"] = {"secret": ask("Client secret: " if method == "client" else "Password: ")}
    if not entry["secrets"]["secret"] or (method != "token" and not entry["username"]):
        raise SourceError("nothing stored: a value was empty")
    store.put(found["id"], entry)
    print("Stored on this agent. Test the connection in the app.")
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(prog="backupwrap.agent")
    parser.add_argument("command", choices=["pair", "run", "credential"])
    parser.add_argument("action", nargs="?", choices=["set", "remove", "list"], help="for credential")
    parser.add_argument("connection", nargs="?", help="connection id shown in the app")
    parser.add_argument("--credentials", help="where credentials are kept (default: next to --state)")
    parser.add_argument("--ca-file", help="certificate authority that signed the server's certificate")
    parser.add_argument("--allow-insecure-tls", action="store_true", help="test laboratories only")
    parser.add_argument("--username", help="user name, or client id for a registered application")
    parser.add_argument("--only-actions", help="for credential set: the only operations to carry out, e.g. start,retry")
    parser.add_argument("--only-jobs", help="for credential set: the only job ids to operate on")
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
        store = CredentialStore(args.credentials or os.path.join(os.path.dirname(os.path.abspath(args.state)), "credentials.json"))
        if args.command == "credential":
            return credential(args, state, store)
        # The local file is optional: connections can all come from the app.
        sources = demo_sources() if args.demo else load_sources(
            args.config, ask=getpass.getpass if sys.stdin.isatty() else None) if os.path.exists(args.config) else []
    except (SourceError, OSError, ValueError, KeyError) as err:
        print(f"error: {err}", file=sys.stderr)
        return 2

    cache, pending, next_inventory = Cache(sources), [], 0
    # Addresses the app may send this collector to. The operator's own config file is not limited by it.
    manager = Manager(store, args.actions, args.inventory_interval,
                      guard=network_guard(os.environ.get("BACKUPWRAP_ALLOWED_NETWORKS", "")))
    while True:
        try:
            inventory = None
            if time.monotonic() >= next_inventory:
                inventory = read_inventory(sources)
                next_inventory = time.monotonic() + max(args.inventory_interval, 60)
            cycle(cache, state, pending, args.actions, inventory, manager)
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
