"""Who did what. Never pass passwords, tokens or webhook addresses as the detail."""

from . import db


def audit(org_id, actor, action, target="", outcome="ok", detail=""):
    db.run("insert into audit_event (org_id, actor, action, target, outcome, detail) values (%s, %s, %s, %s, %s, %s)",
           org_id, actor, action, target[:300], outcome, detail[:500])
