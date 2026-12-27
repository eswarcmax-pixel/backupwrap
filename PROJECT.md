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

- **Monitoring:** dashboard with health, charts and a sortable job table; history, reports with CSV export, audit trail.
- **Operations:** start, stop and retry jobs, for owners and admins, with every request recorded.
- **Alerts:** Slack or Microsoft Teams webhook on failures and warnings.
- **Accounts:** organizations with a switcher, invitations, owner / admin / member roles, two-factor sign-in.
- **Design:** graphite and teal theme, own logo, collapsible sidebar, split sign-in pages.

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

| Check | Result |
|---|---|
| Agent signs in to both simulators over verified HTTPS and reads 7 jobs | Passed |
| Retry, start and stop through the app, on both products | Passed |
| End-to-end checks, including organization switching and isolation | Passed |
| Unit tests (13) | Passed |

One bug found and fixed through the simulators: Commvault gives each run a new ID, so a job lost its recent
history after being retried. Commvault jobs are now matched by name.

## Not done or not proven

- **No real Veeam or Commvault server has been tried.** Commvault actions are the least certain: they were
  written without checking the vendor's documentation.
- The chart history in the sample organization is made up (`python backend/seed_history.py`).
- The app is only reachable from this computer. Before anyone else uses it: HTTPS, a strong password
  (the current local one is simple), and a backup of the database.

## Next steps, in the order I suggest

1. Test read-only against one real Veeam and one real Commvault server: `python -m backupwrap check`.
2. Try job actions on a test job only.
3. Prepare a deployment others can reach.
