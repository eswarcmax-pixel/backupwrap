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
([Docker's documentation](https://docs.docker.com/desktop/setup/install/windows-install/)). Choose one of:

1. A Linux virtual machine (Hyper-V) on that server, running Docker Engine and this compose file.
2. Running natively: PostgreSQL and Python 3.12 on Windows, the frontend built once with `npm run build`,
   then `uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 3000` with `PYTHONPATH` set to the
   repository folder and `STATIC_DIR` to `frontend/dist`, run as a service.

Either way, put an HTTPS reverse proxy in front, set `APP_URL` to the https address, and back up the database.

**Neither production layout has been built or tested yet.** That is Phase H work.
