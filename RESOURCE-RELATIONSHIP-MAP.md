# Resource relationships

Only relationships the vendor's data states are stored. Each component link records the list it came from
(`via`), when it was last read (`seen`) and `verification: vendor-reported`. None has been compared with a
vendor console. Sites, vendors, servers and types in the Explorer are BackupWrap groupings, not relationships.

| From | To | Kind | Stated by |
|---|---|---|---|
| Proxy | Managed server | runs on | `proxies/states` `hostId` |
| Repository | Managed server | hosted on | `repositories/states` `hostId` |
| Repository | Scale-out repository | extent of | `repositories/states?sobrIdFilter=` |
| Mount server | Managed server | runs on | `mountServers` `id` (documented as the managed server's id) |
| WAN accelerator | Managed server | runs on | `wanAccelerators` `server.hostId` |
| Replica | Job | made by | `replicas` `jobId` |
| Job | Repository or client | uses | job record |
| Workload | Job | protected by | backup and object data (table `assignment`) |
| Restore point | Workload, repository, job | | `restorePoints` and its backup |

Not available: Commvault client to agent, backup set, subclient, plan, storage policy, copy, MediaAgent and DDB.
