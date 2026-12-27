# Backing up BackupWrap itself

Covers the BackupWrap database. It does not back up anything your Veeam or Commvault servers protect.

## What must be kept, and where

| Item | Contains | Keep |
| --- | --- | --- |
| `backups/*.dump.cms` and `.json` | the whole database, encrypted (AES-256-GCM) | copied off this server |
| Backup private key | the only way to open a backup | off this server, never next to the backups |
| `BACKUPWRAP_CREDENTIAL_KEY` | opens vendor credentials and second factors inside the database | off this server, separate from both |
| `.env`, `compose*.yaml`, certificates | configuration and passwords | a password manager or secured store |

Losing the private key makes the backups useless. Losing the credential key means re-entering every vendor
credential and second factor, although the rest restores.

## Set up once

```powershell
python scripts/backup.py keygen --out D:\backupwrap-key
```

Move `D:\backupwrap-key\backup-private.pem` somewhere else. `backup-recipient.pem` stays; it can only encrypt.

## Every day

```powershell
python scripts/backup.py run
```

```powershell
python scripts/backup.py check
```

`run` checks the archive is readable before encrypting it, records its checksum and row counts, and removes
backups older than `BACKUP_KEEP_DAYS` (14), never the newest. Set `BACKUP_ALERT_WEBHOOK` to a Teams or Slack
address to be told when either command fails. Both exit non-zero on failure, so the scheduler sees it too.

`run` also writes `config-<time>.tar.gz.cms`: the compose files, `deploy/`, `certs/` and `.env` **without the
credential key**, encrypted the same way.

## Schedule it

On the Linux server, the units in `deploy/` run `run` at 01:15 and `check` at 07:15:

```
sudo cp deploy/backupwrap-backup*.service deploy/backupwrap-backup*.timer /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now backupwrap-backup.timer backupwrap-backup-check.timer
```

Put `BACKUP_ALERT_WEBHOOK=...` in `/etc/backupwrap/backup.env` (readable by root only). Until you install the
timers **nothing is scheduled**. The units have not been run on a Linux server yet.

Copy `backups/` to another machine or storage; the script does not.

## Rehearse a restore

```powershell
python scripts/backup.py drill --key E:\backup-private.pem
```

It starts a temporary database server, creates the roles, restores the newest backup, compares row counts, checks
the isolation rules came back, opens every stored credential and second factor with the credential key, then
removes the temporary server. The application's database is not touched.

## Recovering a lost server

1. Install Docker and copy the project, `.env` (or new passwords, **with the same credential key**) and backups.
2. Start only the database and create the roles:

   ```powershell
   docker compose up -d db
   ```

   ```powershell
   docker compose run --rm setup
   ```

3. Empty the schema and restore. This replaces whatever that database holds: check you are on the new server.

   ```powershell
   docker compose exec db psql -U backupwrap -c "drop schema bw cascade"
   ```

   Decrypt and restore (POSIX shell):

   ```
   openssl cms -decrypt -binary -inform DER -in backups/<file>.dump.cms -inkey backup-private.pem |
     docker compose exec -T db pg_restore -U backupwrap -d backupwrap --exit-on-error
   ```

4. Start the rest (`docker compose up -d`), sign in, and check connections and users.

## Measured so far

One rehearsal on 27 December 2026 on a Windows 11 computer with sample data (about 400 rows of history, a 250 KB
backup): restore and checks took 17 seconds. That says nothing about a large installation; time your own drill.
With one backup a day, up to 24 hours of changes can be lost. Continuous (point-in-time) recovery is not set up.
