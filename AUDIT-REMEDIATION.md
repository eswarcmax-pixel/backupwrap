# Audit remediation

Tracker for the findings in [AUDIT.md](AUDIT.md). Branch: `remediation`. Nothing here has been checked by an
independent reviewer, and every test runs against the simulators on one Windows 11 computer with Docker Desktop.

| Finding | Severity | State | Commit |
| --- | --- | --- | --- |
| H1 Open sign-up and network probing | High | Fixed, tested locally | 70eed89 |
| H2 Application ran as the database superuser | High | Fixed, tested locally | 92d6671 |
| H3 No HTTPS or production deployment | High | Configuration built and tested locally; no real server yet | see below |
| H4 No database backup or restore | High | Built and restore rehearsed; scheduling is yours to set up | see below |
| H5 Nothing proven against real vendor servers | High | Open: needs an authorized read-only pilot | |
| M1 Second-factor secrets stored in the clear | Medium | Fixed, tested locally | 82943b0 |
| M2 Demo password in the repository | Medium | Fixed in current code; remains in history | cd54d96 |
| M3 In-memory rate limits, client address, lockout | Medium | Fixed, tested locally | see below |
| M4 Unpaged job list; job detail built every job | Medium | Partly: job detail fixed, list still unpaged | see below |
| M5 One process and pool for web and collection | Medium | Fixed: separate worker and pools (92d6671) | see below |
| M6 History never deleted | Medium | Partly: status history kept 365 days; audit log kept for ever | see below |
| M7 Stale screens after upgrade | Medium | Fixed, not automatically tested | see below |
| M8 No browser tests or CI | Medium | Open: workflow written, never run; no browser tests | see below |
| M9 Unpinned dependencies, no scanning | Medium | Partly: versions locked, npm audit clean; Python and image scans not run | see below |
| M10 No credential key rotation | Medium | Fixed, tested locally | 82943b0 |
| Low findings | Low | Webhook address now encrypted and masked (82943b0); others open | |

Baseline before any change (commit eaf186e): all six suites and 45 unit tests passed.
After the changes above: all suites and 48 unit tests passed.

## H1: open sign-up and network probing

- **Reproduced:** a newly registered account could create an organization and run the connection check against
  hosts inside the Docker network; `commvault:8443` was reported open with its certificate.
- **Cause:** anyone could register, organization owners could add connections, and any destination that was not
  loopback or link-local was accepted.
- **Fix:** registration by invitation only (after the first account); only platform administrators may add or
  check connections; destinations must be in an allowlisted network and on an approved port, otherwise refused;
  the check connects to the address it vetted (against DNS rebinding); webhooks go only to public addresses with
  no redirects; refusals are audited. Site agents apply their own allowlist.
- **Files:** `backend/app/{config,direct,alerts}.py`, `routers/{auth,org,connections}.py`,
  `migrations/010_platform_admin.sql`, `backupwrap/{common,managed,agent}.py`, `compose.yaml`.
- **Tests:** `tests/test_outbound.py`, `backend/tests/security_test.py`, `direct_test.py`.
- **Limits:** email addresses are not verified, so an invitation is as private as its link. Rate limits are still
  in memory (M3).

## H2: database superuser and partial isolation

- **Reproduced:** `DATABASE_URL` used the `backupwrap` superuser, which bypasses row security; policies applied
  only to restricted users.
- **Cause:** one account for provisioning, migration and runtime.
- **Fix:** roles `bw_migrator`, `bw_app`, `bw_worker`, `bw_backup`, `bw_report`, `bw_scoped`; only the one-shot
  `setup` service has the owner password; forced row security on every organization table, showing nothing
  unless an organization is named; named `system` context for cross-organization work; scheduled work moved to a
  separate `worker` service.
- **Files:** `backend/app/{db,setup,migrate,worker,deps,main,direct}.py`, `migrations/011_isolation.sql`,
  `compose.yaml`, `scripts/init_env.py`.
- **Tests:** `backend/tests/isolation_test.py` (17 checks against the database itself), and the API suites
  including cross-organization requests and organization switching.
- **Limits:** `users` and `session` have no row security (they belong to people, not organizations). `system`
  context is chosen by the program, so a flaw that runs arbitrary SQL as `bw_app` could set it; the rules defend
  against missing filters, not against SQL injection with full control. `bw_backup` and `bw_report` are created
  but no job uses them yet (H4).

