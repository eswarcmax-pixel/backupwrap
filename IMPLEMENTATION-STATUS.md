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
| Database backup and restore | yes | restore drill on sample data | scheduling and off-host copies |
| 50 environments | partly | screens measured with 5,000 synthetic jobs | paged job list, collection load test, incremental collection |
