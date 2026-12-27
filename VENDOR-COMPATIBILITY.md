# Vendor compatibility

**No real Veeam or Commvault server has been connected. Compatibility is unverified for every release.**
Simulators only prove that BackupWrap works against what we wrote. Request details: [API-CAPABILITY-MATRIX.md](API-CAPABILITY-MATRIX.md).

Checked on 27 December 2026 against the operation catalogs in `backend/app/catalog/`, built from Veeam's REST
reference 1.3-rev3 (complete) and Commvault's 11.40 API library (paths only, not complete).

## Veeam Backup & Replication

| Information | Request | Contract | In BackupWrap |
| --- | --- | --- | --- |
| Server version | `GET /api/v1/serverInfo` | documented, Backup Administrator only | read if allowed |
| Jobs | `GET /api/v1/jobs/states` | documented | yes |
| Job and task sessions | `GET /api/v1/sessions`, `/{id}/logs`, `/{id}/taskSessions` | documented | yes |
| Repositories, scale-out, capacity | `GET …/backupInfrastructure/repositories/states`, `…/scaleOutRepositories` | documented | yes |
| Proxies, managed servers | `GET …/proxies/states`, `…/managedServers` | documented | yes |
| Protection groups | `GET /api/v1/agents/protectionGroups` | documented, Backup Administrator or Restore Operator | yes |
| Workloads, backups, restore points | `GET /api/v1/backups`, `/backupObjects`, `/restorePoints` | documented | yes |
| Infrastructure health | derived from the states above | no single health request used | partial |

The connector tries `x-api-version` 1.3-rev3 down to rev0. That an older server answers HTTP 400 is an assumption.
Releases before those revisions are not supported.

## Commvault

Three addresses, easily confused: the **CommServe** is the management server; **Command Center** is its web console;
the **REST API** is served by a web server, usually at `/commandcenter/api` or `/webconsole/api` on port 443.
BackupWrap needs the last one. Confirm the exact base path with the Commvault administrator.

| Information | Request | Contract | In BackupWrap |
| --- | --- | --- | --- |
| Sign-in | `POST /Login`, or an access token | documented | yes |
| Jobs, active and historical | `GET /Job` | marked deprecated; replacement method and path not documented | yes |
| CommServe version | `GET /CommServ` | **not in the API library** | tried, failure ignored |
| Clients | names taken from jobs; no list request confirmed | partial | from jobs only |
| Client groups | `GET /ClientGroup` | path listed, reply not verified | no (probe) |
| MediaAgents | `GET /MediaAgent` | path listed, reply not verified | no (probe) |
| Access Nodes | none found | missing | no |
| Backup sets, subclients | `GET /Backupset?clientId=`, `/Subclient?clientId=` | paths listed, replies not verified | names from jobs only |
| Plans | `GET /Plan` | path listed, reply not verified | no (probe) |
| Storage policies and copies | `GET /V2/StoragePolicy`, `…/{id}/Copy/{copyId}` | paths listed, replies not verified | no (probe) |
| Libraries, storage pools | no read request listed | missing | no |
| Deduplication databases | `GET /DDBInformation/{ddbStoreId}` | path listed, reply not verified | no |
| Recovery points | per-application browse requests only | no general contract | no |

**Needed to finish Commvault:** the API specification (Swagger or Postman export) of your release, or the output of
the read-only probe run in the pilot, which prints field names and types and never values:

```
python -m backupwrap probe --config config.json
```

## Resource discovery

Which Veeam resources need more than the Viewer role, and why Commvault discovery stops at clients:
RESOURCE-CATALOG.md.
