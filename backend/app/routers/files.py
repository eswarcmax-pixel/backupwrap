"""Restoring files from a restore point. Every step is permission-checked and audited; putting files back also
needs a second person. Only direct connections: a site agent cannot be browsed."""

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from backupwrap import veeam_files
from backupwrap.common import SourceError
from backupwrap.managed import Manager

from .. import db, direct, vault
from ..audit import audit
from ..deps import tenant
from ..iam import access, approvals
from ..security import new_id

router = APIRouter(prefix="/api/files")


class Open(BaseModel):
    agent_id: str = Field(max_length=64)
    point_id: str = Field(max_length=200)
    reason: str = Field(min_length=3, max_length=200)


class Folder(BaseModel):
    path: str = Field(default="", max_length=1000)
    skip: int = Field(default=0, ge=0, le=1_000_000)


class Items(BaseModel):
    paths: list[str] = Field(min_length=1, max_length=100)


def allowed(t, agent_id):
    resource = access.resource_for(t["org_id"], agent_id, "veeam")
    if not t["principal"].can("recovery.execute", resource):
        raise HTTPException(403, "You may not restore from this server.")
    return resource


def server(org, agent_id):
    """A signed-in connector for the connection, or why there is none."""
    with db.unscoped():
        row = db.one("select c.*, a.direct from connection c join agent a on a.id = c.agent_id where c.org_id = %s "
                     "and c.data_agent_id = %s and c.vendor = 'veeam'", org, agent_id)
    if not row or not row["direct"]:
        raise HTTPException(409, "File restore is only available on a direct Veeam connection.")
    if row["paused"] or row["access_mode"] != "operations" or not row["allow_recovery"] or not direct.OPERATIONS:
        raise HTTPException(409, "Restores are not allowed on this connection.")
    refused = direct.refusal(row["host"], row["port"])
    if refused:
        raise HTTPException(409, refused)
    manager = Manager(vault.Store(row["id"], direct.extra()), direct.OPERATIONS)
    source, state = manager.source(row)
    if not source:
        raise HTTPException(409, "No usable credential is stored for this connection.")
    return source


def vendor(work):
    try:
        return work()
    except SourceError as err:
        raise HTTPException(502, str(err)[:300]) from None


def session_of(t, session_id):
    row = db.one("select * from file_restore where id = %s and org_id = %s and closed_at is null", session_id, t["org_id"])
    if not row:
        raise HTTPException(404, "That restore session is not open.")
    allowed(t, row["agent_id"])
    if row["opened_by"] != t["user"]["email"]:
        raise HTTPException(403, "Only the person who opened this session may use it.")
    return row


def point_of(org, agent_id, point_id):
    row = db.one("select a.name, p.malware from recovery_point p join asset a on a.id = p.asset_id where p.org_id = %s "
                 "and a.agent_id = %s and a.source = 'veeam' and p.point_id = %s limit 1", org, agent_id, point_id)
    if not row:
        raise HTTPException(404, "Restore point not found.")
    return row


@router.post("")
def open_files(body: Open, t=Depends(tenant)):
    org, email = t["org_id"], t["user"]["email"]
    allowed(t, body.agent_id)
    point = point_of(org, body.agent_id, body.point_id)
    source = server(org, body.agent_id)
    session_id = vendor(lambda: veeam_files.open_session(source, body.point_id, body.reason))
    record = new_id()
    db.run("insert into file_restore (id, org_id, agent_id, point_id, machine, session_id, opened_by) values "
           "(%s, %s, %s, %s, %s, %s, %s)", record, org, body.agent_id, body.point_id, point["name"], session_id, email)
    audit(org, email, "files.open", point["name"], "ok", body.reason)
    return {"id": record, "marked": point["malware"] not in (None, "", "Clean")}


@router.post("/{session_id}/browse")
def browse(session_id: str, body: Folder, t=Depends(tenant)):
    row = session_of(t, session_id)
    source = server(t["org_id"], row["agent_id"])
    found = vendor(lambda: veeam_files.browse(source, row["session_id"], body.path, body.skip))
    audit(t["org_id"], t["user"]["email"], "files.browse", row["machine"], "ok", body.path[:500] or "(top)")
    return found


@router.post("/{session_id}/restore")
def restore(session_id: str, body: Items, t=Depends(tenant)):
    org, email = t["org_id"], t["user"]["email"]
    row = session_of(t, session_id)
    if point_of(org, row["agent_id"], row["point_id"])["malware"] not in (None, "", "Clean"):
        raise HTTPException(409, "This restore point is marked by malware detection. Files are not restored from it.")
    source = server(org, row["agent_id"])
    if not t.get("approved_by"):
        approvals.authorize(t, "recovery.execute", access.resource_for(org, row["agent_id"], "veeam"), "file-restore",
                            {"session_id": session_id, "paths": body.paths},
                            f"Restore {len(body.paths)} item(s) to {row['machine']}", minimum=1)
    done, detail = vendor(lambda: veeam_files.restore(source, row["session_id"], body.paths))
    audit(org, email, "files.restore", row["machine"], "ok" if done else "failed",
          f"{detail} {'; '.join(body.paths)}"[:500])
    return {"confirmed": done, "message": detail}


@approvals.handler("file-restore")
def approved(t, payload):
    return restore(payload["session_id"], Items(paths=payload["paths"]), t)


@router.delete("/{session_id}")
def close(session_id: str, t=Depends(tenant)):
    row = session_of(t, session_id)
    source = server(t["org_id"], row["agent_id"])
    vendor(lambda: veeam_files.close(source, row["session_id"]))
    db.run("update file_restore set closed_at = now() where id = %s", session_id)
    audit(t["org_id"], t["user"]["email"], "files.close", row["machine"])
    return {"ok": True}
