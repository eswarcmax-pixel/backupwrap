# Recovery and replica failover

Veeam only; Commvault recovery request formats are unverified. All of it is **refused** on anything but BackupWrap's
simulators until validated on a real server.

| Operation | Request | Permission | Connection switch (off by default) | Second person |
|---|---|---|---|---|
| Instant Recovery as a new copy | `POST /api/v1/restore/instantRecovery/vSphere/vm` (`Customized`) | `recovery.execute` | allow Instant Recovery | yes |
| Stop publishing | `.../vm/{mountId}/unmount` | `recovery.execute` | same | no |
| Failover now (snapshot replica) | `POST /api/v1/failover/failoverNow/vSphere/snapshot` | `dr.failover` | allow failover | yes |
| Undo failover | `.../undoFailover/vSphere/snapshot` | `dr.failover` | same | yes |
| Planned and permanent failover | `.../plannedFailover`, `permanentFailover` | `dr.failover` | same | yes |
| Failback: start, switch, commit, undo | `/api/v1/failback/.../vSphere/snapshot` (to the original VM) | `dr.failover` | same | yes |

Which replica state offers which of these is **our reading, not stated in the specification**, and is one of the first
things to check on a real server.

The copy always gets a new name and a disconnected network; the original machine is never overwritten. A point not
marked Clean can only be published with an antivirus scan that aborts on a finding. Success means Veeam reports the
mount or the replica state; what a person then verified is recorded separately in the Recovery Center, and an
unrecorded recovery counts as **not tested**.

## Not built

Volume and disk restores; database and application-item restores (the API has no operation that starts one); restore to original location; restore to another platform;
CDP replicas; SureBackup, virtual labs and application groups (no endpoints in the
specification); tape.

## File restore

On a restore point's page, for Windows machines on a **direct** Veeam connection with "allow Instant Recovery"
(`recovery.execute`). Simulators only until validated.

1. Opening mounts the point (`POST /api/v1/restore/flr`), with a reason; it unmounts itself after 30 idle minutes.
2. Folders are listed through `/api/v1/backupBrowser/flr/{sessionId}/browse`. Every folder opened is audited.
3. Restore puts chosen items back in place with `restoreType: Keep`, never overwriting, after a second person
   approves, and reports success only when the task ends in Success. A point with a malware mark cannot be restored from.

Only the person who opened a session can use it. Nothing is downloaded through BackupWrap. How item paths are formed
(`location`) is **our reading of the specification**, to be checked on a real server. Not built: Linux, restore to
another machine, overwrite, download, search and compare.
