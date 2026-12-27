"""Who did what. Never pass passwords, tokens or webhook addresses as the detail."""

from . import db


def job_resource(agent_id, source, job_id):
    return f"job:{agent_id}:{source}:{job_id}"


def audit(org_id, actor, action, target="", outcome="ok", detail="", resource=""):
    db.run("insert into audit_event (org_id, actor, action, target, outcome, detail, resource) "
           "values (%s, %s, %s, %s, %s, %s, %s)", org_id, actor, action, target[:300], outcome, detail[:500], resource)
