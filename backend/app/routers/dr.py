"""Disaster recovery plans: ordered, typed steps; a dry run that only reads; and drills people record.

Nothing runs by itself. In a run, a person takes the steps one at a time: a failover is requested through the same
operation, permission, connection mode and second-person approval as on the replica's own page, and counts as done
only once the backup server has confirmed it.
"""

from datetime import datetime, timezone
from typing import Literal, Optional

from fastapi import APIRouter, Depends, HTTPException
from psycopg.errors import UniqueViolation
from psycopg.types.json import Jsonb
from pydantic import BaseModel, Field

from .. import db
from ..audit import audit
from ..deps import tenant
from ..security import new_id
from .infra import request_operation

router = APIRouter(prefix="/api")


class Step(BaseModel):
    type: Literal["failover", "recovery", "manual"]
    title: str = Field(min_length=1, max_length=120)
    note: str = Field(default="", max_length=1000)
    agent_id: str = Field(default="", max_length=64)
    component_id: str = Field(default="", max_length=200)  # the replica, for a failover step
    asset_id: str = Field(default="", max_length=64)  # the workload, for a recovery step


class Plan(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    description: str = Field(default="", max_length=500)
    rpo_hours: int = Field(ge=1, le=8760)
    rto_hours: int = Field(ge=1, le=8760)
    steps: list[Step] = Field(min_length=1, max_length=100)
    version: int = 0  # the version being replaced


class Drill(BaseModel):
    result: Literal["passed", "partial", "failed"]
    minutes: Optional[int] = Field(default=None, ge=0, le=100000)
    note: str = Field(min_length=1, max_length=2000)


def check_references(org, steps):
    for number, step in enumerate(steps, 1):
        if step.type == "failover" and not db.one(
                "select 1 from component where org_id = %s and agent_id = %s and component_id = %s and type = 'replica'",
                org, step.agent_id, step.component_id):
            raise HTTPException(400, f"Step {number} does not name a replica.")
        if step.type == "recovery" and not db.one("select 1 from asset where org_id = %s and id = %s", org, step.asset_id):
            raise HTTPException(400, f"Step {number} does not name a workload.")


def plan_of(org, plan_id):
    row = db.one("select p.*, v.steps from dr_plan p join dr_plan_version v on v.plan_id = p.id and v.version = "
                 "p.version where p.id = %s and p.org_id = %s", plan_id, org)
    if not row:
        raise HTTPException(404, "Plan not found.")
    return row


def examine(org, plan):
    """What is known now about each step. A step that cannot be checked says so; it is never counted as ready."""
    findings = []
    for number, step in enumerate(plan["steps"], 1):
        state, detail = "unknown", "A manual step cannot be checked."
        if step["type"] == "failover":
            found = db.one(
                "select c.name, c.raw_status, c.present, s.ok, s.last_success, co.access_mode, co.allow_failover from "
                "component c join server s on s.agent_id = c.agent_id and s.source = c.source left join connection co "
                "on co.data_agent_id = c.agent_id and co.vendor = c.source where c.org_id = %s and c.agent_id = %s and "
                "c.component_id = %s", org, step["agent_id"], step["component_id"])
            if not found or not found["present"]:
                state, detail = "blocked", "The replica is no longer reported."
            elif not found["ok"]:
                state, detail = "unknown", "The backup server could not be read, so the replica's state is old."
            elif found["raw_status"] != "Ready":
                state, detail = "blocked", f"The replica is in state {found['raw_status']}."
            elif found["access_mode"] != "operations" or not found["allow_failover"]:
                state, detail = "blocked", "BackupWrap may not fail over on this connection; use the vendor console."
            else:
                state, detail = "ready", "The replica is Ready and failover is allowed. The age of its points is not collected."
        elif step["type"] == "recovery":
            found = db.one("select max(p.created) as latest from recovery_point p join asset a on a.id = p.asset_id "
                           "where p.org_id = %s and a.id = %s and a.present and coalesce(p.malware, 'Clean') = 'Clean'",
                           org, step["asset_id"])
            if not found["latest"]:
                state, detail = "blocked", "No restore point without a malware mark is known."
            else:
                hours = (datetime.now(timezone.utc) - found["latest"]).total_seconds() / 3600
                state = "ready" if hours <= plan["rpo_hours"] else "blocked"
                detail = f"Newest unmarked restore point is {hours:.0f} h old; the objective is {plan['rpo_hours']} h."
        findings.append({"step": number, "title": step["title"], "state": state, "detail": detail})
    return findings


@router.get("/dr/plans")
def plans(t=Depends(tenant)):
    org = t["org_id"]
    found = db.all_rows("select p.*, v.steps from dr_plan p join dr_plan_version v on v.plan_id = p.id and "
                        "v.version = p.version where p.org_id = %s order by lower(p.name)", org)
    drills = db.all_rows("select plan_id, version, kind, result, minutes, note, findings, by_email, at from dr_drill "
                         "where org_id = %s order by id desc limit 500", org)
    versions = db.all_rows("select plan_id, version, by_email, at from dr_plan_version where org_id = %s "
                           "order by version desc", org)
    for plan in found:
        mine = [d for d in drills if d["plan_id"] == plan["id"]]
        plan["drills"] = mine[:50]
        plan["versions"] = [v for v in versions if v["plan_id"] == plan["id"]]
        exercise = next((d for d in mine if d["kind"] == "exercise"), None)
        plan["exercised"] = exercise and {"at": exercise["at"], "result": exercise["result"],
                                          "current": exercise["version"] == plan["version"],
                                          "within_rto": None if exercise["minutes"] is None
                                          else exercise["minutes"] <= plan["rto_hours"] * 60}
    return {"plans": found,
            "replicas": db.all_rows("select agent_id, component_id, name from component where org_id = %s and "
                                    "type = 'replica' and present order by lower(name)", org),
            "workloads": db.all_rows("select id, name from asset where org_id = %s and present order by lower(name) "
                                     "limit 2000", org)}


def store(conn, org, plan_id, version, body, email):
    conn.execute("insert into dr_plan_version (plan_id, org_id, version, steps, by_email) values (%s, %s, %s, %s, %s)",
                 (plan_id, org, version, Jsonb([s.model_dump() for s in body.steps]), email))


@router.post("/dr/plans")
def create(body: Plan, t=Depends(tenant)):
    org, email, plan_id = t["org_id"], t["user"]["email"], new_id()
    check_references(org, body.steps)
    try:
        with db.transaction() as conn:
            conn.execute("insert into dr_plan (id, org_id, name, description, rpo_hours, rto_hours) values "
                         "(%s, %s, %s, %s, %s, %s)",
                         (plan_id, org, body.name, body.description, body.rpo_hours, body.rto_hours))
            store(conn, org, plan_id, 1, body, email)
    except UniqueViolation:
        raise HTTPException(409, "A plan with that name exists.") from None
    audit(org, email, "dr.plan.create", body.name)
    return {"id": plan_id}


@router.put("/dr/plans/{plan_id}")
def update(plan_id: str, body: Plan, t=Depends(tenant)):
    org, email = t["org_id"], t["user"]["email"]
    plan = plan_of(org, plan_id)
    check_references(org, body.steps)
    try:
        with db.transaction() as conn:
            changed = conn.execute(
                "update dr_plan set name = %s, description = %s, rpo_hours = %s, rto_hours = %s, version = version + 1, "
                "updated_at = now() where id = %s and version = %s",
                (body.name, body.description, body.rpo_hours, body.rto_hours, plan_id, body.version)).rowcount
            if not changed:
                raise HTTPException(409, "The plan changed since you opened it. Reload and try again.")
            store(conn, org, plan_id, body.version + 1, body, email)
    except UniqueViolation:
        raise HTTPException(409, "A plan with that name exists.") from None
    audit(org, email, "dr.plan.update", plan["name"], "ok", f"version {body.version + 1}")
    return {"ok": True}


@router.delete("/dr/plans/{plan_id}")
def delete(plan_id: str, t=Depends(tenant)):
    plan = plan_of(t["org_id"], plan_id)
    db.run("delete from dr_plan where id = %s", plan_id)
    audit(t["org_id"], t["user"]["email"], "dr.plan.delete", plan["name"])
    return {"ok": True}


def keep(org, plan, kind, result, minutes, note, findings, email):
    db.run("insert into dr_drill (plan_id, org_id, version, kind, result, minutes, note, findings, by_email) values "
           "(%s, %s, %s, %s, %s, %s, %s, %s, %s)", plan["id"], org, plan["version"], kind, result, minutes, note,
           Jsonb(findings), email)
    audit(org, email, f"dr.{kind}", plan["name"], "ok", result)


@router.post("/dr/plans/{plan_id}/dry-run")
def dry_run(plan_id: str, t=Depends(tenant)):
    org = t["org_id"]
    plan = plan_of(org, plan_id)
    findings = examine(org, plan)
    states = {f["state"] for f in findings}
    result = "blocked" if "blocked" in states else "unknown" if "unknown" in states else "ready"
    keep(org, plan, "dry_run", result, None, "", findings, t["user"]["email"])
    return {"result": result, "findings": findings}


@router.post("/dr/plans/{plan_id}/drills")
def record(plan_id: str, body: Drill, t=Depends(tenant)):
    """The outcome of an exercise, as the person who ran it saw it."""
    org = t["org_id"]
    keep(org, plan_of(org, plan_id), "exercise", body.result, body.minutes, body.note, [], t["user"]["email"])
    return {"ok": True}


class Act(BaseModel):
    action: Literal["request", "done", "failed", "skipped"]
    note: str = Field(default="", max_length=1000)


def run_of(org, run_id):
    row = db.one("select r.*, p.name from dr_run r join dr_plan p on p.id = r.plan_id where r.id = %s and r.org_id = %s",
                 run_id, org)
    if not row:
        raise HTTPException(404, "Run not found.")
    return row


def operation_of(org, run, step):
    """The newest failover asked for on this step's replica since the run began, whoever asked."""
    if step["type"] != "failover":
        return None
    return db.one("select status, detail, requested_by, approved_by from action_request where org_id = %s and "
                  "agent_id = %s and source = 'veeam' and job_id = %s and action = 'failover_now' and created_at >= %s "
                  "order by created_at desc limit 1", org, step["agent_id"], step["component_id"], run["started_at"])


@router.get("/dr/runs")
def runs(t=Depends(tenant)):
    org = t["org_id"]
    found = db.all_rows("select r.*, p.name from dr_run r join dr_plan p on p.id = r.plan_id where r.org_id = %s "
                        "order by r.started_at desc limit 20", org)
    for run in found:
        if run["status"] == "running":
            run["operation"] = operation_of(org, run, run["steps"][len(run["results"])])
    return {"runs": found}


@router.post("/dr/plans/{plan_id}/runs")
def start(plan_id: str, t=Depends(tenant)):
    org, email, run_id = t["org_id"], t["user"]["email"], new_id()
    plan = plan_of(org, plan_id)
    try:
        db.run("insert into dr_run (id, org_id, plan_id, version, steps, started_by) values (%s, %s, %s, %s, %s, %s)",
               run_id, org, plan_id, plan["version"], Jsonb(plan["steps"]), email)
    except UniqueViolation:
        raise HTTPException(409, "This plan already has a run in progress.") from None
    audit(org, email, "dr.run.start", plan["name"])
    return {"id": run_id}


def finish(org, run, status, results, email):
    db.run("update dr_run set results = %s, status = %s, ended_at = now() where id = %s", Jsonb(results), status, run["id"])
    result = "failed" if status == "aborted" else "passed" if all(r["result"] == "done" for r in results) else "partial"
    minutes = int((datetime.now(timezone.utc) - run["started_at"]).total_seconds() // 60)
    db.run("insert into dr_drill (plan_id, org_id, version, kind, result, minutes, note, findings, by_email) values "
           "(%s, %s, %s, 'run', %s, %s, %s, '[]', %s)", run["plan_id"], org, run["version"], result, minutes,
           "Stopped before the end." if status == "aborted" else "", email)
    audit(org, email, f"dr.run.{status}", run["name"], "ok", result)


@router.post("/dr/runs/{run_id}/steps/{number}")
def act(run_id: str, number: int, body: Act, t=Depends(tenant)):
    org, email = t["org_id"], t["user"]["email"]
    run = run_of(org, run_id)
    if run["status"] != "running" or number != len(run["results"]) + 1:
        raise HTTPException(409, "That is not the step the run is on. Reload and try again.")
    step = run["steps"][number - 1]
    operation = operation_of(org, run, step)
    if body.action == "request":
        if step["type"] != "failover":
            raise HTTPException(400, "Only a failover step can be requested from here.")
        return {"message": request_operation(t, {
            "agent_id": step["agent_id"], "source": "veeam", "component_id": step["component_id"],
            "operation": "failover_now", "name": "", "scan": False, "power_on": False,
            "reason": f"Recovery plan {run['name']}"[:200]})}
    if operation and operation["status"] in ("queued", "dispatched", "accepted", "running"):
        raise HTTPException(409, "The failover is still in progress.")
    if body.action == "done" and step["type"] == "failover" and (not operation or operation["status"] != "completed"):
        raise HTTPException(409, "No failover has been confirmed for this replica. Record it as failed or skipped.")
    if body.action != "done" and not body.note.strip():
        raise HTTPException(400, "Say why.")
    results = run["results"] + [{"result": body.action, "note": body.note, "by": email,
                                 "at": datetime.now(timezone.utc).isoformat()}]
    if not db.run("update dr_run set results = %s where id = %s and jsonb_array_length(results) = %s",
                  Jsonb(results), run_id, number - 1):
        raise HTTPException(409, "Someone else recorded this step. Reload and try again.")
    audit(org, email, "dr.run.step", run["name"], "ok", f"step {number}: {body.action}")
    if len(results) == len(run["steps"]):
        finish(org, run, "finished", results, email)
    return {"message": "Recorded."}


@router.post("/dr/runs/{run_id}/abort")
def abort(run_id: str, t=Depends(tenant)):
    org = t["org_id"]
    run = run_of(org, run_id)
    if run["status"] != "running":
        raise HTTPException(409, "That run is over.")
    finish(org, run, "aborted", run["results"], t["user"]["email"])
    return {"message": "Stopped. Operations already sent are not undone."}
