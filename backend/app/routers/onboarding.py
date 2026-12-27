"""Requests to protect workloads: drafts, templates, submission through the ordinary operation queue.

On Veeam a VMware backup job can be created. On Commvault a new subclient can be added to a backup set, or a plan
assigned to an existing subclient; both go through the component operation, with its approval and read-back.
"""

from fastapi import APIRouter, Depends, HTTPException
from psycopg.types.json import Jsonb
from pydantic import BaseModel, Field

from backupwrap import veeam_jobs

from .. import db
from ..audit import audit, job_resource
from ..deps import tenant
from ..iam import access, approvals
from ..operations import OPEN, expire, record
from ..security import new_id
from .infra import request_operation

router = APIRouter(prefix="/api")


class Obj(BaseModel):
    host: str = Field(max_length=300)
    name: str = Field(max_length=300)
    type: str = Field(max_length=40)
    object_id: str = Field(default="", max_length=200)


class Settings(BaseModel):
    """What a job should be. It never holds a credential."""
    name: str = Field(default="", max_length=60)
    description: str = Field(default="", max_length=250)
    objects: list[Obj] = Field(default=[], max_length=200)
    repository_id: str = Field(default="", max_length=100)
    retention_type: str = Field(default="RestorePoints", max_length=20)
    retention: int = 7
    indexing: bool = False
    scheduled: bool = True
    time: str = Field(default="22:00", max_length=5)
    days: str = Field(default="Everyday", max_length=20)
    retries: int = 3
    # Commvault: a new subclient in a backup set, or a plan for an existing one
    backupset: str = Field(default="", max_length=200)
    subclient: str = Field(default="", max_length=200)
    paths: list[str] = Field(default=[], max_length=100)
    policy: str = Field(default="", max_length=200)
    plan: str = Field(default="", max_length=200)


class Request(BaseModel):
    connection_id: str = Field(max_length=64)
    settings: Settings


class Template(BaseModel):
    name: str = Field(min_length=1, max_length=60)
    settings: Settings


def servers(org):
    """Connections and whether a job can be created on each, with the reason when it cannot."""
    rows = db.all_rows(
        "select c.id, c.name, c.vendor, c.data_agent_id, c.access_mode, c.allow_configuration, c.paused, "
        "a.actions_allowed, a.last_seen > now() - interval '3 minutes' as online, s.capabilities "
        "from connection c join agent a on a.id = c.data_agent_id left join server s on s.agent_id = c.data_agent_id "
        "and s.source = c.vendor where c.org_id = %s order by lower(c.name)", org)
    for row in rows:
        create = (row.pop("capabilities") or {}).get("create" if row["vendor"] == "veeam" else "cv_create_subclient") or {}
        row["reason"] = (
            "Not validated on a real server yet, so nothing is sent." if create.get("status") != "available" else
            "The connection is read-only." if row["access_mode"] != "operations" else
            "Configuration changes are not allowed on this connection." if not row["allow_configuration"] else
            "The connection is paused." if row["paused"] else
            "Operations are turned off where this connection runs." if not row["actions_allowed"] else
            "The connection is offline." if not row["online"] else "")
    return rows


@router.get("/onboarding")
def overview(t=Depends(tenant)):
    org = t["org_id"]
    expire(org)
    mine = servers(org)
    repositories = db.all_rows(
        "select agent_id, component_id, type, name, total_bytes, free_bytes, status, meta from component where org_id = %s "
        "and source = 'veeam' and present and type in ('repository', 'scaleout') order by lower(name)", org)
    objects = db.all_rows("select agent_id, host, name, type, object_id from inventory_object where org_id = %s "
                          "order by lower(name) limit 5000", org)
    protected = {(r["agent_id"], r["name"].lower()) for r in db.all_rows(
        "select agent_id, name from asset where org_id = %s and source = 'veeam' and present", org)}
    requests = db.all_rows(
        "select r.id, r.connection_id, r.settings, r.submitted, r.created_by, r.updated_at, c.name as server, "
        "a.status, a.detail from onboarding_request r join connection c on c.id = r.connection_id "
        "left join action_request a on a.id = r.action_id where r.org_id = %s order by r.updated_at desc limit 200", org)
    templates = db.all_rows("select distinct on (name) name, version, settings, saved_by, saved_at from "
                            "onboarding_template where org_id = %s order by name, version desc", org)
    commvault = db.all_rows(
        "select agent_id, component_id, type, name, meta from component where org_id = %s and source = 'commvault' "
        "and present and type in ('backupset', 'subclient', 'plan', 'storagepolicy') order by lower(name) limit 5000", org)
    return {"commvault": commvault, "servers": mine, "repositories": repositories, "objects": objects, "requests": requests,
            "templates": templates,
            # a name not found among backups is a candidate to check, not proof that it is unprotected
            "candidates": [o for o in objects if o["type"] == "VirtualMachine"
                           and (o["agent_id"], o["name"].lower()) not in protected]}


def owned(org, connection_id):
    found = next((s for s in servers(org) if s["id"] == connection_id), None)
    if not found:
        raise HTTPException(404, "Connected server not found.")
    return found


def may_create(t, server):
    resource = access.resource_for(t["org_id"], server["data_agent_id"], server["vendor"])
    if not t["principal"].can("jobs.create", resource):
        raise HTTPException(403, "You may not create backup jobs on this server.")
    return resource


@router.post("/onboarding/requests")
def save_draft(body: Request, t=Depends(tenant)):
    may_create(t, owned(t["org_id"], body.connection_id))
    request_id = new_id()
    db.run("insert into onboarding_request (id, org_id, connection_id, settings, created_by) values (%s, %s, %s, %s, %s)",
           request_id, t["org_id"], body.connection_id, Jsonb(body.settings.model_dump()), t["user"]["email"])
    audit(t["org_id"], t["user"]["email"], "onboarding.draft", body.settings.name or request_id)
    return {"id": request_id}


