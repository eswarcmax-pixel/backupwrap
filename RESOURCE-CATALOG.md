# Resource catalog

Four separate things: **documented** (the vendor reference describes it), **built** (BackupWrap collects it),
**simulated** (tested against our own simulator, which proves nothing about the vendor) and **real** (seen
from a real server). Nothing is real yet.

## Identity

A resource is identified by organization, connected server (`agent_id`), vendor, type and the vendor's own id
(`type:id`). A rename keeps the id. A resource no longer returned by a complete read of its category is hidden,
not deleted: its health and capacity history stay, and it reappears under the same identity. Jobs, executions,
protected workloads and restore points are stored separately from each other.

## Veeam (REST 1.3-rev3)

| Resource | Source | Built | Simulated | Role that can read it |
|---|---|---|---|---|
| Managed server (vCenter, ESXi, Hyper-V, Windows, Linux) | `backupInfrastructure/managedServers` | yes | yes | Viewer and above |
| Backup proxy | `backupInfrastructure/proxies/states` | yes | yes | Viewer and above |
| Repository, extent | `backupInfrastructure/repositories/states` | yes | yes | Viewer and above |
| Scale-out repository | `backupInfrastructure/scaleOutRepositories` | yes | yes | Viewer and above |
| Protection group | `agents/protectionGroups` | yes | yes | Backup Administrator, Restore Operator |
| Mount server | `backupInfrastructure/mountServers` | yes | yes | Backup Administrator, Restore Operator |
| WAN accelerator | `backupInfrastructure/wanAccelerators` | yes | yes | Backup Administrator, Restore Operator |
| Replica | `replicas` | yes | yes | Backup Administrator, Restore Operator |
| License | `license` | yes | yes | Backup Administrator |
| Malware detection event (newest page only) | `malwareDetection/events` | yes | yes | Administrator, Security Administrator, Operator |
| Workload, restore point | `backups`, `backupObjects`, `restorePoints` | yes | yes | see PROTECTION.md |
| Guest interaction and gateway proxies, clusters, tape, storage systems and snapshots, object storage detail, replica points, configuration backup, security analyzer, services, server build | in the specification in part or in full | no | no | |

With a Viewer account, the rows that need more are reported as failed categories (permission), and everything
else is still collected. Grant more only if the pilot needs those rows.

## Commvault

| Resource | Built | Notes |
|---|---|---|
| Client computers | yes, from recent jobs only | A partial list: nothing is ever marked removed from it. |
| MediaAgents, client groups, plans, storage policies, libraries, pools, DDB, tape, arrays, subclients, schedules | **no** | **Blocked:** the response formats are not available. Export the API definitions or run `python -m backupwrap probe` on an authorized server. |
