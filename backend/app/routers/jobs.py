"""Dashboard, history, job actions, activity and reports."""

import csv
import io
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, Field

from .. import db
from ..config import HISTORY_DAYS
from ..deps import admin, tenant
from ..security import new_id
from .agents import STATES, agents, expire_actions
from .agents import identity

router = APIRouter(prefix="/api")

SINCE = "at > now() - make_interval(days => %s)"


class Action(BaseModel):
    agent_id: str = Field(max_length=64)
    source: Literal["veeam", "commvault"]
    job_id: str = Field(max_length=200)
    action: Literal["start", "stop", "retry"]


@router.get("/dashboard")
def dashboard(t=Depends(tenant)):
    org = t["org_id"]
    jobs = db.all_rows("select j.agent_id, a.name as agent, a.actions_allowed, j.source, j.job_id, j.name, j.type, "
                       "j.state, j.raw_status, j.last_run, j.actions from job j join agent a on a.id = j.agent_id "
                       "where j.org_id = %s", org)
    jobs.sort(key=lambda j: (STATES.index(j["state"]), j["name"].lower()))
    recent = {}
    for row in db.all_rows(
            "select agent_id, source, job_id, name, state, at from (select agent_id, source, job_id, name, state, at, id, "
            "row_number() over (partition by agent_id, source, case when source = 'commvault' then name else job_id end "
            "order by at desc, id desc) as n "
            "from job_event where org_id = %s and state in ('success', 'warning', 'failed') "
            "and at > now() - interval '30 days') latest where n <= 10 order by at, id", org):
        key = (row["agent_id"], row["source"], identity(row["source"], row["job_id"], row["name"]))
        recent.setdefault(key, []).append({"state": row["state"], "at": row["at"]})
    for job in jobs:
        job["recent"] = recent.get((job["agent_id"], job["source"], identity(job["source"], job["job_id"], job["name"])), [])
    can_act = t["is_admin"]
    for job in jobs:
        if not (can_act and job.pop("actions_allowed")):
            job["actions"] = []
        job.pop("actions_allowed", None)
    broken = db.all_rows("select a.name as agent, s.source, s.error from source_status s join agent a "
                         "on a.id = s.agent_id where a.org_id = %s and not s.ok", org)
    trend = db.all_rows(
        "select to_char(d, 'YYYY-MM-DD') as day, "
        "count(e.id) filter (where e.state = 'success') as success, "
        "count(e.id) filter (where e.state = 'warning') as warning, "
        "count(e.id) filter (where e.state = 'failed') as failed "
        "from generate_series((now() at time zone 'utc')::date - 13, (now() at time zone 'utc')::date, "
        "interval '1 day') d left join job_event e on e.org_id = %s and (e.at at time zone 'utc')::date = d::date "
        "and e.at > now() - make_interval(days => %s) group by d order by d", org, HISTORY_DAYS)
    return {"jobs": jobs, "agents": agents(t)["agents"], "broken": broken, "trend": trend}


@router.post("/actions")
def queue_action(body: Action, t=Depends(admin)):
    expire_actions(t["org_id"])
    with db.transaction() as conn:
        # Locking the agent row stops two admins queueing the same action at once.
        agent = conn.execute("select actions_allowed from agent where id = %s and org_id = %s for update",
                             (body.agent_id, t["org_id"])).fetchone()
        job = agent and conn.execute("select name, actions from job where agent_id = %s and source = %s "
                                     "and job_id = %s", (body.agent_id, body.source, body.job_id)).fetchone()
        if not job:
            raise HTTPException(404, "Job not found.")
        if not agent["actions_allowed"]:
            raise HTTPException(409, "Actions are turned off on this agent.")
        if body.action not in job["actions"]:
            raise HTTPException(409, "That action is not available for this job.")
        if conn.execute("select 1 from action_request where agent_id = %s and source = %s and job_id = %s "
                        "and status in ('queued', 'sent')", (body.agent_id, body.source, body.job_id)).fetchone():
            raise HTTPException(409, "An action for this job is already in progress.")
        conn.execute("insert into action_request (id, org_id, agent_id, source, job_id, job_name, action, "
                     "requested_by, status, expires_at) values (%s, %s, %s, %s, %s, %s, %s, %s, 'queued', "
                     "now() + interval '5 minutes')",
                     (new_id(), t["org_id"], body.agent_id, body.source, body.job_id, job["name"],
                      body.action, t["user"]["email"]))
    return {"message": f"{body.action.title()} queued for “{job['name']}”."}


@router.get("/activity")
def activity(t=Depends(tenant)):
    expire_actions(t["org_id"])
    return {"actions": db.all_rows("select id, created_at, requested_by, action, job_name, status, detail "
                                   "from action_request where org_id = %s order by created_at desc limit 300",
                                   t["org_id"])}


@router.get("/history")
def history(t=Depends(tenant)):
    days = HISTORY_DAYS
    events = db.all_rows(f"select id, at, source, name, state, last_run from job_event where org_id = %s "
                         f"and {SINCE} order by id desc limit 500", t["org_id"], days)
    return {"days": days, "events": events}


@router.get("/reports")
def reports(t=Depends(tenant)):
    days = HISTORY_DAYS
    rows = db.all_rows(f"select source, count(*) as results, count(*) filter (where state <> 'failed') as good "
                       f"from job_event where org_id = %s and state in ('success', 'warning', 'failed') "
                       f"and {SINCE} group by source", t["org_id"], days)
    return {"days": days, "sources": rows}


def cell(value):
    text = value.isoformat() if hasattr(value, "isoformat") else str(value if value is not None else "")
    # A leading =, +, - or @ would be run as a formula by spreadsheet programs.
    return "'" + text if text.startswith(("=", "+", "-", "@", "\t", "\r")) else text


@router.get("/reports/export.csv")
def export(t=Depends(tenant)):
    rows = db.all_rows(f"select at, source, name, state, last_run from job_event where org_id = %s and {SINCE} "
                       f"order by id desc limit 50000", t["org_id"], HISTORY_DAYS)
    out = io.StringIO()
    writer = csv.writer(out, quoting=csv.QUOTE_ALL)
    writer.writerow(["recorded", "product", "job", "status", "run_started"])
    writer.writerows([cell(v) for v in row.values()] for row in rows)
    return Response(out.getvalue(), media_type="text/csv",
                    headers={"Content-Disposition": 'attachment; filename="backup-report.csv"'})
