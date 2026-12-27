"""The versioned API for scripts and other systems, used with a service account's token.

Every call goes through the same authorization, scope limits, approval rules, rate limit and audit as the screens.
Only the fields listed here are returned, so the screens can change without breaking callers.
"""

from fastapi import APIRouter, Depends, HTTPException
from fastapi.openapi.utils import get_openapi

from .. import db
from ..deps import tenant
from ..operations import expire
from .jobs import Action, job_rows, request_action

router = APIRouter(prefix="/api/v1")


def pick(row, *names):
    return {name: row.get(name) for name in names}


def page(rows, limit, offset):
    limit, offset = min(max(limit, 1), 500), max(offset, 0)
    return {"data": rows[offset:offset + limit], "total": len(rows), "limit": limit, "offset": offset}


@router.get("/jobs", summary="Backup jobs you may see")
def jobs(limit: int = 100, offset: int = 0, t=Depends(tenant)):
    rows = [pick(r, "agent_id", "source", "job_id", "name", "type", "state", "raw_status", "last_run", "next_run",
                 "actions") for r in job_rows(t)]
    return page(rows, limit, offset)


@router.get("/workloads", summary="Protected workloads and their state")
def workloads(limit: int = 100, offset: int = 0, t=Depends(tenant)):
    rows = db.all_rows("select id, source, name, kind, platform, criticality, state, reason, latest_point, rpo_met "
                       "from asset where org_id = %s and present order by lower(name), id", t["org_id"])
    return page(rows, limit, offset)


@router.get("/incidents", summary="Open incidents")
def incidents(limit: int = 100, offset: int = 0, t=Depends(tenant)):
    rows = db.all_rows("select id, severity, kind, title, detail, opened_at, agent_id from incident where org_id = %s "
                       "and resolved_at is null order by opened_at desc, id", t["org_id"])
    return page(rows, limit, offset)


@router.get("/infrastructure", summary="Backup infrastructure components")
def infrastructure(limit: int = 100, offset: int = 0, t=Depends(tenant)):
    rows = db.all_rows("select agent_id, source, component_id, type, name, status, raw_status, total_bytes, free_bytes "
                       "from component where org_id = %s and present order by type, lower(name), component_id",
                       t["org_id"])
    return page(rows, limit, offset)


@router.post("/jobs/actions", status_code=202, summary="Ask for a job operation. Accepted is not completed.")
def act(body: Action, t=Depends(tenant)):
    request_action(t, body, body.action)
    row = db.one("select id, status from action_request where org_id = %s and agent_id = %s and source = %s and "
                 "job_id = %s and action = %s and requester_id = %s order by created_at desc limit 1", t["org_id"],
                 body.agent_id, body.source, body.job_id, body.action, t["user"]["id"])
    return {"operation_id": row["id"], "status": row["status"]}


@router.get("/operations/{operation_id}", summary="How an operation ended")
def operation(operation_id: str, t=Depends(tenant)):
    expire(t["org_id"])
    row = db.one("select id, action, source, agent_id, job_id, job_name, status, detail, created_at, updated_at from "
                 "action_request where id = %s and org_id = %s", operation_id, t["org_id"])
    if not row:
        raise HTTPException(404, "Operation not found.")
    return row


@router.get("/openapi.json", summary="This description")
def description(t=Depends(tenant)):
    spec = get_openapi(title="BackupWrap API", version="1.0.0", routes=router.routes)
    spec.setdefault("components", {})["securitySchemes"] = {"serviceAccount": {"type": "http", "scheme": "bearer"}}
    spec["security"] = [{"serviceAccount": []}]
    return spec
