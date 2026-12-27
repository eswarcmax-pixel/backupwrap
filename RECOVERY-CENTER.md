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

File, volume, disk, database and application restores; restore to original location; restore to another platform;
CDP replicas; SureBackup, virtual labs and application groups (no endpoints in the
specification); tape.
