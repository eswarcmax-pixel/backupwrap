"""Encrypted database backups for the Docker deployment, and a restore drill that proves them.

    python scripts/backup.py keygen --out <folder outside this server's backups>
    python scripts/backup.py run                      take one backup (schedule this)
    python scripts/backup.py check                    fail if the newest backup is too old or damaged
    python scripts/backup.py drill --key <private.pem>   restore the newest one into a throwaway database

Backups go to BACKUP_DIR (default ./backups) and are encrypted for the certificate at BACKUP_RECIPIENT
(default ./backup-recipient.pem). The private key is needed only to restore: keep it off this server.
The application's credential key is deliberately not in a backup; keep that separately too.

Only the standard library; everything else runs inside the containers. Plain text never reaches the disk here.
"""

import argparse
import hashlib
import io
import json
import os
import secrets
import subprocess
import sys
import tarfile
import time
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FOLDER = Path(os.environ.get("BACKUP_DIR", ROOT / "backups"))
RECIPIENT = Path(os.environ.get("BACKUP_RECIPIENT", ROOT / "backup-recipient.pem"))
KEEP_DAYS = int(os.environ.get("BACKUP_KEEP_DAYS", "14"))
MAX_AGE_HOURS = int(os.environ.get("BACKUP_MAX_AGE_HOURS", "26"))
COMPOSE = ["docker", "compose"]
IMAGE, DATABASE_IMAGE = "backupwrap-web", "postgres:17-alpine"
# what a restore must bring back
TABLES = ("users", "org", "member", "role_assignment", "connection", "connection_credential",
          "server", "job", "job_event", "audit_event")


class Failed(Exception):
    pass


def run(command, **kwargs):
    done = subprocess.run(command, cwd=ROOT, capture_output=True, **kwargs)
    if done.returncode:
        raise Failed(f"{' '.join(command[:4])} ... failed: {done.stderr.decode(errors='replace')[-800:]}")
    return done.stdout


def in_app_image(folder, *command, **kwargs):
    """Run a tool from the application image with one folder mounted read only at /work, and no network."""
    return run(["docker", "run", "--rm", "-i", "--network", "none", "-v", f"{Path(folder).resolve()}:/work:ro",
                IMAGE, *command], **kwargs)


def psql(sql):
    return run(COMPOSE + ["exec", "-T", "db", "psql", "-U", "bw_backup", "-d", "backupwrap", "-tAc", sql]).decode()


def counts(query=psql):
    return {t: int(query(f"select count(*) from bw.{t}")) for t in TABLES}


def keygen(out):
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    private = out / "backup-private.pem"
    if private.exists() or RECIPIENT.exists():
        raise Failed("a backup key already exists; move it away first so it is not overwritten")
    pair = run(["docker", "run", "--rm", "--network", "none", IMAGE, "openssl", "req", "-x509", "-newkey", "rsa:4096",
                "-nodes", "-keyout", "-", "-out", "-", "-days", "3650", "-subj", "/CN=BackupWrap backups"]).decode()
    start = pair.index("-----BEGIN CERTIFICATE-----")
    private.write_text(pair[:start], encoding="ascii")
    RECIPIENT.write_text(pair[start:], encoding="ascii")
    print(f"Public certificate: {RECIPIENT}\nPrivate key: {private}\n"
          "Move the private key off this server. Without it no backup can be restored.")


SEAL = ["openssl", "cms", "-encrypt", "-binary", "-stream", "-aes-256-gcm", "-outform", "DER"]
CONFIGURATION = ("compose*.yaml", ".env", "deploy/*", "certs/*")


