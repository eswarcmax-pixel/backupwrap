# BackupWrap: application audit

27 December 2026, at commit `67b865c`. Audited by the same assistant that wrote much of the code, so it is
**not an independent review**. Get one before holding real credentials.

## Verdict

A working, tested **prototype**. It is **not ready for production** and not yet for a pilot with real
servers until the High findings are fixed. **It has never been connected to a real Veeam or Commvault server.**

| Area | State |
|---|---|
| Works end to end against our simulators | Yes |
| Works against real vendor software | Unknown: never tried |
| Vendor feature coverage | Small. Veeam 19 of 704 API operations; Commvault 4 of 202 listed |
| Access control | Strong for this stage |
| Deployment for others | Not built or tested |
| 50 environments | Not tested |

## What was checked

| Check | Result |
|---|---|
| Unit tests (`python -m unittest`) | 45 passed |
| End to end, access control, protection, connections, direct connections, migration | all six passed |
| Detail pages and coverage screen, in a browser | opened and worked; not automated |
| `npm audit --omit=dev` | 0 vulnerabilities |
| Live probes on the local install | anonymous request 401; other-origin POST 403; open sign-up and network probing confirmed (H1) |
| Code read | sign-in, sessions, request guard, credential vault, database layer, outbound requests, exports, webhooks, deployment files |

**Not checked:** Python dependency vulnerabilities (no scanner installed), penetration testing, load,
accessibility, small screens, other browsers, and most route handlers line by line.

## Findings

### High: fix before any pilot

**H1. Anyone who can reach the app can create an account and probe the internal network.**
Sign-up is open, a new account can create an organization, and as its owner can run the server check
against any private host and port. In the probe, a fresh account learned that `commvault:8443` was open
with a self-signed certificate. Loopback, link-local and the app's own database are refused.
*Fix:* turn sign-up off after the first account (invitations only), and require
`BACKUPWRAP_ALLOWED_NETWORKS` before direct connections work.

**H2. The database does not isolate organizations.** The app connects as a PostgreSQL superuser. Row-level
security covers 21 tables and only for members with limited scope; otherwise separation depends on every
query filtering by `org_id`. The tests check isolation on the main paths, not every query.
*Fix:* connect as an ordinary role and apply row-level security to every organization table for every request.

**H3. No HTTPS or production deployment.** The app is published on 127.0.0.1 over HTTP. There is no reverse
proxy configuration, no HSTS, and Docker Desktop is not supported on Windows Server.
*Fix:* build one supported layout (Linux VM with a TLS proxy) and test it.

**H4. No database backup or restore.** Nothing takes a backup, and restore has never been rehearsed. The
credential key in `.env` is the only copy: losing it means re-entering every vendor password.
*Fix:* scheduled `pg_dump`, a tested restore, and the key stored separately.

**H5. Nothing is proven against real vendor software.** The simulators were written from the same
assumptions as the connectors. Request shapes, permissions, paging and error formats may all differ.
*Fix:* a read-only pilot following [REAL-SERVER-VALIDATION.md](REAL-SERVER-VALIDATION.md).

### Medium

| # | Finding | Fix |
|---|---|---|
| M1 | Two-factor secrets are stored unencrypted | Encrypt them as vendor credentials are |
| M2 | A default demo password is written in `backend/seed_demo.py`, which is committed | Generate it; change it before pushing anywhere |
| M3 | Rate limits live in memory and use the connecting address, so behind a proxy everyone shares one limit; 10 wrong passwords lock an email out for 5 minutes | Read the address from a trusted proxy; limit per address and email together |
| M4 | `/api/jobs` returns every job and is polled every 10 seconds; job detail builds all jobs to find one | Page and filter on the server |
| M5 | 10 collector workers and all web requests share 10 database connections, in one process | Separate the collector; size the pool; load test 50 environments |
| M6 | `job_event`, `health_event` and `audit_event` are never deleted | Set retention, archive the audit trail |
| M7 | After an upgrade, an open browser tab fails to load screens until refreshed (seen during this audit) | Reload once when a screen's file is missing |
| M8 | No automated browser tests and no CI | Add a smoke test per screen and run all suites on every change |
| M9 | Python dependencies are version ranges, so builds differ over time; no vulnerability scan | Lock versions; add `pip-audit` |
| M10 | The credential key cannot be rotated | Add re-encryption under a new key |

### Low

- A job's **Audit** tab matches entries by job name within the latest 500, so it can miss entries or show
  another job's with the same name.
- A run's page finds only the latest 50 runs of a job.
- Email addresses are not verified at sign-up.
- The alert webhook address, itself a secret, is stored in plain text.
- `ROADMAP.md` and parts of `PROJECT.md` had gone stale (rewritten with this audit).

## What is done well

- Every signed-in route must be listed with a permission, otherwise it is refused; a test calls each one
  without a session and without a role.
- Roles, scopes, deny policies, approvals and an audit trail the app cannot rewrite.
- Vendor credentials are AES-GCM encrypted, bound to one connection and address, never returned by the API,
  and unreadable by the restricted database role.
- TLS is verified; the destination is checked on the address actually connected to.
- Read-only by default: direct connections cannot change anything unless an administrator turns it on.
- scrypt passwords, one-time two-factor codes, `HttpOnly` cookies, origin check, strict content policy.
- Spreadsheet formula injection is neutralised in exports; webhooks are limited to Slack and Teams hosts.
- Missing vendor data is shown as unknown, not as healthy.

## Gaps against what was asked for

**Feature parity.** Of 64 features listed, 46 need the vendor console, 10 are monitoring only, 6 are
unverified and 2 partly supported. See [FEATURE-PARITY-MATRIX.md](FEATURE-PARITY-MATRIX.md) and the
**Feature Coverage** screen. Missing entirely: job configuration, restores, replication and failover, tape,
malware and recovery assurance, licensing, vendor administration. Vendor licensing and version limits have
not been researched.

**Commvault is much shallower than Veeam.** Jobs and the clients they name; no MediaAgents, storage, plans
or recovery points. The inventory of its API is incomplete (the vendor's API site refuses automated
access; an exported specification or Postman collection from you would close this).

**Detail pages.** Six resource types have their own page: component (server, proxy, repository, scale-out,
protection group, client), job, run, workload, restore point, connected server. Incidents, agents, sites,
users, groups, roles, policies, approvals and reports do not. Pages show only what is collected, so there
are no schedules, retention, task-level metrics or configuration.

**Other.** No single sign-on. No dedicated Windows Server install. Email delivery needs an SMTP server.

## Recommended order

1. H1, H2, M1, M2: close the security findings.
2. H3, H4: a deployable, backed-up installation.
3. H5: read-only pilot against one Veeam server and one CommServe.
4. Only then widen vendor coverage, starting with what the pilot shows matters.

The phases are in [ROADMAP.md](ROADMAP.md).
