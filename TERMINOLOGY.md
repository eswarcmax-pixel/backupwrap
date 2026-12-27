# Terminology

The words on screen are the ones Veeam and Commvault administrators already use. They live in one file,
[backend/app/terminology.json](backend/app/terminology.json), read by the server (`backend/app/terms.py`) and
the frontend (`frontend/src/terms.js`).

## Rules for new features

1. Take labels from the registry. Add the entry first if it is missing.
2. A vendor entity keeps the vendor's name, identifiers, status text and error text. Show them as received.
3. Leave a vendor's label empty when it has no such concept. Never map two different things to one entry
   (a MediaAgent is not a backup proxy; a Veeam job is not a Commvault job).
4. Name an operation by what it really does in that product, and say what it does before running it.
5. This applies to onboarding, provisioning, policies, recovery, decommissioning and automation too.

```js
term("job_run", "veeam")          // "Job Session"
actionLabel("stop", "commvault")  // "Kill"
```

Internal identifiers, routes and API fields do not change with labels: the screen called Alerts is still
`/app/incidents`.

## Supported versions

| Vendor | Version the labels and operations were written for |
|---|---|
| Veeam | Backup & Replication 13, REST API 1.3 (not yet tried on a real server) |
| Commvault | Platform Release 11 REST API (not yet tried on a real CommServe) |

Entries apply to these versions; there are no per-version variants yet.

## Screens

| Key | Label |
|---|---|
| `dashboard` | Dashboard |
| `jobs` | Backup Jobs |
| `running` | Running Jobs |
| `alerts` | Alerts |
| `workloads` | Protected Workloads |
| `restore_points` | Restore Points |
| `compliance` | SLA Compliance |
| `infrastructure` | Backup Infrastructure |
| `storage` | Backup Storage |
| `servers` | Connected Servers |
| `agents` | Site Agents |
| `reports` | Reports |
| `history` | Job History |
| `audit` | Audit Logs |

## Entities

An entry here is a word, not a feature. Many Commvault terms are registered for when that data is collected.

