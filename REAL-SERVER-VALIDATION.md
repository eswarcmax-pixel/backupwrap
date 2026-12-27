# Real-server validation

**Status: not started. No real Veeam or Commvault server has been contacted.**

## Read-only pilot: one Veeam server, one CommServe

Before you begin (administrator):

1. Agree a time window and who watches the backup server.
2. Create a dedicated account on each. Veeam: the Backup Viewer role. Commvault: a view-only user. Do not use
   an administrator account.
3. Export the certificate authority of each server if it is private.
4. Set `BACKUPWRAP_ALLOWED_NETWORKS` to those two servers only (for example `10.1.2.10/32,10.1.2.11/32`),
   and leave `BACKUPWRAP_DIRECT_OPERATIONS` off.
5. Deploy over HTTPS ([DEPLOYMENT.md](DEPLOYMENT.md)), take a backup and pass a restore drill
   ([BACKUP-AND-RECOVERY.md](BACKUP-AND-RECOVERY.md)).
6. Have the platform administrator (the first account) enable two-factor sign-in.
7. Enter the credentials yourself in **Add Server**. Never send them to anyone.

Record for each server:

| Check | Veeam | Commvault |
|---|---|---|
| Product version | | |
| All validation checks pass | | |
| Job count and names match the native console | | |
| Latest result of 10 sampled jobs matches | | |
| Repositories and proxies match (Veeam) | | not collected |
| Parts reported as not readable | | |
| Vendor audit log shows only sign-in and reads | | |
| Account not locked after a deliberately wrong password | | |

Known questions to answer: Veeam revision negotiation; whether the Backup Viewer role can read every list;
whether `GET /Job` still works on the CommServe release; the field names of the Commvault token renewal and
`GET /CommServ` replies.

Do not switch on operations until the read-only pilot has passed.

## Stop the pilot if

- the vendor audit log shows anything other than sign-in and reads;
- the service account is locked or the backup server slows noticeably;
- credentials or certificate errors appear anywhere in BackupWrap's logs or screens.

To stop: pause the connection, or `docker compose stop worker` (nothing is read while it is stopped); then disable
the service account on the backup server.

## Authorization

Written approval from the owner of each backup server, naming who, when and which servers:

| Server | Approved by | Date | Window |
|---|---|---|---|
| | | | |
