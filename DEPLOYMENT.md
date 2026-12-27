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

Put `POSTGRES_PASSWORD` and `BACKUPWRAP_CREDENTIAL_KEY` in `.env`, then:

```powershell
docker compose --profile agent up -d --build
```

## A dedicated Windows Server

**Docker Desktop is not supported on Windows Server**
([Docker's documentation](https://docs.docker.com/desktop/setup/install/windows-install/)). Choose one of:

1. A Linux virtual machine (Hyper-V) on that server, running Docker Engine and this compose file.
2. Running natively: PostgreSQL and Python 3.12 on Windows, the frontend built once with `npm run build`,
   then `uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 3000` with `PYTHONPATH` set to the
   repository folder and `STATIC_DIR` to `frontend/dist`, run as a service.

Either way, put an HTTPS reverse proxy in front, set `APP_URL` to the https address, and back up the database.

**Neither production layout has been built or tested yet.** That is Phase H work.
