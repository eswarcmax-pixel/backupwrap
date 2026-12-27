# Implementation status

Updated 27 December 2026. **Nothing has been validated against a real Veeam or Commvault server.**

| Area | Implemented | Tested with | Not done |
|---|---|---|---|
| Direct connections, credential storage | yes | simulators (`backend/tests/direct_test.py`) | credential-key rotation, external security review |
| Remote collector | yes | simulators | |
| Read-only discovery, Veeam | jobs, sessions, managed servers, proxies, repositories, scale-out, protection groups, restore points | simulators | everything else in the API |
| Read-only discovery, Commvault | jobs and the clients they name | simulators | clients, MediaAgents, plans, storage, recovery points |
| Job operations | Veeam start, stop, retry, enable, disable; Commvault backup, kill | simulators | configuration, recovery, replication |
| Roles, scopes, approvals, audit | yes | `backend/tests/iam_test.py` | SSO |
| Dedicated Windows Server install | documented only | not tested | build and test it |
| 50 environments | design only | not tested | load test, incremental collection |
