"""Upgrade a database made by the first release and check nothing is lost.

    docker compose run --rm -T setup python - < backend/tests/migration_test.py

Uses a temporary database, which it creates and drops.
"""

import os
import secrets

import psycopg
from psycopg.rows import dict_row

from app.migrate import MIGRATIONS, SCHEMA, migrate

url = os.environ["OWNER_DATABASE_URL"]
name = f"migration_test_{secrets.token_hex(4)}"
admin = psycopg.connect(url, autocommit=True)
admin.execute(f"create database {name}")
try:
    target = url.rsplit("/", 1)[0] + "/" + name
    with psycopg.connect(target, row_factory=dict_row, options="-c search_path=bw") as conn:
        conn.execute(SCHEMA)
        conn.execute("insert into org (id, name) values ('o', 'Old org')")
        conn.execute("insert into agent (id, org_id, name, token_hash, last_seen) values ('a', 'o', 'site', 'h', now())")
        conn.execute("insert into source_status values ('a', 'veeam', true, null)")
        conn.execute("insert into job values ('a', 'o', 'veeam', 'j', 'Job', 'Backup', 'success', 'x', now(), '{}')")
        conn.execute("insert into job_event (org_id, agent_id, source, job_id, name, state) "
                     "values ('o', 'a', 'veeam', 'j', 'Job', 'success')")
        for key, status in (("1", "done"), ("2", "sent")):
            conn.execute("insert into action_request (id, org_id, agent_id, source, job_id, job_name, action, "
                         "requested_by, status, expires_at) values (%s, 'o', 'a', 'veeam', 'j', 'Job', 'start', "
                         "'u', %s, now())", (key, status))
    for _ in range(2):  # applying twice must change nothing
        with psycopg.connect(target, row_factory=dict_row, options="-c search_path=bw") as conn:
            migrate(conn)
    with psycopg.connect(target, row_factory=dict_row, options="-c search_path=bw") as conn:
        count = lambda table: conn.execute(f"select count(*) as n from {table}").fetchone()["n"]
        assert [count(t) for t in ("org", "agent", "job", "job_event", "action_request", "server")] == [1, 1, 1, 1, 2, 1]
        assert count("migration") == len(list(MIGRATIONS.glob("*.sql")))
        statuses = {r["id"]: r["status"] for r in conn.execute("select id, status from action_request")}
        assert statuses == {"1": "unknown", "2": "unknown"}, statuses
        assert conn.execute("select ok from server").fetchone()["ok"] is True
    print("Migration checks passed.")
finally:
    admin.execute(f"drop database {name} with (force)")
    admin.close()
