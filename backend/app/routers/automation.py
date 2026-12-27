"""Automation rules, their dry run and history, and the licenses and certificates to keep an eye on."""

from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from .. import automation, db
from ..audit import audit
from ..deps import tenant
from ..security import new_id

router = APIRouter(prefix="/api")


class Rule(BaseModel):
    name: str = Field(min_length=1, max_length=60)
    trigger_state: Literal["failed", "warning"] = "failed"
    action: Literal["retry", "start"] = "retry"
    vendor: Literal["", "veeam", "commvault"] = ""
    exclude: str = Field(default="", max_length=60)
    cooldown_minutes: int = Field(default=60, ge=15, le=1440)


class Switch(BaseModel):
    enabled: bool


def rule_of(org, rule_id):
    row = db.one("select * from automation_rule where id = %s and org_id = %s", rule_id, org)
    if not row:
        raise HTTPException(404, "Rule not found.")
    return row


@router.get("/automation")
def overview(t=Depends(tenant)):
    org = t["org_id"]
    return {"rules": db.all_rows("select * from automation_rule where org_id = %s order by lower(name)", org),
            "runs": db.all_rows("select r.name as rule, x.job_name, x.outcome, x.at from automation_run x join "
                                "automation_rule r on r.id = x.rule_id where x.org_id = %s order by x.at desc limit 200", org)}


@router.post("/automation/rules")
def create(body: Rule, t=Depends(tenant)):
    org, rule_id = t["org_id"], new_id()
    if t["kind"] != "user":
        raise HTTPException(403, "A rule acts as a person, so a person creates it.")
    db.run("insert into automation_rule (id, org_id, name, trigger_state, action, vendor, exclude, cooldown_minutes, "
           "owner_id, owner) values (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)", rule_id, org, body.name,
           body.trigger_state, body.action, body.vendor, body.exclude, body.cooldown_minutes, t["user"]["id"],
           t["user"]["email"])
    audit(org, t["user"]["email"], "automation.create", body.name)
    return {"id": rule_id}


@router.get("/automation/rules/{rule_id}/dry-run")
def dry_run(rule_id: str, t=Depends(tenant)):
    """What the rule would do now. Nothing is queued."""
    return {"jobs": automation.matches(rule_of(t["org_id"], rule_id))}


@router.put("/automation/rules/{rule_id}")
def switch(rule_id: str, body: Switch, t=Depends(tenant)):
    row = rule_of(t["org_id"], rule_id)
    if body.enabled and row["owner_id"] != t["user"]["id"]:
        raise HTTPException(403, "A rule acts as its creator, so only they can turn it on.")
    db.run("update automation_rule set enabled = %s where id = %s", body.enabled, rule_id)
    audit(t["org_id"], t["user"]["email"], "automation.enable" if body.enabled else "automation.disable", row["name"])
    return {"ok": True}


@router.delete("/automation/rules/{rule_id}")
def delete(rule_id: str, t=Depends(tenant)):
    row = rule_of(t["org_id"], rule_id)
    db.run("delete from automation_rule where id = %s", rule_id)
    audit(t["org_id"], t["user"]["email"], "automation.delete", row["name"])
    return {"ok": True}


@router.post("/automation/stop")
def stop_all(t=Depends(tenant)):
    db.run("update automation_rule set enabled = false where org_id = %s", t["org_id"])
    audit(t["org_id"], t["user"]["email"], "automation.stop", "all rules")
    return {"ok": True}


@router.get("/administration")
def administration(t=Depends(tenant)):
    """Licenses and product versions as the servers report them. Unlike units are never added together."""
    org = t["org_id"]
    licenses = db.all_rows("select c.agent_id, c.source, c.component_id, c.name, c.raw_status, c.meta, a.name as server "
                           "from component c join agent a on a.id = c.agent_id where c.org_id = %s and c.present and "
                           "c.type = 'license' order by a.name", org)
    versions = db.all_rows("select s.agent_id, s.source, s.api_version, s.last_success, a.name as server from server s "
                           "join agent a on a.id = s.agent_id where s.org_id = %s order by a.name", org)
    return {"licenses": licenses, "versions": versions}