def configuration():
    """The settings needed to rebuild the server, as a tar in memory. The credential key is left out: kept
    with a backup of the database, it would open every stored vendor credential."""
    out = io.BytesIO()
    with tarfile.open(fileobj=out, mode="w:gz") as archive:
        for pattern in CONFIGURATION:
            for path in sorted(ROOT.glob(pattern)):
                if not path.is_file():
                    continue
                data = path.read_bytes()
                if path.name == ".env":
                    data = b"".join(line for line in data.splitlines(keepends=True)
                                    if not line.lstrip().startswith(b"BACKUPWRAP_CREDENTIAL_KEY"))
                entry = tarfile.TarInfo(path.relative_to(ROOT).as_posix())
                entry.size, entry.mode = len(data), 0o600
                archive.addfile(entry, io.BytesIO(data))
    return out.getvalue()


def take_configuration(stamp):
    target = FOLDER / f"config-{stamp}.tar.gz.cms"
    sealed = in_app_image(RECIPIENT.parent, *SEAL, "-recip", f"/work/{RECIPIENT.name}", input=configuration())
    target.write_bytes(sealed)
    return target


def take():
    if not RECIPIENT.exists():
        raise Failed("no recipient certificate; run: python scripts/backup.py keygen --out <folder>")
    FOLDER.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    target, partial = FOLDER / f"backupwrap-{stamp}.dump.cms", FOLDER / f".{stamp}.partial"
    inside = f"/tmp/{stamp}.dump"  # in the database container, removed again below
    try:
        before = counts()
        run(COMPOSE + ["exec", "-T", "db", "pg_dump", "-U", "bw_backup", "-d", "backupwrap", "-Fc",
                       "--schema=bw", "-f", inside])
        run(COMPOSE + ["exec", "-T", "db", "pg_restore", "--list", inside])  # the archive is readable
        after = counts()
        source = subprocess.Popen(COMPOSE + ["exec", "-T", "db", "cat", inside], cwd=ROOT, stdout=subprocess.PIPE)
        with partial.open("wb") as out:
            sealed = subprocess.run(["docker", "run", "--rm", "-i", "--network", "none", "-v",
                                     f"{RECIPIENT.parent.resolve()}:/work:ro", IMAGE, "openssl", "cms", "-encrypt",
                                     "-binary", "-stream", "-aes-256-gcm", "-outform", "DER",
                                     "-recip", f"/work/{RECIPIENT.name}"], stdin=source.stdout, stdout=out,
                                    stderr=subprocess.PIPE, cwd=ROOT)
        if source.wait() or sealed.returncode or partial.stat().st_size < 1000:
            raise Failed("encrypting the backup failed: " + sealed.stderr.decode(errors="replace")[-500:])
        partial.replace(target)
    finally:
        partial.unlink(missing_ok=True)
        subprocess.run(COMPOSE + ["exec", "-T", "db", "rm", "-f", inside], cwd=ROOT, capture_output=True)
    settings = take_configuration(stamp)
    manifest = {"configuration": settings.name, "configuration_sha256": hashlib.sha256(settings.read_bytes()).hexdigest(),
                "taken_at": datetime.now(timezone.utc).isoformat(), "file": target.name, "bytes": target.stat().st_size,
                "sha256": hashlib.sha256(target.read_bytes()).hexdigest(), "rows_before": before, "rows_after": after}
    target.with_suffix(".json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    prune(target)
    print(f"Backup written: {target} ({manifest['bytes']} bytes)")
    return target


def prune(newest):
    """Delete backups older than the retention period, never the newest one."""
    limit = time.time() - KEEP_DAYS * 86400
    for old in FOLDER.glob("backupwrap-*.dump.cms"):
        if old != newest and old.stat().st_mtime < limit:
            old.unlink()
            old.with_suffix(".json").unlink(missing_ok=True)
            (FOLDER / f"config-{old.name.split('-')[1].split('.')[0]}.tar.gz.cms").unlink(missing_ok=True)
            print(f"Removed expired backup {old.name}")


def newest():
    found = sorted(FOLDER.glob("backupwrap-*.dump.cms"))
    if not found:
        raise Failed(f"there is no backup in {FOLDER}")
    manifest = json.loads(found[-1].with_suffix(".json").read_text(encoding="utf-8"))
    if hashlib.sha256(found[-1].read_bytes()).hexdigest() != manifest["sha256"]:
        raise Failed(f"{found[-1].name} does not match its checksum")
    settings = FOLDER / manifest.get("configuration", "")
    if manifest.get("configuration") and (not settings.is_file() or
                                          hashlib.sha256(settings.read_bytes()).hexdigest() != manifest["configuration_sha256"]):
        raise Failed(f"the configuration backup {settings.name} is missing or damaged")
    return found[-1], manifest


def check():
    path, manifest = newest()
    age = (datetime.now(timezone.utc) - datetime.fromisoformat(manifest["taken_at"])).total_seconds() / 3600
    if age > MAX_AGE_HOURS:
        raise Failed(f"the newest backup is {age:.0f} hours old")
    print(f"{path.name}: intact, {age:.1f} hours old")


def drill(key):
    """Restore into a new, temporary database server. The application's database is never written to."""
    path, manifest = newest()
    key = Path(key).resolve()
    name = f"bw-restore-{secrets.token_hex(4)}"
    owner_password = secrets.token_hex(16)
    network = json.loads(run(COMPOSE + ["ps", "--format", "json", "db"]).splitlines()[0])["Networks"].split(",")[0]
    started = time.monotonic()
    run(["docker", "run", "-d", "--name", name, "--network", network, "--tmpfs", "/var/lib/postgresql/data",
         "-e", "POSTGRES_USER=backupwrap", "-e", "POSTGRES_DB=backupwrap", "-e", f"POSTGRES_PASSWORD={owner_password}",
         DATABASE_IMAGE])
    try:
        for _ in range(60):  # over TCP: the image's first, temporary server listens only on its socket
            if subprocess.run(["docker", "exec", name, "pg_isready", "-h", "127.0.0.1", "-U", "backupwrap"],
                              capture_output=True).returncode == 0:
                break
            time.sleep(1)
        else:
            raise Failed("the temporary database did not start")
        url = f"postgresql://backupwrap:{owner_password}@{name}:5432/backupwrap"

        def app(code, **env):
            extra = [part for k, v in env.items() for part in ("-e", f"{k}={v}")]
            return run(COMPOSE + ["run", "--rm", "-T", "--no-deps", "-e", f"OWNER_DATABASE_URL={url}", *extra,
                                  "setup", "python", "-c", code]).decode()

        # the same roles as a real install, then an empty slate for the archive
        app("import os, psycopg\nfrom psycopg.rows import dict_row\nfrom app.setup import provision\n"
            "with psycopg.connect(os.environ['OWNER_DATABASE_URL'], row_factory=dict_row) as c:\n"
            "    provision(c)\n    c.execute('drop schema bw cascade')")
        plain = subprocess.Popen(["docker", "run", "--rm", "--network", "none", "-v", f"{key.parent}:/key:ro",
                                  "-v", f"{FOLDER.resolve()}:/work:ro", IMAGE, "openssl", "cms", "-decrypt",
                                  "-binary", "-inform", "DER", "-in", f"/work/{path.name}",
                                  "-inkey", f"/key/{key.name}"], stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        restored = subprocess.run(["docker", "exec", "-i", name, "pg_restore", "-U", "backupwrap", "-d", "backupwrap",
                                   "--exit-on-error"], stdin=plain.stdout, capture_output=True)
        plain.stdout.close()
        if plain.wait() or restored.returncode:
            raise Failed("restore failed: " + (restored.stderr or plain.stderr.read()).decode(errors="replace")[-800:])

        def query(sql):
            return run(["docker", "exec", name, "psql", "-U", "backupwrap", "-d", "backupwrap", "-tAc", sql]).decode()

        found = counts(query)
        wrong = {t: (manifest["rows_before"][t], found[t], manifest["rows_after"][t]) for t in TABLES
                 if not min(manifest["rows_before"][t], manifest["rows_after"][t]) <= found[t]
                 <= max(manifest["rows_before"][t], manifest["rows_after"][t])}
        if wrong:
            raise Failed(f"row counts differ (before, restored, after): {wrong}")
        rules = int(query("select count(*) from pg_policies where schemaname = 'bw' and policyname = 'one_org'"))
        if rules < 40:
            raise Failed(f"only {rules} isolation rules were restored")
        # the restored secrets open with the separately kept key, through the application's own code
        readable = app(
            "import os\nfrom psycopg.conninfo import make_conninfo\n"
            "os.environ['DATABASE_URL'] = make_conninfo(os.environ['OWNER_DATABASE_URL'], user='bw_app', "
            "password=os.environ['BW_APP_PASSWORD'])\n"
            "from app import db, vault\ndb.start()\n"
            "with db.system():\n"
            "    creds = db.all_rows('select connection_id, origin, method, sealed from connection_credential')\n"
            "    for r in creds:\n        vault.unseal(r['connection_id'], r['origin'], r['method'], r['sealed'])\n"
            "    totp = db.all_rows('select id, totp_secret from users where totp_secret is not null')\n"
            "    assert all(vault.reveal('totp', r['id'], r['totp_secret']) for r in totp)\n"
            "print(len(creds), len(totp))\ndb.pool.close()",
            BACKUPWRAP_CREDENTIAL_KEY=credential_key()).split()
        names = []
        if manifest.get("configuration"):
            opened = run(["docker", "run", "--rm", "--network", "none", "-v", f"{key.parent}:/key:ro",
                          "-v", f"{FOLDER.resolve()}:/work:ro", IMAGE, "openssl", "cms", "-decrypt", "-binary",
                          "-inform", "DER", "-in", f"/work/{manifest['configuration']}", "-inkey", f"/key/{key.name}"])
            with tarfile.open(fileobj=io.BytesIO(opened), mode="r:gz") as archive:
                names = archive.getnames()
                if ".env" in names and b"BACKUPWRAP_CREDENTIAL_KEY" in archive.extractfile(".env").read():
                    raise Failed("the configuration backup contains the credential key")
        seconds = time.monotonic() - started
    finally:
        subprocess.run(["docker", "rm", "-f", name], capture_output=True)
    age = (datetime.now(timezone.utc) - datetime.fromisoformat(manifest["taken_at"])).total_seconds()
    print(f"Restore drill passed: {path.name}\n  rows: {found}\n  isolation rules: {rules}\n"
          f"  opened {readable[0]} vendor credentials and {readable[1]} second factors\n"
          f"  configuration files: {len(names)}\n"
          f"  restore and checks took {seconds:.0f} s; the backup was {age:.0f} s old")


def credential_key():
    value = os.environ.get("BACKUPWRAP_CREDENTIAL_KEY")
    if not value and (ROOT / ".env").exists():
        for line in (ROOT / ".env").read_text(encoding="utf-8").splitlines():
            if line.startswith("BACKUPWRAP_CREDENTIAL_KEY="):
                value = line.split("=", 1)[1].strip()
    return value or ""


def notify(message):
    url = os.environ.get("BACKUP_ALERT_WEBHOOK")
    if url:
        try:
            urllib.request.urlopen(urllib.request.Request(url, json.dumps({"text": message}).encode(),
                                                          {"Content-Type": "application/json"}), timeout=15)
        except OSError:
            print("the alert webhook could not be reached", file=sys.stderr)


def main():
    parser = argparse.ArgumentParser(description="Back up and prove the BackupWrap database.")
    parser.add_argument("command", choices=("keygen", "run", "check", "drill"))
    parser.add_argument("--out", help="keygen: folder for the private key")
    parser.add_argument("--key", help="drill: the private key")
    args = parser.parse_args()
    try:
        if args.command == "keygen":
            keygen(args.out or parser.error("keygen needs --out"))
        elif args.command == "drill":
            drill(args.key or parser.error("drill needs --key"))
        else:
            {"run": take, "check": check}[args.command]()
    except (Failed, OSError, ValueError) as error:
        notify(f"BackupWrap backup {args.command} failed on this server: {error}"[:500])
        raise SystemExit(f"FAILED: {error}")


if __name__ == "__main__":
    main()
