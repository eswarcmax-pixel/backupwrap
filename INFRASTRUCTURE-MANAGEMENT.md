# Infrastructure, storage, capacity and dependencies

## Operations (Veeam only)

On a component's page, when the connection has "allow infrastructure operations" (separate from job and configuration
modes, off by default) and the caller holds `infrastructure.operate`.

| Operation | Request | Confirmed by | Second person |
|---|---|---|---|
| Disable proxy | `POST /api/v1/backupInfrastructure/proxies/{id}/disable` | proxy states | yes |
| Enable proxy | `.../proxies/{id}/enable` | proxy states | no |
| Rescan repository | `.../repositories/rescan` | the returned session | no |
| Rescan server | `.../managedServers/{id}/rescan` | the returned session | no |
| Scale-out maintenance mode on | `.../scaleOutRepositories/{id}/enableMaintenanceMode` | the returned session | yes |
| Scale-out maintenance mode off | `.../disableMaintenanceMode` | the returned session | no |

All are **refused** on anything but BackupWrap's simulators until validated on a real server. An operation that cannot
be confirmed ends as `unknown`, never as completed.

Not built: adding, editing, removing, installing or upgrading any infrastructure; evacuating or moving backups; sealed
mode. No command execution.

## Storage, MediaAgent, DDB

Repositories and libraries, MediaAgents and DDBs keep their read-only pages with capacity, relationships and history.
No Commvault storage operation is offered: the request formats are unverified. Nothing moves or deletes backup data.

## Tape

Not available. The approved Veeam REST specification has no tape endpoints and no verified Commvault tape schema is
available. No tape media can be read, erased or overwritten through BackupWrap.

## Capacity and dependencies

Capacity forecasts are estimates from BackupWrap's daily samples, shown as such; logical backup size and physical
capacity are kept apart. Dependencies are only the relationships the vendor reports, plus, before a repository
operation, the jobs whose settings write to it. No path is inferred.
