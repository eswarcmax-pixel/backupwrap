# Roadmap

Updated 27 December 2026. Order follows [AUDIT.md](AUDIT.md). Phases 1 and 2 are done locally (not on a production
system); phase 4 is partly done. Before phase 3 an independent security review is also required.

| Phase | Work | Done when |
|---|---|---|
| 0 | Inventory of vendor features and API operations | Done for Veeam; Commvault incomplete |
| 1 | Security findings: close sign-up, database isolation, encrypt two-factor secrets, demo password | Tests prove each |
| 2 | Deployment: TLS proxy, supported server layout, backup and tested restore, locked dependencies, CI | A second machine installs and restores it |
| 3 | Read-only pilot: one Veeam server, one CommServe (needs your authorization) | REAL-SERVER-VALIDATION.md filled in |
| 4 | Scale: server-side paging, collector separated, retention | Load test with 50 environments |
| 5 | Commvault depth: clients, MediaAgents, libraries, plans, storage policies, recovery points | Verified against the pilot |
| 6 | Job actions on agreed test jobs | Validated on real servers |
| 7 | Detail pages for the remaining resources; schedules, retention and task metrics | Coverage screen updated |
| 8 | Configuration: job and policy changes, with approval | Per-operation validation |
| 9 | Recovery operations, with approval | Per-operation validation |
| 10 | Replication, tape, malware and recovery assurance, where licensed | Per-operation validation |
| 11 | Single sign-on, vendor administration | |

**Depends on things outside BackupWrap:** a licensed lab or pilot environment for both vendors; a Commvault
API specification; an SMTP server for emailed reports; an identity provider for single sign-on.

Parts of phases 7 to 11 are built against simulators only; see [IMPLEMENTATION-STATUS.md](IMPLEMENTATION-STATUS.md) for what is missing.

## Resource discovery: still open

1. Commvault API definitions (blocks MediaAgents, plans, policies, libraries, DDB).
2. Tape, storage systems, gateway and guest interaction proxies, replica points, configuration backup status.
3. Server-side paging of the infrastructure and workload lists.
4. Dashboard filtering by vendor, server and time range.
5. Success rates and throughput per job, once real data shows which figures are reliable.
6. Scale test with large inventories of components and workloads per server.
