# Real-server validation

**Status: not started. No real Veeam or Commvault server has been contacted.**

## Read-only pilot: one Veeam server, one CommServe

Before you begin (administrator):

1. Agree a time window and who watches the backup server.
2. Create a dedicated account on each. Veeam: the Backup Viewer role. Commvault: a view-only user. Do not use
   an administrator account.
3. Export the certificate authority of each server if it is private.
4. Set `BACKUPWRAP_ALLOWED_NETWORKS` to those two servers, and leave `BACKUPWRAP_DIRECT_OPERATIONS` off.
5. Enter the credentials yourself in **Add Server**. Never send them to anyone.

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
