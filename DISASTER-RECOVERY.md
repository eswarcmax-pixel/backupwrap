# Disaster recovery plans

**Protection → Disaster Recovery.** A plan is an ordered list of typed steps (fail over a replica, recover a
workload, manual) with an RPO and RTO. Every save makes a new version. Reading needs `dr.view`, changing `dr.manage`,
both for the whole organization.

- **Dry run** only reads. A failover step is ready when the replica is reported Ready, the server was readable and
  the connection allows failover. A recovery step is ready when a restore point without a malware mark is within the
  RPO. Manual steps stay unknown, so a plan with one is never "ready".
- **Exercises** are recorded by a person with result, minutes and a note, against the version that was run. The plan
  shows whether it changed since and whether the RTO was exceeded. There is no readiness score.

Not built: running a plan, step dependencies or parallel groups, Commvault or vendor
orchestrator plans, the age of replica points.

## Runs

**Start run** takes a plan one step at a time, in order. A failover step is requested through the replica's own
operation (same permission, connection mode and second-person approval) and can be marked done only after the backup
server confirmed it. Recovery and manual steps are done by a person and recorded. Skipping or failing needs a reason.
Stopping a run undoes nothing. A finished or stopped run is added to the plan's history. Simulators only so far.
