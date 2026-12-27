# Cyber resilience

**Intelligence → Cyber Resilience** shows what backup servers report. BackupWrap scans nothing.

- Veeam malware detection events (newest page per read), with vendor severity and state unchanged, and BackupWrap's own
  investigation state, assignee and append-only notes beside them.
- Restore points the vendor marks as anything but Clean. Instant Recovery of such a point requires a scan.
- Repository immutability as reported by repository type, which does not prove any particular point is immutable.
- 3-2-1-1-0 per workload. Off-site and verification errors are always **unknown**: nothing reports them here.

Not built: Commvault Threat Scan and anomaly findings (unverified formats), marking points clean or infected, YARA or
scan sessions, air-gap evidence, tape, cleanroom recovery, correlation into incidents, evidence export. Nothing is
changed or deleted in response to a detection.
