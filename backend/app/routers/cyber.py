"""Security events the backup servers report, restore points they mark, and what can be shown about copies.

Only evidence that was read is used. A missing fact is "unknown", never a pass or a fail.
"""

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from .. import db
from ..audit import audit
from ..deps import tenant
from ..iam import access

router = APIRouter(prefix="/api")


def assess(copies, media, immutable):
    """3-2-1-1-0 for one workload, from the repositories its restore points are in."""
    return {
        # the workload itself is one copy; copies nobody reported cannot be ruled out
        "three_copies": "verified" if copies >= 2 else "unknown",
        "two_media": "verified" if len(media) >= 2 else "unknown",
        "off_site": "unknown",   # no repository reports where it physically is
        # a repository type that supports immutability does not show that a given point is immutable
        "immutable_or_offline": "supported" if immutable else "unknown",
        "no_verification_errors": "unknown",   # no verification results are collected
    }


@router.get("/cyber")
def overview(t=Depends(tenant)):
    org = t["org_id"]
    events = db.all_rows(
        "select c.agent_id, c.source, c.component_id, c.name, c.raw_status, c.status, c.meta, a.name as server, "
        "coalesce(i.state, 'new') as investigation, coalesce(i.assignee, '') as assignee from component c "
        "join agent a on a.id = c.agent_id left join investigation i on i.agent_id = c.agent_id and "
        "i.component_id = c.component_id where c.org_id = %s and c.type = 'malwareevent' "
        "order by c.meta->>'detected' desc nulls last limit 1000", org)
    repositories = db.all_rows("select c.agent_id, c.source, c.component_id, c.name, c.meta, a.name as server from "
                               "component c join agent a on a.id = c.agent_id where c.org_id = %s and c.present and "
                               "c.type = 'repository' order by lower(c.name)", org)
    known = {(r["agent_id"], r["component_id"].split(":", 1)[1]): r for r in repositories}
    workloads, marked = {}, []
    for point in db.all_rows(
            "select p.asset_id, p.point_id, p.created, p.malware, p.repository_id, x.name, x.agent_id from "
            "recovery_point p join asset x on x.id = p.asset_id where p.org_id = %s and x.present "
            "order by p.created desc limit 20000", org):
        if point["malware"] and point["malware"] != "Clean":
            marked.append(point)
        entry = workloads.setdefault(point["asset_id"], {"asset_id": point["asset_id"], "name": point["name"],
                                                         "copies": set(), "media": set(), "immutable": False})
        repository = known.get((point["agent_id"], point["repository_id"]))
        if repository:
            entry["copies"].add(point["repository_id"])
            entry["media"].add(repository["meta"].get("storage") or "unknown")
            entry["immutable"] = entry["immutable"] or bool(repository["meta"].get("immutability"))
    media = lambda e: e["media"] - {"unknown"}
    return {"events": events, "marked_points": marked[:500], "repositories": repositories,
            "protection": [{"asset_id": e["asset_id"], "name": e["name"],
                            **assess(len(e["copies"]), media(e), e["immutable"])}
                           for e in sorted(workloads.values(), key=lambda e: e["name"].lower())]}


class Note(BaseModel):
    agent_id: str
    component_id: str = Field(max_length=200)
    state: str = Field(pattern="^(new|investigating|resolved|false_positive)$")
    assignee: str = Field(default="", max_length=200)
    note: str = Field(default="", max_length=2000)


def event(t, agent_id, component_id):
    row = db.one("select source, name from component where org_id = %s and agent_id = %s and component_id = %s "
                 "and type = 'malwareevent'", t["org_id"], agent_id, component_id)
    if not row:
        raise HTTPException(404, "Security event not found.")
    return row


@router.get("/cyber/event")
def detail(agent_id: str, component_id: str, t=Depends(tenant)):
    org = t["org_id"]
    event(t, agent_id, component_id)
    notes = db.all_rows("select state, assignee, note, by_email, at from investigation_note where org_id = %s and "
                        "agent_id = %s and component_id = %s order by id desc limit 200", org, agent_id, component_id)
    return {"notes": notes}


@router.post("/cyber/event")
def record(body: Note, t=Depends(tenant)):
    """BackupWrap's own investigation record. The vendor's event and its severity are never changed."""
    org, email = t["org_id"], t["user"]["email"]
    row = event(t, body.agent_id, body.component_id)
    if not t["principal"].can("incidents.manage", access.resource_for(org, body.agent_id, row["source"])):
        raise HTTPException(403, "You may not investigate events of this server.")
    with db.transaction() as conn:
        conn.execute("insert into investigation (org_id, agent_id, component_id, state, assignee) values (%s, %s, %s, %s, %s) "
                     "on conflict (agent_id, component_id) do update set state = excluded.state, assignee = excluded.assignee",
                     (org, body.agent_id, body.component_id, body.state, body.assignee))
        conn.execute("insert into investigation_note (org_id, agent_id, component_id, state, assignee, note, by_email) "
                     "values (%s, %s, %s, %s, %s, %s, %s)",
                     (org, body.agent_id, body.component_id, body.state, body.assignee, body.note, email))
    audit(org, email, "security.investigate", row["name"], "ok", body.state)
    return {"ok": True}
