"""What each job is set to do: schedules, retention, workloads, changes seen, and controlled edits.

Veeam jobs only. Commvault Plans and schedule policies are not read: their response formats have not been verified.
"""

from fastapi import APIRouter, Depends, HTTPException
from psycopg.types.json import Jsonb
from pydantic import BaseModel

from backupwrap import veeam_jobs

from .. import db
from ..audit import audit, job_resource
from ..deps import tenant
from ..iam import access, approvals
from ..operations import OPEN, record
from ..security import new_id
from .onboarding import servers

router = APIRouter(prefix="/api")


class Change(BaseModel):
    changes: dict


def one(org, agent_id, job_id):
    row = db.one("select c.*, a.name as server, j.next_run, j.state from job_config c join agent a on a.id = c.agent_id "
                 "left join job j on j.agent_id = c.agent_id and j.source = c.source and j.job_id = c.job_id "
                 "where c.org_id = %s and c.agent_id = %s and c.job_id = %s", org, agent_id, job_id)
    if not row:
        raise HTTPException(404, "Job settings not found.")
    return row


def editability(org, row):
    """Why this job cannot be changed here, or an empty string."""
    server = next((s for s in servers(org) if s["data_agent_id"] == row["agent_id"] and s["vendor"] == row["source"]), None)
    if not server:
        return "This server is read by a collector from its own file. Connect it in BackupWrap to change jobs."
    if server["reason"]:
        return server["reason"]
    return "" if row["type"] == "VSphereBackup" else "Only VMware backup jobs can be changed here."


@router.get("/plans")
def overview(t=Depends(tenant)):
    org = t["org_id"]
    jobs = db.all_rows("select c.agent_id, c.source, c.job_id, c.name, c.type, c.config, c.seen, a.name as server, "
                       "j.next_run, j.state from job_config c join agent a on a.id = c.agent_id left join job j on "
                       "j.agent_id = c.agent_id and j.source = c.source and j.job_id = c.job_id where c.org_id = %s "
                       "order by lower(c.name) limit 5000", org)
    changes = db.all_rows("select h.agent_id, h.job_id, h.name, h.noticed, h.origin, h.fields, a.name as server from "
                          "job_config_change h join agent a on a.id = h.agent_id where h.org_id = %s "
                          "order by h.noticed desc limit 200", org)
    repositories = {f"{r['agent_id']}|{r['component_id'].split(':', 1)[1]}": r["name"] for r in db.all_rows(
        "select agent_id, component_id, name from component where org_id = %s and type in ('repository', 'scaleout')", org)}
    commvault = db.one("select count(*) as n from server where org_id = %s and source = 'commvault'", org)["n"]
    return {"jobs": jobs, "changes": changes, "repositories": repositories, "commvault": commvault}


@router.get("/plans/{agent_id}/{job_id}")
def detail(agent_id: str, job_id: str, t=Depends(tenant)):
    org = t["org_id"]
    row = one(org, agent_id, job_id)
    changes = db.all_rows("select noticed, origin, fields from job_config_change where org_id = %s and agent_id = %s "
                          "and job_id = %s order by noticed desc limit 100", org, agent_id, job_id)
    objects = db.all_rows("select host, name, type, object_id from inventory_object where org_id = %s and agent_id = %s "
                          "order by lower(name) limit 5000", org, agent_id)
    requests = db.all_rows("select status, detail, requested_by, approved_by, created_at from action_request where "
                           "org_id = %s and agent_id = %s and job_id = %s and action = 'edit' order by created_at desc "
                           "limit 20", org, agent_id, job_id)
    return {"job": row, "changes": changes, "objects": objects, "requests": requests,
            "read_only_reason": editability(org, row)}


