# BackupWrap documentation

As of 27 December 2026. Everything here has been run only against the included simulators.
Weaknesses are listed in [AUDIT.md](AUDIT.md).

## 1. What it is

One web application to monitor, and in a limited way operate, **Veeam Backup & Replication** and
**Commvault** across several sites, with one set of statuses, failures first, and each vendor's own terms.
It does not replace either console: restores and configuration stay there.

## 2. Architecture

```
Browser ── HTTP ──> web (FastAPI + React build) ──> PostgreSQL 17 <── worker (collector, schedules)
                                                                        │ HTTPS
                                          Veeam REST (9419) / Commvault web service <──┘
                    web <── outbound HTTPS only ── remote collector (optional, isolated sites)
```

| Part | Technology | Folder |
|---|---|---|
| Frontend | React 19, React Router, Tailwind CSS 4, Vite | `frontend/` |
| API, worker and database setup | Python 3.12, FastAPI, psycopg | `backend/app/` |
| Vendor connectors and remote collector | Python | `backupwrap/` |
| Database | PostgreSQL 17, schema `bw` | `backend/app/migrations/` |
| Simulators | Python | `simulators/` |
| API inventory tools | Python | `scripts/`, `backend/app/catalog/` |

Background work in the web process: the collector (every connection that is due, 60 s by default, backing
off to 15 minutes on failure and stopping after three refused sign-ins) and, each minute, operation expiry,
protection rules, alerts and scheduled reports.

### Code map (`backend/app`)

| File | Does |
|---|---|
| `main.py` | App, security headers, origin check, background loops |
| `deps.py`, `iam/` | Sign-in, roles, scopes, policies, route permissions |
| `routers/` | The API |
| `direct.py`, `vault.py` | Direct connections and their encrypted credentials |
| `inventory.py`, `protection.py`, `incidents.py`, `forecast.py` | What collected data becomes |
| `operations.py` | Life of a requested job action |
| `reports.py`, `export.py`, `delivery.py` | Reports and email |
| `terminology.json` | Screen names and vendor terms, shared with the frontend |

### Data

- **Access:** users, sessions, organizations, members, groups, roles, policies, approvals, service accounts,
  reviews, audit events.
- **Connections:** agents (collectors), connections, encrypted credentials, sites, sync log.
- **Collected:** servers, jobs, runs (`execution`), job events, components, capacity snapshots, health
  events, assets, recovery points, workloads.
- **Operating:** action requests, operation events, incidents, maintenance windows, objectives, violations,
  reports, saved views.

Everything belongs to an organization. A resource is identified by connection plus the vendor's own id,
never by name. A workload seen by two vendors stays two records unless someone links them.

## 3. Install and run (Docker Desktop)

1. Create `.env` next to `compose.yaml`:

   ```
   POSTGRES_PASSWORD=<long random letters and digits>
   BACKUPWRAP_CREDENTIAL_KEY=<32 random bytes, base64>
   ```

   Make the key with:

   ```powershell
   python -c "import base64,secrets; print(base64.b64encode(secrets.token_bytes(32)).decode())"
   ```

   Keep a copy of the key somewhere safe.

2. Start the app and the simulators:

   ```powershell
   python scripts/init_env.py
   ```

   ```powershell
   docker compose --profile agent up -d --build
   ```

3. Open http://localhost:3100. For a sample account and data:

   ```powershell
   python backend/seed_demo.py
   ```

Without `--profile agent` only the app and database start. All settings are in [DEPLOYMENT.md](DEPLOYMENT.md).

**Stop:** `docker compose --profile agent down` keeps the data. Adding `-v` deletes it.

## 4. Using it

