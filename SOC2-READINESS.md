# SOC 2 readiness self-assessment

**This is not a SOC 2 report and does not make BackupWrap "SOC 2 compliant".** Only an independent CPA firm can
issue one, about an organization running a system, after examining how its controls are designed (Type I) and
how they operated over a period (Type II). This is our own reading of the Trust Services Criteria against the
code and configuration, on 27 December 2026, with simulator testing only.

States: **In place** (built and tested here), **Partial**, **Missing** (can be built), **Organization** (people and
process: no code can satisfy it).

## Security (common criteria)

| Criteria | Topic | State | Evidence or gap |
| --- | --- | --- | --- |
| CC1 | Control environment: ethics, oversight, roles, hiring | Organization | Nothing to assess: no policies, owner or training are recorded |
| CC2 | Communication | Partial | Security and deployment documents exist. No policy set, no customer-facing commitments, no way to report a vulnerability |
| CC3 | Risk assessment | Partial | [AUDIT.md](AUDIT.md) is one self-assessment. No risk register, owner or review cycle. Threat model not yet written |
| CC4 | Monitoring of controls | Missing | Tests are run by hand; no CI, no scheduled access review outside the app's own feature |
| CC5 | Control activities and policies | Organization | Written policies are needed for access, change, incident, vendor and data handling |
| CC6.1 | Logical access | In place | Default-deny permissions checked on the server; database isolation; separate database accounts |
| CC6.2, CC6.3 | Granting, reviewing and removing access | Partial | Invitations, roles, access reviews and session revocation exist. No password reset for a locked-out user (M3 step) |
| CC6.1 | Authentication | Partial | scrypt, 12-character minimum, password change that ends other sessions, TOTP, idle sign-out, organization can require a second factor. No breached-password check, no single sign-on; rate limits are in memory (M3) |
| CC6.6 | Boundary protection | Partial | Origin check, CSP and related headers, outbound allowlists. **No HTTPS deployment (H3)** |
| CC6.7 | Data in transit and at rest | Partial | Vendor TLS verified; secrets and credentials encrypted. Browser traffic is HTTP until H3; the database volume is not encrypted by the app |
| CC6.8 | Malicious or unauthorized software | Partial | Containers run unprivileged, read only, without Linux capabilities. No dependency or image scanning (M9) |
| CC7.1 | Vulnerability detection | Missing | No scanning, no patch cadence (M9) |
| CC7.2 | Security monitoring | Partial | Audit log plus JSON security events (failed sign-ins, rate limits, refused requests). Nothing collects or alerts on them |
| CC7.3 to CC7.5 | Incident response and recovery | Organization | No incident plan, contacts or rehearsal. The app's "incidents" are backup alerts, not security incidents |
| CC8.1 | Change management | Partial | Git history, migrations and tests. No required review, CI gate or release record (M8) |
| CC9 | Risk mitigation and vendors | Organization | No vendor list or assessment; no business continuity plan |

## Other criteria, if they are put in scope

| Criteria | State | Evidence or gap |
| --- | --- | --- |
| Availability (A1) | Missing | **No database backup or restore (H4)**; one host; health checks and automatic restart only; no capacity test |
| Confidentiality (C1) | Partial | Organization isolation and encrypted secrets. No data classification, and nothing is ever deleted (M6) |
| Processing integrity (PI1) | Partial | Operations are queued once, expire and are confirmed by observation. Not proven against real vendors (H5) |
| Privacy (P1 to P8) | Missing | Names, email addresses and IP addresses are stored with no notice, retention period or deletion on request |

## Fixed during this assessment

- A signed-in person can change their password; doing so ends their other sessions.
- Sign-ins left idle for 12 hours end (`BACKUPWRAP_IDLE_MINUTES`). An open dashboard refreshes itself, so it does
  not count as idle.
- Security events are written as JSON lines to the service log, including attempts against unknown accounts.
- Added `object-src 'none'`, opener and resource policies, a permissions policy, and HSTS when served over HTTPS.
- Containers are read only, drop all capabilities and cannot gain privileges; logs rotate (100 MB per service).

Tests: `backend/tests/soc_test.py`.

## What only you can do

1. Decide which criteria are in scope and who owns the controls.
2. Write and follow the policies: access, change, incident response, vendor management, retention, acceptable use.
3. Run the system in its real environment (host security, HTTPS, backups, monitoring) long enough to have evidence.
4. Engage an auditor for a readiness review, then a Type I, then a Type II over at least a few months.
