"""The life of a requested operation.

requested -> authorized -> queued -> dispatched -> accepted -> running -> completed | failed | unknown
queued can also expire. "accepted" means the vendor took the request; only a later
read of the backup server can move it to completed.
"""

from .audit import job_resource

from backupwrap import component_ops, veeam_jobs

from . import db

OPEN = ("queued", "dispatched", "accepted", "running")
DISPATCH_MINUTES = 5    # no answer from the agent
OBSERVE_MINUTES = 30    # accepted, but never seen to take effect


def record(conn, request_id, status, detail=""):
    conn.execute("insert into operation_event (request_id, status, detail) values (%s, %s, %s)",
                 (request_id, status, detail))


def move(conn, where, params, status, detail=""):
    """Change the status of the requests matching `where` and log each change. Returns them."""
    stamp = {"dispatched": ", dispatched_at = now()", "accepted": ", accepted_at = now()"}.get(status, "")
    rows = conn.execute(f"update action_request set status = %s, detail = %s, updated_at = now(){stamp} "
                        f"where {where} returning *", (status, detail, *params)).fetchall()
    for row in rows:
        record(conn, row["id"], status, detail)
        if status in ("completed", "failed", "unknown", "expired"):
            conn.execute("insert into audit_event (org_id, actor, action, target, outcome, detail, resource) "
                         "values (%s, %s, %s, %s, %s, %s, %s)",
                         (row["org_id"], "system", f"operation.{status}", f"{row['action']} {row['job_name']}",
                          "ok" if status == "completed" else status, detail[:500],
                          job_resource(row["agent_id"], row["source"], row["job_id"])))
    return rows


@db.unscoped()
def expire(org_id=None):
    scope, params = ("and org_id = %s", (org_id,)) if org_id else ("", ())
    with db.transaction() as conn:
        move(conn, f"status = 'queued' and expires_at < now() {scope}", params, "expired",
             "The agent did not pick this up in time. It was not sent to the backup server.")
        move(conn, f"status = 'dispatched' and dispatched_at < now() - interval '{DISPATCH_MINUTES} minutes' {scope}",
             params, "unknown", "No answer from the agent. Check the backup server before trying again.")
        move(conn, f"status = 'accepted' and accepted_at < now() - interval '{OBSERVE_MINUTES} minutes' {scope}",
             params, "unknown", "The vendor accepted it, but its effect was never seen. Check the backup server.")
        move(conn, "status = 'running' and not exists (select 1 from server s where s.agent_id = "
                   "action_request.agent_id and s.source = action_request.source and s.last_success > now() - "
                   f"interval '{OBSERVE_MINUTES} minutes') {scope}", params, "unknown",
             "Contact with the backup server was lost while this was running.")


def reconcile(conn, agent_id, source):
    """Compare open operations with what was just read from the backup server."""
    waiting = conn.execute("select * from action_request where agent_id = %s and source = %s "
                           "and status in ('accepted', 'running', 'unknown') and created_at > now() - interval "
                           "'2 days' and accepted_at is not null", (agent_id, source)).fetchall()
    for op in waiting:
        job = conn.execute("select state, raw_status from job where agent_id = %s and source = %s and job_id = %s",
                           (agent_id, source, op["job_id"])).fetchone()
        if op["action"] in component_ops.OPERATIONS:  # the connector checked the server; job_id is a component
            if op["status"] == "accepted":
                ok = (op["detail"] or "").startswith(component_ops.CONFIRMED)
                move(conn, "id = %s", (op["id"],), "completed" if ok else "unknown", op["detail"] or "Not confirmed.")
        elif op["action"] in ("start", "retry", "full"):
            key = (agent_id, source, op["job_id"])
            if op["run_id"]:
                run = conn.execute("select * from execution where agent_id = %s and source = %s and job_id = %s "
                                   "and run_id = %s", (*key, op["run_id"])).fetchone()
            else:
                run = conn.execute("select * from execution where agent_id = %s and source = %s and job_id = %s "
                                   "and started >= %s - interval '1 minute' order by started limit 1",
                                   (*key, op["dispatched_at"])).fetchone()
            if not run:
                continue
            if run["state"] == "running" and op["status"] != "running":
                move(conn, "id = %s", (op["id"],), "running", f"Run {run['run_id']} is in progress.")
            elif run["state"] in ("success", "warning", "failed"):
                move(conn, "id = %s", (op["id"],), "failed" if run["state"] == "failed" else "completed",
                     f"Run {run['run_id']} finished: {run['state']}.")
            conn.execute("update action_request set run_id = %s where id = %s", (run["run_id"], op["id"]))
        elif op["action"] == "edit":  # read back by the connector when it made the change
            ok = veeam_jobs.EDITED in (op["detail"] or "")
            move(conn, "id = %s", (op["id"],), "completed" if ok else "failed", op["detail"] or "Not confirmed.")
        elif op["action"] in ("clone", "create"):  # run_id holds the new job's id
            if op["run_id"] and conn.execute("select 1 from job where agent_id = %s and source = %s and job_id = %s",
                                             (agent_id, source, op["run_id"])).fetchone():
                # a job that is there but is not what was approved, or was never compared, is not a success
                if op["action"] == "create" and veeam_jobs.MATCHES not in (op["detail"] or ""):
                    move(conn, "id = %s", (op["id"],), "failed", f"{op['detail']}. The job exists: check it on the backup server.")
                else:
                    found = f"{op['detail']}. " if op["action"] == "create" else ""
                    move(conn, "id = %s", (op["id"],), "completed", f"{found}The new job is listed by the backup server.")
        elif job:
            paused = "suspend" in (job["raw_status"] or "").lower()
            done = {"stop": job["state"] != "running", "disable": job["state"] == "disabled",
                    "enable": job["state"] != "disabled", "suspend": paused, "resume": not paused}[op["action"]]
            if done:
                move(conn, "id = %s", (op["id"],), "completed",
                     {"stop": "The job is no longer running.", "disable": "The job is disabled.",
                      "enable": "The job is enabled.", "suspend": "The job is suspended.",
                      "resume": "The job is no longer suspended."}[op["action"]])