@router.delete("/onboarding/requests/{request_id}")
def delete_draft(request_id: str, t=Depends(tenant)):
    row = db.one("select connection_id from onboarding_request where id = %s and org_id = %s and not submitted",
                 request_id, t["org_id"])
    if not row:
        raise HTTPException(404, "Draft not found.")
    may_create(t, owned(t["org_id"], row["connection_id"]))
    db.run("delete from onboarding_request where id = %s", request_id)
    audit(t["org_id"], t["user"]["email"], "onboarding.delete", request_id)
    return {"ok": True}


def submit(t, request_id, approved_settings=None):
    org, email = t["org_id"], t["user"]["email"]
    row = db.one("select connection_id, settings, submitted from onboarding_request where id = %s and org_id = %s",
                 request_id, org)
    if not row:
        raise HTTPException(404, "Request not found.")
    if row["submitted"]:
        raise HTTPException(409, "This request has already been submitted.")
    settings = row["settings"]
    if approved_settings is not None and approved_settings != settings:
        raise HTTPException(409, "The request changed after it was approved.")
    server = owned(org, row["connection_id"])
    if server["reason"]:
        raise HTTPException(409, server["reason"])
    agent = server["data_agent_id"]
    if server["vendor"] == "commvault":
        existing = settings.get("subclient")
        request_operation(t, {
            "agent_id": agent, "source": "commvault", "component_id": existing or settings.get("backupset") or "",
            "operation": "cv_assign_plan" if existing else "cv_create_subclient",
            "name": "" if existing else settings["name"], "paths": [] if existing else settings["paths"],
            "policy": "" if existing else settings["policy"], "plan": settings["plan"] if existing else "",
            "scan": False, "power_on": False, "reason": "Onboarding", "request_id": request_id})
        return settings["name"] or existing
    try:
        name = veeam_jobs.spec(settings)["name"]
    except ValueError as err:
        raise HTTPException(400, str(err)) from None
    if not db.one("select 1 from component where org_id = %s and agent_id = %s and source = 'veeam' and present and "
                  "component_id = any(%s)", org, agent,
                  [f"repository:{settings['repository_id']}", f"scaleout:{settings['repository_id']}"]):
        raise HTTPException(400, "That repository is not on this backup server.")
    for chosen in settings["objects"]:
        if not db.one("select 1 from inventory_object where org_id = %s and agent_id = %s and host = %s and name = %s "
                      "and type = %s", org, agent, chosen["host"], chosen["name"], chosen["type"]):
            raise HTTPException(400, f"“{chosen['name']}” is not in this server's inventory.")
    if db.one("select 1 from job where org_id = %s and agent_id = %s and source = 'veeam' and lower(name) = lower(%s)",
              org, agent, name):
        raise HTTPException(409, "A job with this name already exists.")
    if t.get("approved_by"):
        may_create(t, server)
    else:
        approvals.authorize(t, "jobs.create", access.resource_for(org, agent, "veeam"), "onboarding",
                            {"request_id": request_id, "settings": settings},
                            f"Create Veeam backup job “{name}” on {server['name']}")
    with db.transaction() as conn:
        conn.execute("select 1 from agent where id = %s for update", (agent,))  # one submission at a time
        if conn.execute("select 1 from action_request where agent_id = %s and source = 'veeam' and action = 'create' "
                        "and lower(job_name) = lower(%s) and status = any(%s)", (agent, name, list(OPEN))).fetchone():
            raise HTTPException(409, "A job with this name is already being created.")
        action_id = new_id()
        conn.execute(
            "insert into action_request (id, org_id, agent_id, source, job_id, job_name, action, requested_by, status, "
            "expires_at, requester_type, requester_id, approved_by, requester_context, payload) values "
            "(%s, %s, %s, 'veeam', %s, %s, 'create', %s, 'queued', now() + interval '5 minutes', %s, %s, %s, %s, %s)",
            (action_id, org, agent, request_id, name, email, t["kind"], t["user"]["id"], t.get("approved_by", ""),
             Jsonb({k: v for k, v in t["context"].items() if k in ("context.network", "context.mfa")}), Jsonb(settings)))
        record(conn, action_id, "requested", f"Requested by {email}.")
        record(conn, action_id, "authorized", "Permission, connection settings, repository and workloads checked.")
        record(conn, action_id, "queued", "Waiting to be sent to the backup server.")
        conn.execute("update onboarding_request set submitted = true, action_id = %s, updated_at = now() where id = %s",
                     (action_id, request_id))
    audit(org, email, "operation.create", name, "ok", "queued", job_resource(agent, "veeam", request_id))
    return name


@router.post("/onboarding/requests/{request_id}/submit")
def submit_request(request_id: str, t=Depends(tenant)):
    return {"message": f"The request for “{submit(t, request_id)}” is queued."}


@approvals.handler("onboarding")
def approved(t, payload):
    return f"Creation of “{submit(t, payload['request_id'], payload['settings'])}” queued."


@router.post("/onboarding/templates")
def save_template(body: Template, t=Depends(tenant)):
    org = t["org_id"]
    # a template is for any server, so what belongs to one server is not kept
    kept = body.settings.model_dump(exclude={"name", "objects", "repository_id"})
    db.run("insert into onboarding_template (org_id, name, version, settings, saved_by) select %s, %s, "
           "coalesce(max(version), 0) + 1, %s, %s from onboarding_template where org_id = %s and name = %s",
           org, body.name.strip(), Jsonb(kept), t["user"]["email"], org, body.name.strip())
    audit(org, t["user"]["email"], "onboarding.template", body.name.strip())
    return {"ok": True}
