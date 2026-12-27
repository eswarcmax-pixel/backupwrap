# Network requirements

BackupWrap connects **directly** to each backup server's REST API. No agent is installed on the backup servers.

## Firewall rules to request

| From | To | Port | Purpose |
| --- | --- | --- | --- |
| Administrators' networks | BackupWrap server | TCP 443 (80 redirects) | the web application |
| Management host | BackupWrap server | TCP 22 | administration of the Linux VM |
| BackupWrap server | each Veeam backup server | TCP 9419 | Veeam REST API |
| BackupWrap server | each Commvault web server | TCP 443, or the port its REST API uses | Commvault REST API |
| BackupWrap server | DNS and time servers | 53, 123 | name resolution, token and certificate validity |
| BackupWrap server | mail server, Teams or Slack webhook | 25 or 587, 443 | reports and alerts, if used |
| BackupWrap server | package and image registries | 443 | installation and upgrades only |

Nothing connects **from** a backup server to BackupWrap.

## Settings that limit where BackupWrap may connect

| Setting | Value for the pilot |
| --- | --- |
| `BACKUPWRAP_ALLOWED_NETWORKS` | the two servers only, for example `10.1.2.10/32,10.1.2.11/32` |
| `BACKUPWRAP_ALLOWED_PORTS` | the ports you opened (default `443,8443,9419`) |
| `BACKUPWRAP_ALLOWED_HOSTS` | the two names |

## Certificates

The name used in BackupWrap must be in the server's certificate. For a private or self-signed certificate
(Veeam's default), export the issuing certificate and paste it into **Add Server**. Verification cannot be
switched off in production.

## Reading a connection failure

| BackupWrap says | Usually |
| --- | --- |
| DNS failure | the server's DNS cannot resolve the name |
| Network unreachable | firewall or routing, or the address is not in an allowed network |
| Port unavailable | wrong port, API service stopped, or host firewall |
| TLS certificate invalid / expired | missing authority certificate, wrong name, or an expired certificate |
| Authentication rejected | wrong secret, locked or expired account |
| Insufficient permissions | the account's role cannot read that part |
| Rate limited / Server unavailable | the backup server's own limits or services |
