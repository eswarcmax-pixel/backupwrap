"""Sensitive operations: authorize, ask for approval where a policy says so, and run exactly what was approved."""

import json

from fastapi import HTTPException
from psycopg.types.json import Jsonb

from .. import db
from ..audit import audit
from ..security import digest, new_id
from . import access

EXPIRES_HOURS = 24
HANDLERS = {}  # kind -> function(t, payload) -> text


def handler(kind):
    def register(function):
        HANDLERS[kind] = function
        return function
    return register


def authorize(t, permission, resource, kind, payload, summary, minimum=0):
    """Return when the caller may do this now. Otherwise refuse, or file an approval request and say so."""
    with db.unscoped():
        decision = t["principal"].decide(permission, resource)
        if not decision["allowed"]:
            audit(t["org_id"], t["user"]["email"], "access.denied", summary, "denied",
                  f"{permission}: {decision['reason']}")
            raise HTTPException(403, decision["reason"] if decision["matched"] else "You do not have permission for this.")
        steps = max(decision["approvals"] or 0, minimum)
        if not steps:
            return
        request_approval(t, permission, kind, payload, summary, steps)
    raise HTTPException(409, "This needs approval. A request was filed: add a justification under Approval Requests.")


def request_approval(t, permission, kind, payload, summary, steps):
    fingerprint = digest(json.dumps([kind, permission, payload], sort_keys=True))
    db.run("update approval set status = 'expired' where org_id = %s and status = 'pending' and expires_at < now()",
           t["org_id"])
    context = {k: v for k, v in t["context"].items() if k in ("context.network", "context.mfa")}
    db.run("insert into approval (id, org_id, kind, permission, payload, digest, summary, requester_type, requester_id, "
           "requester, context, steps, expires_at) values (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, "
           "now() + make_interval(hours => %s)) on conflict do nothing",
           new_id(), t["org_id"], kind, permission, Jsonb(payload), fingerprint, summary, t["kind"], t["user"]["id"],
           t["user"]["email"], Jsonb(context), steps, EXPIRES_HOURS)
    audit(t["org_id"], t["user"]["email"], "approval.request", summary)


def execute(approval):
    """Run an approved request as its requester, checking again that they may still do it."""
    requester = {"org_id": approval["org_id"], "kind": approval["requester_type"],
                 "user": {"id": approval["requester_id"], "email": approval["requester"]},
                 "context": approval["context"], "approved_by": approval["approved_by"]}
    requester["principal"] = access.Principal(approval["org_id"], approval["requester_type"], approval["requester_id"],
                                              approval["context"])
    requester["is_admin"] = False
    if fingerprint_changed(approval):
        return False, "The stored request was altered, so it was not run."
    try:
        return True, HANDLERS[approval["kind"]](requester, approval["payload"]) or "Done."
    except HTTPException as err:
        return False, str(err.detail)


def fingerprint_changed(approval):
    return digest(json.dumps([approval["kind"], approval["permission"], approval["payload"]], sort_keys=True)) \
        != approval["digest"]
