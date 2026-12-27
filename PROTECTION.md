# Protection, recovery points and compliance

## Protection states

The first rule that applies wins (`backend/app/rules.py`).

| State | When |
|---|---|
| Stale | The backup server has not been read successfully for 15 minutes, or its agent is offline. |
| Protection disabled | Every job that includes the workload is disabled. |
| Backup failed | A job's latest run failed and there is no recovery point data to judge, or the objective is still met. |
| Unknown | Recovery points are not collected (Commvault), or no objective applies. |
| No recovery point | The server lists the workload but reports no recovery point for it. |
| RPO breached | The newest recovery point is older than the objective. |
| At risk | No current job includes it; the newest point is marked suspicious or infected; a run had warnings; or the point is past 80% of the objective. |
| Healthy | A recovery point exists within the objective. |

Imported machines (CSV) are **Unprotected** only when no discovered workload has the same name and every
relevant backup server was read completely within the last hour. Otherwise they are **Unknown**.
Vendor job statuses are stored and shown separately from these states.

## Identity

A workload is identified by agent, vendor and the vendor's platform and object id. Names never merge
workloads; an administrator links an imported machine to a discovered one.

## Formulas

| Figure | Numerator ÷ denominator |
|---|---|
| Coverage | protected ÷ (protected + unprotected + no recovery point + disabled); unknown and stale excluded |
| RPO compliance | workloads with a point within their objective ÷ workloads that can be judged |
| Recovery point availability | workloads with a point ÷ workloads whose points are collected |
| Success rate | successful or warning runs ÷ finished runs (success, warning, failed) |
| Mean duration | sum of (end − start) ÷ finished runs that report both |
| Time in violation | overlap of each violation with the period, never past now |
| Missed intervals | whole objective intervals between consecutive points beyond the first |

Percentages are rounded down to one decimal. Periods are whole local days in the chosen time zone, so a day
can be 23 or 25 hours at a daylight saving change. Daily history starts when BackupWrap first records it.
A violation opens when an objective is seen to be missed and closes only when it is seen to be met.

## Objectives

Platinum (4 h), Gold (12 h), Silver (24 h) and Bronze (72 h) are editable starting points; none applies until
assigned. The most specific assignment wins: workload, criticality, type, site, organization default.
They never change anything on a backup server.

## Reports and delivery

22 templates, exported as CSV, Excel or PDF. Schedules (daily, weekly, monthly, every n days) send the last
complete period to organization members only, once per period, with up to three attempts. Set `SMTP_HOST` and
`SMTP_FROM` (and usually `SMTP_USER`, `SMTP_PASSWORD`) in `.env`; without them deliveries are recorded as
"Not sent". Real email delivery has not been tested against a mail server.

## API capability matrix

| Need | Veeam (REST 1.3-rev3) | Commvault |
|---|---|---|
| Protected objects | `GET /api/v1/backupObjects` | Client computers seen in recent jobs only |
| Job of an object | `GET /api/v1/backups` (`jobId`) | From the job summary |
| Recovery points | `GET /api/v1/restorePoints?backupObjectIdFilter=` | Not collected: no verified documentation |
| Repository of a point | from its backup (`repositoryId`) | Not collected |
| Malware status | `malwareStatus` | Not collected |
| Retention, immutability, copies | Not collected | Not collected |

The Veeam paths and field names come from the documentation pages, read as summaries. The array wrapper of
`backupObjects` is assumed to be `data`. None of this has run against a real server.

## Not implemented

- Restores and provisioning (deliberately).
- Actual RTO, throughput, availability over time.
- Site-level access restrictions: every member of an organization sees all of its sites.
- Inventory sources other than CSV; automatic duplicate alerts (same names are only listed).
- Very large estates: at most 2,000 Veeam objects per server, 100 points each.
