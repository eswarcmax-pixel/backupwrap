"""Create the database roles and bring the schema up to date. Run once before the app starts, with the
database owner's address; the running app and worker are never given it.

    OWNER_DATABASE_URL, BW_MIGRATOR_PASSWORD, BW_APP_PASSWORD, BW_WORKER_PASSWORD, BW_BACKUP_PASSWORD
    BW_REPORT_PASSWORD (optional: without it the reporting role cannot sign in)
"""

import os
import time

import psycopg
from psycopg import sql
from psycopg.conninfo import make_conninfo
from psycopg.rows import dict_row

from .migrate import migrate

# name -> (may sign in with this password variable, extra attributes)
ROLES = {"bw_migrator": "BW_MIGRATOR_PASSWORD", "bw_app": "BW_APP_PASSWORD", "bw_worker": "BW_WORKER_PASSWORD",
         "bw_backup": "BW_BACKUP_PASSWORD", "bw_report": "BW_REPORT_PASSWORD", "bw_scoped": None}
REQUIRED = ("BW_MIGRATOR_PASSWORD", "BW_APP_PASSWORD", "BW_WORKER_PASSWORD", "BW_BACKUP_PASSWORD")


def provision(conn):
    for role, variable in ROLES.items():
        name = sql.Identifier(role)
        if not conn.execute("select 1 from pg_roles where rolname = %s", (role,)).fetchone():
            conn.execute(sql.SQL("create role {} nologin").format(name))
        # Only the backup role may read past the row rules, and it can change nothing.
        bypass = sql.SQL("bypassrls" if role == "bw_backup" else "nobypassrls")
        conn.execute(sql.SQL("alter role {} nosuperuser nocreatedb nocreaterole noreplication {}").format(name, bypass))
        password = os.environ.get(variable, "") if variable else ""
        if password:
            conn.execute(sql.SQL("alter role {} login password {}").format(name, sql.Literal(password)))
        elif variable:
            conn.execute(sql.SQL("alter role {} nologin").format(name))
    conn.execute("grant pg_read_all_data to bw_backup")
    conn.execute("grant bw_scoped to bw_migrator with admin option")
    # The app may step down to the restricted role without taking on that role's row rules itself.
    conn.execute("grant bw_scoped to bw_app with inherit false, set true")
    database = sql.Identifier(conn.info.dbname)
    conn.execute(sql.SQL("grant connect, create on database {} to bw_migrator").format(database))
    conn.execute("create schema if not exists bw authorization bw_migrator")
    conn.execute("alter schema bw owner to bw_migrator")
    # An install made before roles were separated has everything owned by the database owner.
    for row in conn.execute("select c.relname, c.relkind from pg_class c join pg_namespace n on n.oid = c.relnamespace "
                            "where n.nspname = 'bw' and c.relkind in ('r', 'S', 'v') "
                            "and c.relowner <> 'bw_migrator'::regrole").fetchall():  # ALTER locks, so only if needed
        kind = {"r": "table", "S": "sequence", "v": "view"}[row["relkind"]]
        if kind != "sequence" or not conn.execute(
                "select 1 from pg_depend where objid = %s::regclass and deptype in ('a', 'i')",
                (f"bw.{row['relname']}",)).fetchone():  # a column's own sequence follows its table
            conn.execute(sql.SQL("alter {} bw.{} owner to bw_migrator").format(sql.SQL(kind), sql.Identifier(row["relname"])))
    for row in conn.execute("select p.oid::regprocedure::text as signature from pg_proc p join pg_namespace n "
                            "on n.oid = p.pronamespace where n.nspname = 'bw' "
                            "and p.proowner <> 'bw_migrator'::regrole").fetchall():
        conn.execute(sql.SQL("alter function {} owner to bw_migrator").format(sql.SQL(row["signature"])))


def main():
    missing = [name for name in REQUIRED if len(os.environ.get(name, "")) < 24]
    if missing:
        raise SystemExit("Set a long random value for: " + ", ".join(missing) + " (python scripts/init_env.py).")
    owner = os.environ["OWNER_DATABASE_URL"]
    options = {"row_factory": dict_row, "options": "-c search_path=bw"}
    for attempt in range(1, 6):  # the running app can hold a lock this needs
        try:
            with psycopg.connect(owner, **options) as conn:
                provision(conn)
            break
        except psycopg.errors.DeadlockDetected:
            if attempt == 5:
                raise
            time.sleep(attempt)
    migrator = make_conninfo(owner, user="bw_migrator", password=os.environ["BW_MIGRATOR_PASSWORD"])
    with psycopg.connect(migrator, **options) as conn:
        migrate(conn)
    print("Database is ready.")


if __name__ == "__main__":
    main()
