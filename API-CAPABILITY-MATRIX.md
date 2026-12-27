# Vendor API capabilities

**Nothing here has been run against a real Veeam or Commvault server.** "Documented" means the vendor's
reference says so; "simulated" means our own simulator accepts it, which proves nothing about the vendor.

## Veeam Backup & Replication (REST 1.3-rev0 to rev3)

Source: https://helpcenter.veeam.com/references/vbr/13/rest/

| Operation | Request | Status and limits |
|---|---|---|
| Sign in | `POST /api/oauth2/token` (password, refresh, client_credentials) | Documented. 15 minute tokens. |
| Version | `x-api-version` header, newest first | Revisions documented; falling back on HTTP 400 is our assumption. |
| Job states | `GET /api/v1/jobs/states` | Documented from a sample response. |
| Run history, logs, tasks | `GET /api/v1/sessions`, `/{id}/logs`, `/{id}/taskSessions` | Documented. |
| Start, stop, retry, enable, disable | `POST /api/v1/jobs/{id}/…` | Documented for 1.3-rev1 (start also rev2). |
| Suspend, resume | none | Not offered by the API. |
| Managed servers, proxies | `GET …/managedServers`, `…/proxies/states` | Documented. Roles: Backup Administrator, Operator, Restore Operator, Viewer. |
| Repositories, scale-out | `GET …/repositories/states`, `…/scaleOutRepositories` | Documented. GB assumed to be 1024³. |
| Protection groups | `GET /api/v1/agents/protectionGroups` | Documented; no health field. Needs Backup Administrator or Restore Operator. |

Workloads: whatever the server lists as jobs. Licensing requirements: not checked.

## Commvault (REST, SP46 reference)

Source: https://api.commvault.com/

| Operation | Request | Status and limits |
|---|---|---|
| Sign in | `POST Login` | Body documented; path as in vendor examples. Base URL differs by install. |
| Jobs | `GET /Job` | **Deprecated by Commvault.** Replacement paths not confirmed. |
| Start | `POST /Subclient/{id}/action/backup` | Seen in a vendor example. Incremental only. |
| Kill | `POST /Job/{jobId}/action/kill` | Listed in the [API library](https://docs.commvault.com/11.40/software/rest_api_api_library.html). Reply format not checked on a real server. |
| Resubmit | `…/resubmit` | **Unverified.** Not in the API library, so not offered on a real server. |
| Version | `GET /CommServ` | **Unverified.** Not in the API library. A failure only leaves the version unknown. |
| Logs, suspend, resume, enable, disable | suspend and resume are listed (`…/action/pause`, `…/resume`) | Not implemented. |
| Infrastructure | client computers seen in jobs | MediaAgents, libraries, pools, DDBs, capacity: **not implemented**. The reference site refused automated access, so response formats are unknown. |

To close that gap, run `python -m backupwrap probe` against a real server. It reads only and prints field
names and types, never values.

Permissions for every Commvault operation: not verified.

Sign-in methods and what is unconfirmed: ONBOARDING.md. Protection and recovery-point calls: PROTECTION.md.

## Discovery added for infrastructure (documented and simulated, not run against a real server)

`GET /api/v1/license`, `/api/v1/replicas`, `/api/v1/backupInfrastructure/mountServers`,
`/api/v1/backupInfrastructure/wanAccelerators`, `/api/v1/malwareDetection/events` (newest page). Roles:
RESOURCE-CATALOG.md. Each category is collected, recorded and failed on its own.
