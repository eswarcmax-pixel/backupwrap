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

## Current limits

* One server process. Rate limits and schedules are held in memory.
* A collection reads everything each time (no incremental checkpoints).
* A slow server holds a worker for up to 30 seconds per request.
* Not load tested. The target of 50 environments has not been demonstrated.
