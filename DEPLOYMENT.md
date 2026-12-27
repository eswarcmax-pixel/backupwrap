# Deployment

## Settings

| Variable | Meaning |
|---|---|
| `DATABASE_URL` | PostgreSQL connection string |
| `APP_URL` | The address people open. `https://` turns on secure cookies |
| `BACKUPWRAP_CREDENTIAL_KEY` or `..._KEY_FILE` | 32 random bytes, base64. Without it no vendor credential is stored |
| `BACKUPWRAP_DIRECT_OPERATIONS` | `true` allows job operations on direct connections. Default off |
| `BACKUPWRAP_ALLOWED_NETWORKS` | Comma-separated CIDRs direct connections may reach. Set it in production |
| `BACKUPWRAP_POLL_SECONDS`, `BACKUPWRAP_SYNC_WORKERS` | 60 and 10 |
| `BACKUPWRAP_ALLOW_INSECURE_TLS` | Test laboratories only |

Make a key:

```powershell
python -c "import base64,secrets; print(base64.b64encode(secrets.token_bytes(32)).decode())"
```

Keep a copy of the key somewhere other than the database backups. Losing it means entering every vendor
credential again; having it together with a backup exposes them all.

## This computer (Docker Desktop)

Create the secrets once (existing values are kept, none is printed), then start the stack:

```powershell
python scripts/init_env.py
```

```powershell
docker compose --profile agent up -d --build
```

### Database accounts

| Account | Used by | Can |
| --- | --- | --- |
| `backupwrap` (owner) | the one-shot `setup` service only | create roles and migrate |
| `bw_migrator` | `setup` | own the tables and change the schema |
| `bw_app` | web | read and write one organization at a time |
| `bw_worker` | worker | the same, plus named work across organizations; no password hashes or sessions |
| `bw_backup` | backups | read everything, change nothing |
| `bw_report` | optional reporting | read a few tables of one organization; off unless `BW_REPORT_PASSWORD` is set |

Upgrading an earlier install: run `python scripts/init_env.py`, then start the stack. `setup` hands the
tables to `bw_migrator` itself.

### Who may register, and where the server may connect

| Setting in `.env` | Default | Meaning |
| --- | --- | --- |
| `BACKUPWRAP_ALLOWED_NETWORKS` | empty (no direct connections) | networks of the backup servers, CIDR, comma separated |
| `BACKUPWRAP_ALLOWED_PORTS` | `443,8443,9419` | ports that may be connected to |
| `BACKUPWRAP_ALLOWED_HOSTS` | empty (any name) | restrict to these names |
| `BACKUPWRAP_PLATFORM_ADMINS` | empty | email patterns, besides the first account, allowed to add servers |
| `BACKUPWRAP_OPEN_SIGNUP` | `false` | `true` lets anyone who can reach the app register; test machines only |
| `BACKUPWRAP_TRUSTED_PROXIES` | empty | your reverse proxy's address (CIDR); only then is `X-Forwarded-For` believed |
| `BACKUPWRAP_IDLE_MINUTES` | `720` | sign-ins unused this long end |

A site agent has its own `BACKUPWRAP_ALLOWED_NETWORKS` for servers it is told to manage.

### Someone is locked out

After confirming who they are:

```powershell
docker compose exec web python -m app.reset_access person@example.com --password
```

Use `--two-factor` for a lost authenticator. Their sign-ins end and it is audited.

### Changing the encryption key

1. Move the current value to `BACKUPWRAP_CREDENTIAL_KEY_PREVIOUS` and put a new one in
   `BACKUPWRAP_CREDENTIAL_KEY`.
2. `docker compose up -d` (the web service seals everything with the new key as it starts; to run it by
   hand: `docker compose exec web python -m app.rotate_keys`).
3. When that reports nothing unreadable, remove the previous key.

If the key is lost: vendor credentials must be entered again, people use a backup code and set up their
second factor again, and webhook addresses must be re-entered.

## A dedicated Windows Server

**Docker Desktop is not supported on Windows Server**
([Docker's documentation](https://docs.docker.com/desktop/setup/install/windows-install/)).

**Recommended: a Linux virtual machine on Hyper-V**, running Docker Engine and these compose files. It is the
layout everything here was built and tested as (Linux containers), with one set of files and one upgrade path.
Running PostgreSQL, the web app and the worker natively on Windows is possible but is **not provided or
tested**: there are no service definitions, and the isolation setup and backup scripts assume the containers.

### Virtual machine

- 4 vCPU, 8 GB memory, 100 GB disk to start. These are estimates; measurements so far are in
  [PERFORMANCE-TEST-REPORT.md](PERFORMANCE-TEST-REPORT.md).
- A supported Linux server release, Docker Engine with the compose plugin, Python 3 for the backup script,
  automatic security updates, time synchronised.
- Store the VM disk on an encrypted volume (BitLocker on the host).

### Network

| Direction | Allow |
| --- | --- |
| In | TCP 443 (and 80, which only redirects) from the networks your administrators use; SSH from a management host |
| Out | each Veeam server (usually 9419), each Commvault web service (443 or 8443), your mail and webhook services |

Everything else stays closed. The database is never published.

### Install

1. Copy the project to `/opt/backupwrap`, then `python3 scripts/init_env.py`.
2. In `.env` set `BACKUPWRAP_HOSTNAME` to the name people will type, and `BACKUPWRAP_ALLOWED_NETWORKS`.
3. Put the certificate chain and key in `certs/fullchain.pem` and `certs/privkey.pem` (from your own
   certificate authority or a public one; readable by root only). Renew them and then
   `docker compose -f compose.yaml -f compose.https.yaml restart proxy`.
4. Start:

   ```
   docker compose -f compose.yaml -f compose.https.yaml up -d --build --wait
   ```

5. Open the site at once and register: the first account becomes the platform administrator.
6. Set up backups: [BACKUP-AND-RECOVERY.md](BACKUP-AND-RECOVERY.md).

The containers restart with the machine (`restart: unless-stopped`; enable the Docker service).

### Upgrade and roll back

1. `python3 scripts/backup.py run`, and note the version (`git rev-parse --short HEAD`).
2. Get the new version, then run the `up -d --build --wait` command above. `setup` applies database changes first;
   the web app does not start if that fails.
3. To roll back, check out the noted version. Database changes are not reversed automatically: if the new
   version added any, restore the backup from step 1.

### Troubleshooting

| Symptom | Look at |
| --- | --- |
| Site does not load | `docker compose ps`; `docker compose logs proxy web --since 10m`; certificate files in `certs/` |
| `web` keeps restarting | `docker compose logs setup web`: a failed database change or a missing value in `.env` |
| Data is stale | `docker compose logs worker`; the server's page, Synchronization history and Diagnostics tabs |
| Cannot sign in after moving servers | the clock, and that `BACKUPWRAP_HOSTNAME` matches the address typed |
| A backup fails | `journalctl -u backupwrap-backup` |

### What was tested

On 27 December 2026, on Windows 11 with Docker Desktop, as a separate throwaway stack with a self-signed
certificate: HTTPS with HSTS, the redirect from HTTP, secure cookies, a forged `X-Forwarded-For` being ignored,
and a request for another host name being dropped. A second throwaway stack on 27 December 2026 was installed clean, upgraded to a version that
adds a database column and rolled back to the older code; data stayed and HTTPS answered each time. **Not tested:** a Linux VM on Windows Server, a certificate
from a real authority, the firewall rules, or behaviour under load. The test used the nginx 1.30 image already
on that computer; a new server downloads the current `nginx:stable-alpine`.
