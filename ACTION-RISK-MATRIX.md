# Operations and their risk

Every operation goes through: request, authorization (role, access policy, approval where a policy asks for one),
capability and state check, queue with a 5 minute expiry, dispatch once, vendor acknowledgement, and a later read
of the backup server that confirms the effect. "Accepted" is never reported as success. One operation per job at
a time (stop excepted). Everything is audited.

| Operation | Vendor | Request | Risk | Permission | Connection mode | On a real server |
|---|---|---|---|---|---|---|
| Start / Backup Now | Veeam | `POST /api/v1/jobs/{id}/start` | routine | `jobs.start` | operations | offered, not yet validated |
| Backup Now | Commvault | `POST /Subclient/{id}/action/backup` (incremental) | routine | `jobs.start` | operations | offered, not yet validated |
| Stop / Kill | both | `…/stop`, `/Job/{id}/action/kill` | interrupts work | `jobs.stop` | operations | offered, not yet validated |
| Retry | Veeam | `POST /api/v1/jobs/{id}/retry` | routine | `jobs.retry` | operations | offered, not yet validated |
| Resubmit | Commvault | `/Job/{id}/action/resubmit` (unverified) | routine | `jobs.retry` | operations | **refused** |
| Enable, disable | Veeam | `…/enable`, `…/disable` | disable stops future protection | `jobs.enable`, `jobs.disable` | operations | offered, not yet validated |
| Active Full | Veeam | `…/start` with `performActiveFull: true` | heavy load | `jobs.full` | operations | **refused** |
| Full Backup | Commvault | subclient backup with `backupLevel=Full` | heavy load | `jobs.full` | operations | **refused** |
| Suspend, resume | Commvault | `/Job/{id}/action/pause`, `…/resume` | interrupts work | `jobs.suspend`, `jobs.resume` | operations | **refused** |
| Clone | Veeam | `POST /api/v1/jobs/{id}/clone` | changes configuration | `jobs.clone` | operations **and** "allow configuration changes" | **refused** |
| Create backup job | Veeam | `POST /api/v1/jobs`, then `GET /api/v1/jobs/{id}` to compare | changes configuration | `jobs.create` | operations **and** "allow configuration changes" | **refused** |
| Edit job (description, retention, daily time and days, retries, run automatically, workloads) | Veeam | `GET` then `PUT /api/v1/jobs/{id}`, then read back | changes configuration | `jobs.edit`; a second person for anything that removes protection | operations **and** "allow configuration changes" | **refused** |
| Proxy enable, disable | Veeam | `…/proxies/{id}/enable`, `disable` | disable affects backups; second person | `infrastructure.operate` | operations **and** "allow infrastructure operations" | **refused** |
| Repository and server rescan, scale-out maintenance | Veeam | `…/rescan`, `…MaintenanceMode` | maintenance on: second person | `infrastructure.operate` | same | **refused** |
| Instant Recovery (new copy, no network), stop publishing | Veeam | `…/instantRecovery/vSphere/vm` | publish: second person | `recovery.execute` | operations **and** "allow Instant Recovery" | **refused** |
| Failover now, undo failover | Veeam | `…/failover/…/vSphere/snapshot` | changes production; second person | `dr.failover` | operations **and** "allow failover" | **refused** |

"Refused": the connector neither offers nor sends it unless the server is one of BackupWrap's simulators.

Not implemented: delete, change priority, export of configuration, synthetic full, file and application restores,
restore to original location, failback, and any deletion of backup data. Verified job schemas for edit and create
exist in the Veeam specification; none is available for Commvault.
