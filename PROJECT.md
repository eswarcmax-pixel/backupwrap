# BackupWrap: what we are building

*As of 27 December 2026*

One web app to **monitor and operate Veeam Backup & Replication and Commvault** backups, across sites,
with a single set of statuses and failures listed first.

## How it fits together

```
Veeam / Commvault  <--HTTPS--  site agent  --outbound only-->  web app (FastAPI + React)  -->  Postgres
```

| Part | Built with | Where |
|---|---|---|
| Frontend | React, Tailwind CSS | `frontend/` |
| Backend | Python, FastAPI | `backend/` |
| Database | PostgreSQL 17 | Docker volume |
| Site agent and connectors | Python | `backupwrap/` |
| Server simulators | Python | `simulators/` |

The agent runs next to the backup servers. Their passwords stay there; only job states are sent to the app.

## What works today

- **Backup Jobs:** failures first, filters, saved views, run history, logs, live progress, bulk operations.
- **Operations:** start, stop, retry, enable, disable where the vendor supports it, tracked until the run finishes.
- **Infrastructure and storage (Veeam):** inventory, health, topology, capacity history and forecasts.
  Commvault shows client computers only.
- **Incidents:** acknowledge, resolve, maintenance windows, Slack / Teams.
- **Protection:** protection status, recovery points (read only), compliance, reports.
- **Onboarding:** add backup servers in the app; credentials stay on the site agent ([ONBOARDING.md](ONBOARDING.md)).
- **Access control:** scoped roles, groups, policies, approvals, service accounts, access reviews, audit
  ([IAM.md](IAM.md)). No single sign-on yet.

Details and limits: [API-CAPABILITIES.md](API-CAPABILITIES.md).

## Run it in Docker Desktop

```powershell
docker compose --profile agent up -d --build
```

| Container | Role |
|---|---|
| `backupwrap-web-1` | The app, at http://localhost:3100 |
| `backupwrap-db-1` | Postgres |
| `backupwrap-veeam-1` | Veeam **simulator** |
| `backupwrap-commvault-1` | Commvault **simulator** |
| `backupwrap-agent-1` | Site agent, reading both simulators |

The local sign-in is in `DEMO-LOGIN.md`.

## About the simulators

They answer the same REST calls our connectors make, with made-up jobs. They are **not** Veeam or Commvault,
and we wrote them from the same assumptions as the connectors. Passing against them shows our code is
consistent from end to end, **not** that a real server will accept it.

A started job runs for about a minute, then succeeds. Stopping it leaves it failed.

## Tested

30 unit tests and the end-to-end, access-control, protection, connection and migration checks pass, all against
the simulators.
Capacity forecasts need seven days of real readings and say so until then.

## Not done or not proven

- **No real Veeam or Commvault server has been tried.**
- Commvault stop and retry are unverified; its job list uses a deprecated call.
- The job chart history in the sample organization is made up (`python backend/seed_history.py`).
- Local use only: see [SECURITY.md](SECURITY.md).

## Next steps

See [IMPLEMENTATION-ROADMAP.md](IMPLEMENTATION-ROADMAP.md).
