"""A small Postgres layer: one pool, dictionary rows, everything in the `bw` schema."""

from contextlib import contextmanager
from contextvars import ContextVar
from pathlib import Path

from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

from .config import DATABASE_URL

pool = ConnectionPool(DATABASE_URL, min_size=1, max_size=10, open=False,
                      kwargs={"row_factory": dict_row, "options": "-c search_path=bw"})

SCHEMA = """
create schema if not exists bw;
create table if not exists users (
  id text primary key, email text not null unique, name text not null, password_hash text not null,
  totp_secret text, totp_pending text, totp_counter bigint not null default 0,
  backup_codes text[] not null default '{}', created_at timestamptz not null default now());
create table if not exists session (
  token_hash text primary key, user_id text not null references users(id) on delete cascade,
  mfa_pending boolean not null, expires_at timestamptz not null);
create table if not exists org (
  id text primary key, name text not null, created_at timestamptz not null default now());
create table if not exists member (
  id text primary key, org_id text not null references org(id) on delete cascade,
  user_id text not null references users(id) on delete cascade, role text not null,
  created_at timestamptz not null default now(), unique (org_id, user_id));
-- The organization this sign-in is looking at.
alter table session add column if not exists org_id text references org(id) on delete set null;
create table if not exists invitation (
  id text primary key, org_id text not null references org(id) on delete cascade,
  email text not null, role text not null, expires_at timestamptz not null);
create table if not exists agent (
  id text primary key, org_id text not null references org(id) on delete cascade, name text not null,
  token_hash text not null unique, actions_allowed boolean not null default false,
  last_seen timestamptz, created_at timestamptz not null default now());
create table if not exists pairing_code (
  code_hash text primary key, org_id text not null references org(id) on delete cascade,
  expires_at timestamptz not null);
create table if not exists job (
  agent_id text not null references agent(id) on delete cascade, org_id text not null,
  source text not null, job_id text not null, name text not null, type text not null,
  state text not null, raw_status text not null, last_run timestamptz, actions text[] not null,
  primary key (agent_id, source, job_id));
create index if not exists job_org on job (org_id);
create table if not exists source_status (
  agent_id text not null references agent(id) on delete cascade, source text not null,
  ok boolean not null, error text, primary key (agent_id, source));
create table if not exists job_event (
  id bigserial primary key, org_id text not null references org(id) on delete cascade,
  agent_id text not null, source text not null, job_id text not null, name text not null,
  state text not null, last_run timestamptz, at timestamptz not null default now());
create index if not exists job_event_org on job_event (org_id, at);
create table if not exists action_request (
  id text primary key, org_id text not null references org(id) on delete cascade, agent_id text not null,
  source text not null, job_id text not null, job_name text not null, action text not null,
  requested_by text not null, status text not null, detail text,
  created_at timestamptz not null default now(), expires_at timestamptz not null);
create table if not exists alert_setting (
  org_id text primary key references org(id) on delete cascade, webhook_url text not null,
  on_failed boolean not null, on_warning boolean not null);
"""


MIGRATIONS = Path(__file__).parent / "migrations"


def migrate(conn):
    """SCHEMA is the baseline; numbered files after it each run exactly once. They only add."""
    conn.execute("select pg_advisory_xact_lock(724001)")  # one process migrates at a time
    conn.execute(SCHEMA)
    conn.execute("create table if not exists bw.migration (name text primary key, "
                 "applied_at timestamptz not null default now())")
    done = {row["name"] for row in conn.execute("select name from bw.migration").fetchall()}
    for path in sorted(MIGRATIONS.glob("*.sql")):
        if path.name not in done:
            conn.execute(path.read_text(encoding="utf-8"))
            conn.execute("insert into bw.migration (name) values (%s)", (path.name,))


def start():
    pool.open(wait=True, timeout=60)
    with pool.connection() as conn:
        migrate(conn)


# Set for a request by someone who may only see part of the organization (see iam/access.py).
scope = ContextVar("scope", default=None)


@contextmanager
def transaction():
    with pool.connection() as conn:  # commits on success, rolls back on error
        limits = scope.get()
        if limits is not None:  # both last only as long as this transaction
            conn.execute("set local role bw_scoped")
            for name, value in limits.items():
                conn.execute("select set_config(%s, %s, true)", (name, value))
        yield conn


@contextmanager
def unscoped():
    """For the system's own work (expiring, classifying, authorizing) done while serving a restricted user."""
    token = scope.set(None)
    try:
        yield
    finally:
        scope.reset(token)


def all_rows(query, *params):
    with transaction() as conn:
        return conn.execute(query, params).fetchall()


def one(query, *params):
    with transaction() as conn:
        return conn.execute(query, params).fetchone()


def run(query, *params):
    with transaction() as conn:
        return conn.execute(query, params).rowcount
