# BackupWrap

Monitor and operate Veeam Backup & Replication and Commvault from one web app.
React and Tailwind frontend (`frontend/`), Python FastAPI backend (`backend/`),
Postgres, and a site agent (`backupwrap/`).

## Run with Docker Desktop

Needs a `.env` file next to `compose.yaml` with `POSTGRES_PASSWORD` set to
long random letters and digits.

```powershell
docker compose up -d --build
```

Open http://localhost:3100. To create a local account with simulated Veeam and Commvault
servers (see [PROJECT.md](PROJECT.md)):

```powershell
python backend/seed_demo.py
```

The login is written to `DEMO-LOGIN.md`.

## Connect your servers

The agent runs on a computer that can reach your backup servers (Python 3.10+).

1. Copy `config.example.json` to `config.json` and set the URLs and usernames.
   Delete a section if you only want one product.
2. Test the connection. This signs in, reads jobs and changes nothing:

```powershell
python -m backupwrap check
```

3. In the app, open **Agents**, create a pairing code and run the two commands shown.

Passwords are read from the environment variables named in `config.json`, or asked
for when missing. They never leave that computer. If a server uses a private
certificate, set `"ca_file"` to its CA certificate (PEM). `"verify_tls": false`
also works but lets anyone on the network impersonate the server.

## Job actions

Off by default. Set `"allow_actions": true` per product in `config.json` and run
the agent with `--actions`. **Start** runs an incremental backup. **Stop** is
graceful in Veeam but *kills* the job in Commvault. Commvault actions apply to
backup jobs only.

## What the numbers mean

- **Veeam:** one row per job, with its current status or last result.
- **Commvault:** one row per client/subclient and job type, showing the newest run
  within `lookback_hours`. Something that has not run in that window **does not
  appear at all**, so an empty result is not proof that everything is protected.

## Not yet verified against a live server

- Veeam `api_version`: `1.3-rev1` is for Veeam 13. Older releases need an older
  value; the server's own REST API reference lists it.
- Commvault base URL: it varies by install.
- Commvault `GET /Job` is marked deprecated in Commvault's documentation.
- **Commvault actions** (kill, resubmit, subclient backup) were written without
  access to the documentation. Try them on a test subclient first.
- Veeam actions follow a summary of the version 13 reference. Try them on a test job first.

## Tests

```powershell
python -m unittest
```

With the app running:

```powershell
python backend/tests/e2e.py
```