| Key | Unified | Veeam | Commvault | Where | Meaning |
|---|---|---|---|---|---|
| `backup_server` | Backup Server | Backup Server | CommServe | Connections | The server that runs the backup product and answers its API. |
| `commcell` | — | — | CommCell | Connections | Everything one CommServe manages. |
| `job` | Backup Job | Backup Job | Subclient | Job lists and details | A Veeam job is a saved configuration. Commvault reports individual jobs, so BackupWrap lists them by subclient and job type. |
| `job_run` | Job Session | Job Session | Job | Job details and history | One execution, with its own identifier. |
| `job_runs` | Job Sessions | Job Sessions | Jobs | Job details and history | Executions, newest first. |
| `job_run_id` | Run ID | Session ID | Job ID | Job details | The vendor's identifier of one execution. |
| `vendor_status` | Vendor status | Veeam status | Commvault status | Job details | The status exactly as the server sent it. |
| `vendor_message` | Vendor message | Session message | Pending reason | Job details | The server's own text, not rewritten. |
| `protected_workload` | Protected Workload | Protected Workload | Client | Workloads and jobs | The machine or data set being protected. |
| `restore_point` | Restore Point | Restore Point | Recovery Point | Workloads and recovery | A point in time that data can be restored from. |
| `restore` | Restore | Restore | Restore | Recovery | Returning data from a restore point. Not available in BackupWrap. |
| `managed_server` | Managed Server | Managed Server | — | Backup Infrastructure | A host added to Veeam Backup & Replication. |
| `backup_proxy` | Backup Proxy | Backup Proxy | — | Backup Infrastructure | Moves data between the source and the repository. Not the same as a MediaAgent. |
| `backup_repository` | Backup Repository | Backup Repository | — | Infrastructure and storage | Where Veeam stores backup files. |
| `scale_out_repository` | Scale-out Backup Repository | Scale-out Backup Repository | — | Infrastructure and storage | Several repositories used as one, made of performance, capacity and archive extents. |
| `protection_group` | Protection Group | Protection Group | — | Backup Infrastructure | Computers managed together for Veeam Agent backup. |
| `backup_copy_job` | — | Backup Copy Job | — | Jobs | Copies restore points to a second repository. |
| `instant_recovery` | — | Instant Recovery | — | Recovery | Starting a machine directly from its backup. |
| `replication` | Replication | Replication | Replication | Recovery | Keeping a ready copy of a machine. |
| `failover` | Failover | Failover | Failover | Recovery | Switching to the replica. |
| `failback` | Failback | Failback | Failback | Recovery | Returning to the original machine. |
| `client` | — | — | Client | Backup Infrastructure | A computer or application registered in the CommCell. |
| `client_group` | — | — | Client Group | Infrastructure | Clients managed together. |
| `media_agent` | — | — | MediaAgent | Infrastructure | Reads and writes storage and holds deduplication databases. Not the same as a Veeam backup proxy. |
| `cv_agent` | — | — | Agent | Jobs and infrastructure | Commvault software on a client for one kind of data. Not a BackupWrap Site Agent. |
| `instance` | — | — | Instance | Job details | One installation of an application protected by an agent. |
| `backup_set` | — | — | Backup Set | Job details | A grouping of subclients under an agent or instance. |
| `subclient` | — | — | Subclient | Job details | The content that one set of backup jobs protects. |
| `backup_plan` | Backup Plan | — | Backup Plan | Policies | Commvault's storage, schedule and retention settings applied together. |
| `storage_policy` | — | — | Storage Policy | Policies | Where backup data goes and how long it is kept. |
| `schedule_policy` | — | — | Schedule Policy | Policies | Schedules shared by several clients. |
| `storage_pool` | — | — | Storage Pool | Storage | Storage that plans write to. |
| `library` | — | — | Library | Storage | Disk, cloud or tape storage attached to MediaAgents. |
| `mount_path` | — | — | Mount Path | Storage | One location inside a disk or cloud library. |
| `ddb` | — | — | Deduplication Database | Storage | Index of stored data blocks. |
| `aux_copy` | — | — | Auxiliary Copy | Jobs | Copies data from the primary copy to another copy. |
| `access_node` | — | — | Access Node | Infrastructure | The machine that reads virtual machine or cloud data. |
| `job_controller` | — | — | Job Controller | Jobs | Commvault's view of current jobs. |
| `site_agent` | Site Agent | Site Agent | Site Agent | Connections | BackupWrap's own program at your site. It is not a Commvault agent or a Veeam Agent. |

## Operations

| Key | Unified | Veeam | Commvault |
|---|---|---|---|
| `start` | Start / Backup Now | Start: Runs the job now. It does not request an Active Full. | Backup Now: Starts an incremental backup of this subclient. |
| `stop` | Stop / Kill | Stop: Stops gracefully: machines being processed finish first, the rest are not processed. | Kill: Ends the job. A killed job cannot be resumed. |
| `retry` | Retry / Resubmit | Retry: Runs the job again for what failed in the last session. | Resubmit: Submits a new job with the same options. It does not continue the old job. |
| `enable` | Enable | Enable: Lets the job run on its schedule again. | — |
| `disable` | Disable | Disable: The job does not run until it is enabled. | — |
| `suspend` | Suspend | — | Suspend: Pauses a job so it can be resumed. *(not offered)* |
| `resume` | Resume | — | Resume: Continues a suspended job. *(not offered)* |
| `restore` | Restore | Restore: Returns data from a restore point. *(not offered)* | Restore: Returns data from a recovery point. *(not offered)* |

Commvault's Resubmit request is unconfirmed, and Kill has not been tried against a real CommServe
([API-CAPABILITY-MATRIX.md](API-CAPABILITY-MATRIX.md)). Veeam's graceful stop and retry behaviour is as Veeam describes it,
not observed here.

## What the registry does not cover yet

General screen text (buttons such as Save, explanations, settings) is written where it is used.