## M1 and M10: secrets at rest and key rotation

- **Reproduced:** `users.totp_secret` and `alert_setting.webhook_url` held plain text.
- **Fix:** AES-256-GCM, bound to the owning user or organization; the key version is recorded; earlier plain
  values are encrypted at startup; retired keys can be listed until re-sealing is done; the webhook address is
  returned masked. Enrolling a second factor is refused without a key.
- **Tests:** `backend/tests/secrets_test.py` (includes a rotation that is rolled back), two-factor steps in
  `e2e.py`.
- **Limits:** the key is an environment value on the same host as the database. Keep a copy elsewhere, never with
  the database backups. No hardware or managed key store.

## M2: fixed demo password

- **Reproduced:** `backend/seed_demo.py` contained the password.
- **Fix:** taken from `BACKUPWRAP_DEMO_PASSWORD` or generated, written only to the ignored `DEMO-LOGIN.md`.
- **History:** the old value is still in earlier commits. History was not rewritten; that needs your decision.
  The existing local account's password was not changed: change it before anyone else can reach this install.
- **Secret scan:** a pattern search of the tracked files and history found no private key or cloud key. It is not
  a full secret scanner (M9).

## M3: rate limits, client address and lockout

- **Reproduced:** counts lived in the process; the client address was the connecting peer; ten wrong passwords
  from anywhere locked an account for five minutes.
- **Fix:** attempts counted in the database; limits per address, per account and address, and a much higher one
  per account; `X-Forwarded-For` believed only from `BACKUPWRAP_TRUSTED_PROXIES`; backup codes can be replaced;
  `python -m app.reset_access` for a locked-out person.
- **Files:** `backend/app/{security,net,reset_access}.py`, `routers/{auth,agents}.py`,
  `migrations/012_rate_limit.sql`, `Dockerfile.app`.
- **Tests:** `tests/test_client_address.py`, `backend/tests/auth_test.py`.
- **Limits:** an attacker with many addresses can still lock one account for an hour (100 attempts).

## H3: HTTPS and deployment

- **Reproduced:** the only way to run it was plain HTTP on 127.0.0.1.
- **Fix:** `compose.https.yaml` and `deploy/nginx.conf.template`; a Linux VM on the Windows Server host is the
  documented layout ([DEPLOYMENT.md](DEPLOYMENT.md)).
- **Evidence:** manual checks against a throwaway stack (listed in DEPLOYMENT.md). Not automated.
- **Limits:** never run on a server operating system, with a real certificate, or under load.

## H4: database backup and restore

- **Reproduced:** no backup or restore existed.
- **Fix:** `scripts/backup.py` (encrypted, checksummed, retention, age check, failure webhook, restore drill).
- **Evidence:** a drill restored every counted table and 52 isolation rules, opened an encrypted vendor credential
  and second factor (temporary test values), and failed with a wrong key. 17 seconds on sample data.
- **Limits:** nothing is scheduled or copied off the machine until you set that up; no point-in-time recovery.

## M4 to M9

- **M4:** one job is now read on its own (85 ms among 5,000), older runs open by id, and a job's audit entries are
  matched by id. **Open:** job list and dashboard paging (2 to 3 s and 5 MB at 5,000 jobs).
- **M5:** `worker` has its own process, account and pool of 15 connections for 10 collection threads.
- **M6:** the worker deletes job and health status history older than 365 days. **Open:** audit archiving.
- **M7:** a tab opened before an upgrade reloads once; a missing asset is a 404, not the start page.
- **M8:** `.github/workflows/ci.yml` exists but the repository has no GitHub remote, so it has never run. **Open:**
  browser smoke tests.
- **M9:** `backend/requirements.lock` (without hashes); `scripts/secret_scan.py` found nothing in files or history;
  `npm audit` reported 0 vulnerabilities. **Open:** `pip-audit`, static analysis and image scanning have not been
  run here (tools not installed); base images are pinned by tag, not digest.

## Phase 2 verification (27 December 2026)

All suites passed after the Phase 2 changes (52 unit tests). Invitation-only registration, outbound limits,
organization isolation, non-superuser roles, encrypted credentials and second factors, key rotation,
authorization and read-only refusal are each covered by those suites. H4: timers for daily backup and check are
now provided; installing them is still yours. M8 and M9 are unchanged: browser tests, CI and Python and image
vulnerability scans have **not** been run. No independent review has taken place.
