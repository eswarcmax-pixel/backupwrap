"""The database itself keeps organizations apart, and shows nothing by default. Run in the web container:

    docker compose exec -T web python - < backend/tests/isolation_test.py
"""

import os
import secrets

import psycopg
from psycopg.conninfo import make_conninfo
from psycopg.errors import InsufficientPrivilege

from app import db

db.pool.open(wait=True)
failed = 0


def check(name, ok):
    global failed
    failed += not ok
    print("PASS" if ok else "FAIL", name)


def denied(action):
    try:
        action()
        return False
    except InsufficientPrivilege:
        return True


mine, theirs = secrets.token_hex(12), secrets.token_hex(12)
with db.system():
    for org, name in ((mine, "e2e isolation a"), (theirs, "e2e isolation b")):
        db.run("insert into org (id, name) values (%s, %s)", org, name)
        db.run("insert into site (id, org_id, name) values (%s, %s, 'Site')", org, org)

who = db.one("select rolname, rolsuper, rolbypassrls, rolcreaterole, rolcreatedb from pg_roles where rolname = current_user")
check("the application is an ordinary database role",
      who["rolname"] == "bw_app" and not any(who[k] for k in ("rolsuper", "rolbypassrls", "rolcreaterole", "rolcreatedb")))
check("it owns no table", db.one("select count(*) as n from pg_tables where schemaname = 'bw' and tableowner = current_user")["n"] == 0)
try:
    db.run("alter table bw.site disable row level security")
    check("it cannot switch the rules off", False)
except psycopg.errors.InsufficientPrivilege:
    check("it cannot switch the rules off", True)

# every table that belongs to an organization is covered, and the rules are forced even on the owner
loose = db.all_rows(
    "select c.relname from pg_class c join pg_namespace n on n.oid = c.relnamespace where n.nspname = 'bw' "
    "and c.relkind = 'r' and c.relname not in ('users', 'session', 'migration', 'rate_limit', 'heartbeat') and not (c.relrowsecurity "
    "and c.relforcerowsecurity and exists (select 1 from pg_policy p where p.polrelid = c.oid and p.polname = 'one_org') "
    "and exists (select 1 from pg_policy p where p.polrelid = c.oid and p.polname = 'only_org'))")
check(f"every organization table is covered {[r['relname'] for r in loose]}", not loose)

tables = [r["relname"] for r in db.all_rows(
    "select c.relname from pg_class c join pg_namespace n on n.oid = c.relnamespace join pg_policy p on p.polrelid = c.oid "
    "where n.nspname = 'bw' and p.polname = 'one_org' and has_table_privilege(c.oid, 'select')")]
shown = [t for t in tables if db.all_rows(f"select 1 from {t} limit 1")]
check(f"with no organization named, nothing is visible in any of {len(tables)} tables {shown}", not shown)
check("and nothing can be added", denied(lambda: db.run("insert into site (id, org_id, name) values ('x', %s, 'x')", mine)))

with db.for_org(mine):
    rows = db.all_rows("select org_id from site")  # no where clause on purpose
    check("a query that forgets the organization sees only its own", [r["org_id"] for r in rows] == [mine])
    check("and only its own organization", [r["id"] for r in db.all_rows("select id from org")] == [mine])
    check("another organization's row cannot be changed", db.run("update site set name = 'x' where org_id = %s", theirs) == 0)
    check("or deleted", db.run("delete from site where org_id = %s", theirs) == 0)
    check("or added to", denied(lambda: db.run("insert into site (id, org_id, name) values (%s, %s, 'planted')",
                                               secrets.token_hex(12), theirs)))
    check("or given one of ours", denied(lambda: db.run("update site set org_id = %s where org_id = %s", theirs, mine)))
    check("audit history cannot be deleted", denied(lambda: db.run("delete from audit_event")))
    with db.unscoped():
        check("the system's own work stays inside the organization", len(db.all_rows("select 1 from site")) == 1)

check("the pooled connection carries nothing over", all(not db.all_rows("select 1 from site") for _ in range(25)))

# the restricted role cannot widen itself by claiming to be system work
with db.pool.connection() as conn:
    conn.execute("set local role bw_scoped")
    conn.execute("select set_config('bw.system', 'on', true)")
    check("a restricted user cannot claim system work", conn.execute("select count(*) as n from site").fetchone()["n"] == 0)

with db.system():
    check("named system work sees across organizations",
          len(db.all_rows("select 1 from site where org_id in (%s, %s)", mine, theirs)) == 2)
    db.run("delete from org where id in (%s, %s)", mine, theirs)
db.pool.close()
print("All checks passed." if not failed else f"{failed} failed.")
raise SystemExit(bool(failed))