def assess(org, agent_id, job_id, changes):
    row = one(org, agent_id, job_id)
    reason = editability(org, row)
    if reason:
        raise HTTPException(409, reason)
    try:
        wanted = veeam_jobs.check_changes(row["config"], changes)
    except ValueError as err:
        raise HTTPException(400, str(err)) from None
    for chosen in changes.get("objects") or []:
        known = chosen in row["config"]["objects"] or db.one(
            "select 1 from inventory_object where org_id = %s and agent_id = %s and host = %s and name = %s and type = %s",
            org, agent_id, chosen.get("host"), chosen.get("name"), chosen.get("type"))
        if not known:
            raise HTTPException(400, f"\u201c{chosen.get('name')}\u201d is not in this server's inventory.")
    different = {key: [row["config"][key], wanted[key]] for key in changes if row["config"][key] != wanted[key]}
    if not different:
        raise HTTPException(400, "Nothing is different.")
    return row, different, veeam_jobs.risks(row["config"], wanted)


@router.post("/plans/{agent_id}/{job_id}/preview")
def preview(agent_id: str, job_id: str, body: Change, t=Depends(tenant)):
    row, different, risks = assess(t["org_id"], agent_id, job_id, body.changes)
    return {"changes": different, "risks": risks, "expected": row["config"],
            "workloads": [o["name"] for o in row["config"]["objects"]]}


class Approved(Change):
    expected: dict  # the settings the preview was made from


def submit(t, agent_id, job_id, changes, expected):
    org, email = t["org_id"], t["user"]["email"]
    row, different, risks = assess(org, agent_id, job_id, changes)
    if row["config"] != expected:
        raise HTTPException(409, "The job has changed since you reviewed it. Review it again.")
    resource = access.resource_for(org, agent_id, row["source"])
    if t.get("approved_by"):
        if not t["principal"].can("jobs.edit", resource):
            raise HTTPException(403, "The requester may no longer change this job.")
    else:  # a change that takes protection away always needs a second person
        approvals.authorize(t, "jobs.edit", resource, "job-change",
                            {"agent_id": agent_id, "job_id": job_id, "changes": changes, "expected": expected},
                            f"Change “{row['name']}” on {row['server']}: {', '.join(different)}", minimum=1 if risks else 0)
    with db.transaction() as conn:
        conn.execute("select 1 from agent where id = %s for update", (agent_id,))
        if conn.execute("select 1 from action_request where agent_id = %s and source = %s and job_id = %s and "
                        "status = any(%s)", (agent_id, row["source"], job_id, list(OPEN))).fetchone():
            raise HTTPException(409, "Another operation on this job is still in progress.")
        action_id = new_id()
        conn.execute(
            "insert into action_request (id, org_id, agent_id, source, job_id, job_name, action, requested_by, status, "
            "expires_at, requester_type, requester_id, approved_by, requester_context, payload) values "
            "(%s, %s, %s, %s, %s, %s, 'edit', %s, 'queued', now() + interval '5 minutes', %s, %s, %s, %s, %s)",
            (action_id, org, agent_id, row["source"], job_id, row["name"], email, t["kind"], t["user"]["id"],
             t.get("approved_by", ""),
             Jsonb({k: v for k, v in t["context"].items() if k in ("context.network", "context.mfa")}),
             Jsonb({"changes": changes, "expected": expected})))
        record(conn, action_id, "requested", f"Requested by {email}: {', '.join(different)}.")
        record(conn, action_id, "queued", "Waiting to be sent to the backup server.")
    audit(org, email, "operation.edit", row["name"], "ok", ", ".join(different),
          job_resource(agent_id, row["source"], job_id))
    return f"Change to “{row['name']}” queued."


@router.post("/plans/{agent_id}/{job_id}/change")
def change(agent_id: str, job_id: str, body: Approved, t=Depends(tenant)):
    return {"message": submit(t, agent_id, job_id, body.changes, body.expected)}


@approvals.handler("job-change")
def approved(t, payload):
    return submit(t, payload["agent_id"], payload["job_id"], payload["changes"], payload["expected"])
