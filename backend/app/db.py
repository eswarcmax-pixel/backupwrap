"""A small Postgres layer: one pool, dictionary rows, everything in the `bw` schema.

The program signs in as an ordinary role (bw_app or bw_worker). The database shows it an organization's
rows only inside for_org(), or all of them inside system(), which is for named work that spans them.
"""

import os
from contextlib import contextmanager
from contextvars import ContextVar

from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

from .config import DATABASE_URL

pool = ConnectionPool(DATABASE_URL, min_size=1, max_size=int(os.environ.get("BACKUPWRAP_DB_POOL", "10")), open=False,
                      kwargs={"row_factory": dict_row, "options": "-c search_path=bw"})


def start():
    pool.open(wait=True, timeout=60)


# Set for a request by someone who may only see part of the organization (see iam/access.py).
scope = ContextVar("scope", default=None)
# The organization being worked for, or that the work spans organizations. With neither, the database
# shows and accepts no organization's rows.
organization = ContextVar("organization", default="")
spanning = ContextVar("spanning", default=False)


@contextmanager
def for_org(org_id):
    tokens = organization.set(org_id), spanning.set(False)
    try:
        yield
    finally:
        organization.reset(tokens[0])
        spanning.reset(tokens[1])


@contextmanager
def system():
    """Signing in, finding which organization a token belongs to, and the scheduler's rounds."""
    token = spanning.set(True)
    try:
        yield
    finally:
        spanning.reset(token)


@contextmanager
def transaction():
    with pool.connection() as conn:  # commits on success, rolls back on error
        # for this transaction only, so a pooled connection carries nothing to its next user
        if organization.get():
            conn.execute("select set_config('bw.org', %s, true)", (organization.get(),))
        if spanning.get():
            conn.execute("select set_config('bw.system', 'on', true)")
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
