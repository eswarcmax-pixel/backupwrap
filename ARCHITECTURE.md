# Architecture

```
                         BackupWrap server
Veeam B&R  <--HTTPS--  collector (direct)  \
CommServe  <--HTTPS--  collector (direct)   >--  FastAPI + React  -->  PostgreSQL
                                           /
Isolated site: backup server <--HTTPS-- remote collector --outbound only-->
```

| Part | Where |
|---|---|
| Vendor connectors (both paths use the same code) | `backupwrap/` |
| Direct collector: scheduling, backoff, destination guard | `backend/app/direct.py` |
| Encrypted credential storage | `backend/app/vault.py` |
| Remote collector (optional) | `backupwrap/agent.py` |
| API, authorization, reports | `backend/app/` |
| Screens | `frontend/` |

## How a connection is stored

Each organization has one internal "agent" row standing for this server. Each connection keeps its data under
its own child row, so several servers of one vendor never collide. Jobs, runs, inventory, operations and
access scopes therefore work the same for direct and remote connections.

## Synchronization

The server checks every 3 seconds for connections that are due. Each runs on a worker thread
(`BACKUPWRAP_SYNC_WORKERS`, default 10) every `BACKUPWRAP_POLL_SECONDS` (60). A failing connection backs off,
up to 15 minutes. After three refused sign-ins it waits for a new credential or a test, so a service account
is not locked out.

## Processes and database accounts

| Service | Does | Database account |
|---|---|---|
| `setup` (runs once) | creates roles, migrates | owner |
| `web` | serves the screens and API, receives remote collectors | `bw_app` |
| `worker` | reads backup servers, expires operations, alerts, reports, history retention | `bw_worker` |
| `proxy` (HTTPS layout) | TLS, forwarding | none |

The database itself limits every query to the organization named for the transaction.

## Measured size

50 servers, 5,000 jobs and 150,000 history rows of synthetic data, on a Windows 11 computer with Docker Desktop,
one user (`backend/tests/scale_test.py`):

| Request | Median | Size |
|---|---|---|
| Dashboard | 2.7 s | 5.1 MB |
| Job list | 2.0 s | 5.1 MB |
| One job | 85 ms | 1 KB |
| History | 0.27 s | 59 KB |

This measures the screens with stored data. It does not measure collecting from 50 servers.

## Current limits

* One web and one worker process.
* The job list and dashboard send every job: they need server-side paging beyond a few thousand jobs.
* A collection reads everything each time (no incremental checkpoints).
* A slow server holds a worker for up to 30 seconds per request.
* The audit log is never archived or pruned.
