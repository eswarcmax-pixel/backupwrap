# Implementation status

Updated 28 December 2026. **Nothing has been validated against a real Veeam or Commvault server.**

| Area | Implemented | Tested with | Not done |
|---|---|---|---|
| Direct connections, credential storage | yes, with key rotation | simulators (`direct_test.py`, `secrets_test.py`) | external security review |
| Remote collector | yes | simulators | |
| Read-only discovery, Veeam | jobs, sessions, managed servers, proxies, repositories, scale-out, protection groups, restore points | simulators | everything else in the API |
| Read-only discovery, Commvault | jobs, clients, MediaAgents, storage, policies, backup sets, subclients, plans, schedules | simulators | virtual machines, clusters, recovery points |
| Job operations | Veeam start, stop, retry, enable, disable; Commvault backup, suspend, resume, kill | simulators | |
| Roles, scopes, approvals, audit | yes | `backend/tests/iam_test.py` | SSO |
| HTTPS deployment | compose files and guide | a throwaway stack on Windows 11 | a real Linux VM and certificate |
| Database and configuration backup | yes, with systemd timers | restore drill on sample data | timers not run on Linux; off-host copies |
| Connection diagnostics, certificate expiry, server pages | yes | simulators | |
| 50 environments | partly | screens with 5,000 synthetic jobs; 50 connections to simulators | paged job list, incremental collection |

## Phases 4 to 12

"Simulator" means it works against BackupWrap's own simulator, which proves nothing about the vendor.

| Phase | Built (simulator) | Not built |
|---|---|---|
| 4 Jobs and onboarding | Job Center; Veeam VM job creation and clone; templates; Commvault subclient onboarding | other job types; Commvault client, VM and database onboarding |
| 5 Plans and policies | Veeam job settings, edit with read-back, drift, risk warnings; assign or remove a Commvault plan | creating or changing Commvault plans; impact simulation |
| 6 Infrastructure | Proxy, rescan and maintenance operations; Commvault auxiliary copy | component installation or upgrade; tape operations |
| 7 Recovery | Instant Recovery as a new copy; Veeam Windows file restore; Commvault file restore into a new folder; Recovery Center; recorded verification | database and application restores; Linux file restore on Veeam; SureBackup |
| 8 Replication and DR | snapshot replica failover, planned and permanent, failback; DR plans with versions, dry run, plan runs and recorded exercises | CDP replicas |
| 9 Cyber resilience | malware events, investigation notes, marked points, immutability, 3-2-1-1-0 | threat scanning, cleanroom, incident integration, evidence export |
| 10 Automation | retry/start rules with dry run and limits; public API v1 | workflow designer, ITSM and chat integrations, delegation, webhooks |
| 11 Administration | licenses and API versions as reported | SAML, certificate lifecycle for vendors, maintenance, diagnostics; OIDC is untested against a real provider |
| 12 Production readiness | CI workflow file (never run), earlier load measurements; System Health page | penetration test, image and dependency scans, UI audit, command palette additions, UAT |

**BackupWrap is not production ready.** Open gates: no real-server validation, no independent security review, no
deployment on a real Linux or Windows server, CI never run.

Real-server validation is blocked: it needs your authorization and an independent security review first.

## Commvault discovery (read-only)

63 of 217 listed operations are built (see COMMVAULT-FEATURE-CATALOG.md): job details, events, console alerts and alert
definitions; clients, groups, agents, instances, virtualization clients, access nodes and index servers; MediaAgents,
libraries, storage pools, policies, copies and deduplication databases; backup sets, subclients with content, plans and
what they protect; schedule policies and schedules. Unit and simulator tested; **not tried on a real CommServe**. Where an
API page shows only an XML sample, the JSON key names are assumed to match.

Not built: job advanced details, client hierarchy and additional settings, mount paths, data paths,
datacenters, clusters, VM groups and a schedule calendar. Health is not judged for any of them.

Virtual machines are listed by name, hypervisor and vendor, from `GET /v4/VirtualMachines` as the SDK reads it. The
reply names no id, so a machine is identified by hypervisor and name (a renamed or moved machine appears as a new one),
and being listed says nothing about whether it is protected. The SDK sends no paging parameter; whether a real CommServe
returns every machine in one reply is not known.

