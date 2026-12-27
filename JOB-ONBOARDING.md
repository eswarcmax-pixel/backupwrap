# Backup onboarding

**Protection → Backup Onboarding** creates a new backup job through the same operation queue as every other change:
permission (`jobs.create`), approval where an access policy asks for one, checks, one dispatch, then a read of the
new job that is compared with what was approved.

## What is offered

| | Veeam | Commvault |
|---|---|---|
| New backup job | VMware vSphere backup | not available |
| Why | `POST /api/v1/jobs` is documented in the REST 1.3-rev3 specification | Plan and subclient request formats have not been verified |
| On a real server | **refused** until validated | — |

A connection accepts new jobs only when it was added in BackupWrap, has operations enabled and "allow
configuration changes" ticked. Servers read through a collector's local file are not offered.

## The request

Server, virtual machines or containers (from `GET /api/v1/inventory/vmware/hosts`), repository (proxies automatic),
name, retention in restore points or days, daily or weekday schedule with retries, guest file indexing.

Checked before queuing: the repository and each workload belong to that server, the name is not already a job or
being created, and the request is unchanged since approval.

Not sent: application-aware processing (needs guest credentials), encryption, secondary destinations, GFS. The
backup server applies its defaults. Creating a job does not run it.

## Around the wizard

- **Drafts** and **History** (requested, result, detail).
- **Templates**: versioned; hold settings only, never a server, repository, workload or credential. Only the
  latest version is shown.
- **Without a known backup**: virtual machines whose name has no backup in what was read. A candidate to check,
  not proof that a machine is unprotected.

## Not built

Adding a workload to an existing job, assigning a Plan or policy, import, job types other than VMware, and any
Commvault onboarding. Use the vendor console.
