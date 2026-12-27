# Implementation status

Updated 27 December 2026. **Nothing has been validated against a real Veeam or Commvault server.**

| Area | Implemented | Tested with | Not done |
|---|---|---|---|
| Direct connections, credential storage | yes, with key rotation | simulators (`direct_test.py`, `secrets_test.py`) | external security review |
| Remote collector | yes | simulators | |
| Read-only discovery, Veeam | jobs, sessions, managed servers, proxies, repositories, scale-out, protection groups, restore points | simulators | everything else in the API |
| Read-only discovery, Commvault | jobs and the clients they name | simulators | clients, MediaAgents, plans, storage, recovery points |
| Job operations | Veeam start, stop, retry, enable, disable; Commvault backup, kill | simulators | configuration, recovery, replication |
| Roles, scopes, approvals, audit | yes | `backend/tests/iam_test.py` | SSO |
| HTTPS deployment | compose files and guide | a throwaway stack on Windows 11 | a real Linux VM and certificate |
| Database and configuration backup | yes, with systemd timers | restore drill on sample data | timers not run on Linux; off-host copies |
| Connection diagnostics, certificate expiry, server pages | yes | simulators | |
| 50 environments | partly | screens with 5,000 synthetic jobs; 50 connections to simulators | paged job list, incremental collection |

## Resource discovery phase

| Item | Documented | Built | Simulator | Real server |
|---|---|---|---|---|
| Five further Veeam resource types | yes | yes | yes | **blocked** |
| Relationship source and time | n/a | yes | yes | **blocked** |
| Per-category collection results | n/a | yes | yes | **blocked** |
| Explorer, search, workload category filter | n/a | yes | yes | **blocked** |
| Commvault infrastructure beyond clients | **no** | no | no | **blocked** |
| Comparison with the native consoles | n/a | not started | n/a | **blocked** |

Real-server validation is blocked: it needs your authorization and an independent security review first.
