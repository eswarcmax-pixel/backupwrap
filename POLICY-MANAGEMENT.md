# Plans, schedules, retention and drift

**Protection → Plans & Schedules.** For Veeam, what BackupWrap calls a plan is the job's own settings, read from
`GET /api/v1/jobs` about every five minutes and again right after a change made here.

## What is there

- Every job's schedule, retention, repository and workloads; a page per job with compare and JSON export.
- Schedule view: a week worked out from daily settings (an estimate), next run as the server reports it, and jobs that
  start at the same time on the same repository.
- Changes seen between two reads, with origin **BackupWrap** (an edit made here shortly before) or **unknown**. A change
  is never attributed to a person: the backup server's audit is not read.
- Editing: preview with before and after and affected workloads; refused if the job changed since the preview; a second
  person must approve shorter retention, a different retention unit, turning the schedule off or removing a workload.
  Completed only when read back and matching. Sent only to the simulator until validated on a real server.

Retention locks, immutability and legal holds are never changed.

## Not built

Commvault Plans and schedule policies (formats unverified). Creating, deleting, assigning or disabling policies as
separate objects. Monthly and periodic schedule editing, GFS editing, maintenance and blackout windows, run forecasts.
Compliance states are in **SLA Compliance**; copy jobs are views in **Backup Jobs**.