| Screen | For |
|---|---|
| Dashboard | What needs attention now |
| Backup Jobs, Running Jobs | Failures first, filters, saved views, run history, logs, progress, bulk actions |
| Alerts | Acknowledge, resolve, maintenance windows |
| Protected Workloads, Restore Points, SLA Compliance | What is protected, how recently, against which objective |
| Backup Infrastructure, Backup Storage | Components, health, capacity and forecast (Veeam; Commvault shows clients) |
| Connected Servers | Add, check, sync, rotate credentials, disable, remove |
| Site Agents | Remote collectors |
| Feature Coverage | What is and is not supported, per connected server |
| Reports, Job History | Preview, export (CSV, Excel, PDF), schedule |
| Access section | Users, roles, policies, approvals, service accounts, sessions, reviews, two-factor |
| Integrations, Audit Log, Settings | Webhooks, audit trail, account and organization |

`Ctrl K` searches, `Ctrl B` hides the sidebar.

### Resource pages

Clicking a name opens its page. The address can be bookmarked and shared, and the open tab is part of it.

| Resource | Address | Links to |
|---|---|---|
| Component | `/app/infrastructure/:collector/:vendor/:component` | related components, jobs |
| Job | `/app/jobs/:collector/:vendor/:job` | runs, components |
| Run | `/app/job-executions/:collector/:vendor/:job/:run` | its job |
| Workload | `/app/protection/:asset` | jobs, restore points, storage |
| Restore point | `/app/recovery/:asset/:point` | workload, job, repository |
| Connected server | `/app/servers/:connection` | |

### Connect a server

**Connected Servers → Add Server**: vendor, address, sign-in, checks (DNS, port, certificate,
authentication, API version, permissions, discovery), discovery result, review, save. The checks only read.
Use a dedicated, least-privilege account. A self-signed certificate must be supplied; verification is not
switched off. Details: [ONBOARDING.md](ONBOARDING.md).

### Operate jobs

Off by default. It needs all of: `BACKUPWRAP_DIRECT_OPERATIONS=true` (or a collector started with
`--actions`), the connection in operations mode, a user whose role allows that action on that job, and an
account on the backup server that allows it. Some actions also need approval.

| | Veeam | Commvault |
|---|---|---|
| Built | start, stop, retry, enable, disable | backup, kill |

## 5. API

The browser uses `/api/...` with a session cookie; scripts use a service account (`Authorization: Bearer
bwsa_…`). Each route's permission is listed in `backend/app/iam/routes.py`; anything unlisted is refused.
Main groups: `auth`, `org` and `team`, `iam`, `approvals`, `connections`, `agents`, `jobs` and `actions`,
`infrastructure` and `storage`, `protection` and `recovery-points`, `incidents`, `report-center`, `coverage`,
`audit`, `health`. Interactive API documentation is switched off.

## 6. Security

Summary only; see [SECURITY.md](SECURITY.md), [IAM.md](IAM.md) and the findings in [AUDIT.md](AUDIT.md).
Passwords use scrypt; vendor credentials AES-GCM with a key outside the database; TLS to vendors is
verified; default-deny permissions; audit trail; isolation enforced by the database. **Keep it on your own
computer until HTTPS and backups exist (findings H3 and H4).**

## 7. Develop and test

```powershell
python -m unittest
python backend/tests/e2e.py
```

The other suites run inside the containers from a POSIX shell; see [TESTING.md](TESTING.md).
Frontend: `cd frontend`, then `npm run build`. Rebuild the running app with
`docker compose --profile agent up -d --build`.

To add an API route, list its permission in `iam/routes.py`. To change the database, add a numbered file in
`migrations/`; do not edit old ones. To rebuild the feature inventory, run `scripts/build_catalog.py`.

## 8. Troubleshooting

| Symptom | Look at |
|---|---|
| Server shows "Needs credentials" | No stored credential, or the key changed: enter it again |
| Certificate check fails | Supply the signing certificate in the wizard |
| Sign-in to the backup server refused | Collection stops after three tries; correct the credential |
| Screen will not load after an update | Refresh the page |
| Data marked stale | The collector has not read it recently: `docker compose logs web` |
| No capacity forecast | It needs seven days of readings |
