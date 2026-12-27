# Threat model

Written by the developers of the application, not by an independent reviewer.

## What is worth protecting

1. Vendor service-account credentials: they can read, and with operations on can start and stop, backup jobs.
2. Accurate status: someone trusting a false "success" is exposed.
3. Inventory: names of servers, workloads and repositories help an attacker plan.
4. Accounts, sessions, second-factor secrets; the audit log.

## Trust boundaries

| Boundary | Controls |
|---|---|
| Browser to server | TLS (HTTPS layout), session cookie (HttpOnly, SameSite, Secure), Origin check, CSP |
| Server to backup servers | outbound allowlist, verified certificates, read-only mode enforced in the HTTP layer |
| Remote collector to server | outbound only, hashed revocable token |
| Application to database | ordinary roles, forced row security, owner password only in `setup` |
| Host | **everything**: whoever controls it has the key, the database and the stored accounts |

## Threats

| Threat | What stands in the way | What remains |
|---|---|---|
| Stranger registers and probes the network | invitation only; platform administrators; allowlists | an invitation link is a bearer secret; emails unverified |
| Password guessing | scrypt, limits per address and account, second factor | many addresses can lock one account for an hour; no breached-password check |
| Stolen session | idle and absolute expiry, revocation, step-up for sensitive changes | a stolen cookie works until then |
| One organization reads another's data | permission checks and row security | `users`, `session` are shared; SQL injection could claim system work |
| Server-side request forgery | allowlisted networks and ports, vetted address used, no redirects | anything inside an allowed network on an allowed port is reachable by a platform administrator |
| Stolen database or backup | secrets encrypted with a key held outside; backups encrypted to an offline key | names and history are readable in a stolen live database |
| Compromised application server | least-privilege vendor accounts, separate operations switch | **credentials can be decrypted; this is not defended** |
| Malicious dependency or image | locked versions, unprivileged read-only containers | no scanning or signature checks yet |
| Insider rewrites history | audit log is append-only to the application | the database owner can change it; not sent elsewhere |
| Vendor server sends hostile data | values are escaped; exports neutralise spreadsheet formulas | parsers have not been fuzzed |

## For an independent reviewer

Start with [SECURITY.md](SECURITY.md), [ARCHITECTURE.md](ARCHITECTURE.md), [IAM.md](IAM.md),
[AUDIT-REMEDIATION.md](AUDIT-REMEDIATION.md), `backend/app/migrations/011_isolation.sql`, `deps.py`,
`direct.py`, `vault.py` and `backupwrap/common.py`.