Lists are read whole. Details that take one request per object are read 500 parents per sync with 4 requests in flight
(`BACKUPWRAP_DETAIL_BUDGET`, `BACKUPWRAP_COLLECT_CONCURRENCY`), carrying on from a checkpoint; the Collection tab says
how far each category is. Something is marked as removed only after a whole pass has not seen it. A direct connection's
checkpoint is kept in the database; a site agent's is lost when it restarts.

Scale test with synthetic data (`scripts/scale_collection.py`, one CommCell): 10,000 clients, 20,000 subclients and
10,000 virtual machines were held within 5 syncs, storing each sync in 23 to 29 seconds; 20,000 jobs with 100,000
executions stored in 84 seconds. The inventory is paged, filtered and sorted on the server: with 50,001 objects a page of
50 is 26 to 48 KB and answered in 0.1 to 0.4 seconds (query time in the server process, without the network). The CSV
export stops at 100,000 rows and says so. Multiple CommCells were not tested.

## Commvault backup sets and subclients (C6A)

On a direct connection with operations allowed: incremental, full, differential, synthetic full and (databases only)
transaction log backup of a subclient, and a backup of a backup set. With configuration changes allowed and a second
person's approval: a new backup set on an application instance, and a new subclient (content and storage policy) in a
backup set, each read back before it is called confirmed. A backup is reported as started, never as done.

Built from Commvault's API pages (SP46) and Python SDK; **tried only on the simulator, so a real CommServe is never
offered them.** Not built: editing existing content, filters, schedules or plan association; deleting anything.

## Commvault plans and onboarding (C6B)

A plan can be assigned to or removed from an existing subclient (second person, read back). Backup Onboarding has a
Commvault path: a new subclient with a storage policy, or a plan for an existing subclient, saved as a draft without
touching the CommServe and sent only after approval. Requests follow Commvault's Python SDK; **simulator only**.

Not built: creating or changing plans and their retention or schedules (the SDK shows no `/Plan/{id}/sla`, and the API
documentation refused the fetch), adding or installing clients, virtual machine and database discovery, client groups.

## Commvault C6C to C9 (simulator only)

- **Jobs:** suspend, resume and kill (now recorded in the registry); the job is named and its outcome read back.
- **Storage policy:** run an auxiliary copy of all copies.
- **Recovery:** browse a subclient's backed-up files; restore chosen items into a new folder on the same client, after a
  second person approves, never overwriting. Reported as started.
- **Tape and IntelliSnap:** tape libraries are marked and their drives listed; a subclient shows whether IntelliSnap is on.

Not built, mostly because no verifiable request or listing was found: Data Aging (high risk; its request body is only
summarised in the SDK), retention and copy changes, a Lifecycle Center, database, virtual machine and application
recovery, restore to another client or in place, recovery point listing, storage arrays and snapshot inventory, tape
media, vaults and tape operations.

## Commvault completion sprint, first milestones (simulator only)

New read-only lists, each with the usual detail page, built from the reply parsing in Commvault's Python SDK: CommCell
users, user groups, roles and companies (names and ids only); workflows; key management servers; the licence (no codes
or serial numbers); replication, failover and recovery groups and recovery targets; DR backup destinations; operation
windows per client; MediaAgent index cache and power management. These names are visible to anyone who may view
infrastructure in BackupWrap. The listed total rose from 207 to 217 because ten SDK paths were added to the list.

Not built from the sprint brief:

- **C10:** replication lag and history, plan and group management, failover, failback, DR tests, CommServe DR backup
  status, options and execution.
- **C11:** all of it (threat scan, anomalies, security events, immutability, clean recovery). No verifiable interface
  was found.
- **C12:** user, role and security changes, sessions, permissions, audit trail, certificates, maintenance, diagnostics.
- **C13:** workflow definitions, history and execution, QCommand, native reports, alert rule changes.
- **C14:** per-capability drill-down screen, coverage history, XML versus JSON verification, real-server validation.
- **C1 to C9 gaps still open:** job streams and failed objects, mount and data paths, database and
  application discovery, schedule calendar, plan changes, subclient editing, most recovery types, Data Aging,
  retention, arrays, snapshots and tape media.
