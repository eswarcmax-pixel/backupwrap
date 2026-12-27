"""Administration of access: people, groups, roles, policies, approvals, service accounts, sessions, reviews."""

from datetime import datetime, timedelta, timezone
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from psycopg.errors import UniqueViolation
from psycopg.types.json import Jsonb
from pydantic import BaseModel, Field

from .. import db
from ..audit import audit
from ..deps import SERVICE_PREFIX, tenant
from ..iam import access, approvals, engine
from ..iam.permissions import ALL, MODULES, NOT_FOR_SERVICES, RESERVED
from ..security import digest, new_id, secrets

router = APIRouter(prefix="/api")
STEP_UP_MINUTES = 10


def who(t):
    return t["user"]["email"]


def fresh(t):
    """Sensitive changes need the password or code to have been entered recently."""
    if t["context"].get("context.auth_age_minutes", 1e9) > STEP_UP_MINUTES:
        raise HTTPException(401 if t["kind"] == "service" else 428, "Confirm your password to continue.")


def may_grant(t, permissions, role_key=""):
    """Nobody passes on more than they hold for the whole organization."""
    if role_key == "owner" and "owner" not in t["principal"].subject["subject.roles"]:
        raise HTTPException(403, "Only an owner can grant the owner role.")
    missing = set(permissions) - t["principal"].org_wide()
    if missing:
        audit(t["org_id"], who(t), "access.denied", role_key, "denied", "delegation: " + ", ".join(sorted(missing)))
        raise HTTPException(403, "You cannot grant more than you hold yourself.")


def one(table, org_id, ident):
    row = db.one(f"select * from {table} where id = %s and org_id = %s", ident, org_id)  # table names are ours
    if not row:
        raise HTTPException(404, "Not found.")
    return row


def scope_names(org_id):
    with db.unscoped():
        sites = {r["id"]: r["name"] for r in db.all_rows("select id, name from site where org_id = %s", org_id)}
        servers = {}
        for r in db.all_rows("select x.agent_id, x.source, coalesce(c.name, a.name || ' ' || initcap(x.source)) as name "
                             "from server x join agent a on a.id = x.agent_id left join connection c on "
                             "c.data_agent_id = x.agent_id and c.vendor = x.source where x.org_id = %s", org_id):
            servers[f"{r['agent_id']}:{r['source']}"] = r["name"]
        workloads = {r["id"]: r["name"] for r in db.all_rows(
            "select id, name from asset where org_id = %s and present order by lower(name)", org_id)}
    return {"site": sites, "server": servers, "workload": workloads, "org": {"": "Whole organization"}}


def assignments_of(org_id):
    names = scope_names(org_id)
    catalogue = access.roles(org_id)
    rows = db.all_rows("select * from role_assignment where org_id = %s order by created_at", org_id)
    for r in rows:
        r.pop("org_id")
        r["role_name"] = catalogue.get(r["role"], {}).get("name", r["role"])
        r["scope_name"] = names[r["scope_type"]].get(r["scope_id"], "removed resource")
        r["expired"] = bool(r["expires_at"]) and r["expires_at"] < datetime.now(timezone.utc)
    return rows


@router.get("/iam/catalog")
def catalog(t=Depends(tenant)):
    org = t["org_id"]
    return {
        "modules": [{"name": name, "permissions": [{"key": k, "text": v} for k, v in group.items()]}
                    for name, group in MODULES],
        "reserved": [{"key": k, "text": v} for k, v in RESERVED.items()],
        "roles": [{"id": k, **{**v, "permissions": sorted(v["permissions"])}} for k, v in access.roles(org).items()],
        "scopes": scope_names(org),
        "attributes": engine.ATTRIBUTES, "operators": engine.OPERATORS,
        "mine": sorted(t["principal"].org_wide()),
    }


@router.get("/iam/users")
def users(t=Depends(tenant)):
    org = t["org_id"]
    members = db.all_rows(
        "select m.id, m.user_id, m.role, m.status, m.department, m.team, m.clearance, m.created_at, u.name, u.email, "
        "u.totp_secret is not null as two_factor, (select max(last_seen) from session s where s.user_id = u.id) "
        "as last_seen, (select max(at) from audit_event e where e.org_id = m.org_id and e.actor = u.email "
        "and e.action = 'auth.sign_in' and e.outcome = 'ok') as last_sign_in "
        "from member m join users u on u.id = m.user_id where m.org_id = %s order by lower(u.name)", org)
    groups = db.all_rows("select * from user_group where org_id = %s order by lower(name)", org)
    for g in groups:
        g.pop("org_id")
        g["members"] = [r["member_id"] for r in db.all_rows("select member_id from group_member where group_id = %s",
                                                            g["id"])]
    return {"members": members, "groups": groups, "assignments": assignments_of(org),
            "invitations": db.all_rows("select id, email, role, expires_at, expires_at < now() as expired "
                                       "from invitation where org_id = %s order by email", org)}


class Member(BaseModel):
    role: Literal["owner", "admin", "member", "none"]
    status: Literal["active", "suspended"]
    department: str = Field(default="", max_length=60)
    team: str = Field(default="", max_length=60)
    clearance: int = Field(default=0, ge=0, le=10)


def revoke_access(org_id, user_id, email, reason):
    """Cut off what is in flight: sessions looking at this organization and operations not yet sent."""
    db.run("delete from session where user_id = %s and (org_id = %s or org_id is null)", user_id, org_id)
    with db.unscoped():
        db.run("update action_request set status = 'expired', detail = %s where org_id = %s and requester_id = %s "
               "and status in ('requested', 'authorized', 'queued')", reason, org_id, user_id)
        db.run("update approval set status = 'cancelled', result = %s where org_id = %s and requester_id = %s "
               "and status = 'pending'", reason, org_id, user_id)


@router.put("/iam/users/{member_id}")
def change_user(member_id: str, body: Member, t=Depends(tenant)):
    org = t["org_id"]
    row = one("member", org, member_id)
    if row["user_id"] == t["user"]["id"]:
        raise HTTPException(403, "You cannot change your own access.")
    catalogue = access.roles(org)
    if row["role"] == "owner" or body.role == "owner":
        may_grant(t, catalogue["owner"]["permissions"], "owner")
    if body.role != "none":
        may_grant(t, catalogue[body.role]["permissions"], body.role)
    person = db.one("select email from users where id = %s", row["user_id"])
    db.run("update member set role = %s, status = %s, department = %s, team = %s, clearance = %s where id = %s",
           body.role, body.status, body.department.strip(), body.team.strip(), body.clearance, member_id)
    if body.status == "suspended" and row["status"] != "suspended":
        revoke_access(org, row["user_id"], person["email"], "The requester was suspended.")
    audit(org, who(t), "user.change", person["email"], detail=f"{row['role']}/{row['status']} -> {body.role}/{body.status}")
    return {"ok": True}


@router.delete("/iam/invitations/{invitation_id}")
def cancel_invitation(invitation_id: str, t=Depends(tenant)):
    row = db.one("delete from invitation where id = %s and org_id = %s returning email", invitation_id, t["org_id"])
    if not row:
        raise HTTPException(404, "Not found.")
    audit(t["org_id"], who(t), "user.invitation_cancel", row["email"])
    return {"ok": True}


class Group(BaseModel):
    name: str = Field(min_length=1, max_length=60)
    description: str = Field(default="", max_length=200)


@router.post("/iam/groups")
def add_group(body: Group, t=Depends(tenant)):
    group_id = new_id()
    try:
        db.run("insert into user_group (id, org_id, name, description) values (%s, %s, %s, %s)",
               group_id, t["org_id"], body.name.strip(), body.description.strip())
    except UniqueViolation:
        raise HTTPException(409, "A group with that name exists.") from None
    audit(t["org_id"], who(t), "group.create", body.name)
    return {"id": group_id}


def group_permissions(org_id, group_id):
    catalogue = access.roles(org_id)
    return {p for a in db.all_rows("select role from role_assignment where org_id = %s and principal_type = 'group' "
                                   "and principal_id = %s", org_id, group_id)
            for p in catalogue.get(a["role"], {}).get("permissions", ())}


@router.delete("/iam/groups/{group_id}")
def remove_group(group_id: str, t=Depends(tenant)):
    row = one("user_group", t["org_id"], group_id)
    may_grant(t, group_permissions(t["org_id"], group_id))
    db.run("delete from role_assignment where org_id = %s and principal_type = 'group' and principal_id = %s",
           t["org_id"], group_id)
    db.run("delete from user_group where id = %s", group_id)
    audit(t["org_id"], who(t), "group.delete", row["name"])
    return {"ok": True}


class Members(BaseModel):
    members: list[str] = Field(max_length=500)


@router.put("/iam/groups/{group_id}/members")
def set_members(group_id: str, body: Members, t=Depends(tenant)):
    org = t["org_id"]
    row = one("user_group", org, group_id)
    may_grant(t, group_permissions(org, group_id))  # joining a group receives its roles
    valid = {r["id"]: r["user_id"] for r in db.all_rows("select id, user_id from member where org_id = %s", org)}
    current = {r["member_id"] for r in db.all_rows("select member_id from group_member where group_id = %s", group_id)}
    wanted = set(body.members) & set(valid)
    if any(valid[m] == t["user"]["id"] for m in wanted ^ current) and group_permissions(org, group_id):
        raise HTTPException(403, "You cannot change your own access.")
    with db.transaction() as conn:
        conn.execute("delete from group_member where group_id = %s", (group_id,))
        for member_id in wanted:
            conn.execute("insert into group_member values (%s, %s)", (group_id, member_id))
    audit(org, who(t), "group.members", row["name"], detail=f"+{len(wanted - current)} -{len(current - wanted)}")
    return {"ok": True}


class Assignment(BaseModel):
    principal_type: Literal["user", "group", "service"]
    principal_id: str = Field(max_length=64)
    role: str = Field(max_length=64)
    scope_type: Literal["org", "site", "server", "workload"]
    scope_id: str = Field(default="", max_length=200)
    expires_at: datetime | None = None


TABLES = {"user": "member", "group": "user_group", "service": "service_account"}


def check_assignment(t, body):
    org = t["org_id"]
    catalogue = access.roles(org)
    role = catalogue.get(body["role"])
    if not role:
        raise HTTPException(404, "Role not found.")
    target = one(TABLES[body["principal_type"]], org, body["principal_id"])
    if body["principal_type"] == "user" and target["user_id"] == t["user"]["id"]:
        raise HTTPException(403, "You cannot change your own access.")
    if body["principal_type"] == "service" and role["permissions"] & NOT_FOR_SERVICES:
        raise HTTPException(400, "That role includes powers a service account may not hold.")
    if body["scope_type"] == "org":
        body["scope_id"] = ""
    elif body["scope_id"] not in scope_names(org)[body["scope_type"]]:
        raise HTTPException(404, "That resource does not exist.")
    may_grant(t, role["permissions"], body["role"])
    return role


@approvals.handler("role_assignment")
def apply_assignment(t, payload):
    body = dict(payload)
    check_assignment(t, body)  # the requester must still be allowed to grant it
    try:
        db.run("insert into role_assignment (id, org_id, principal_type, principal_id, role, scope_type, scope_id, "
               "expires_at, created_by) values (%s, %s, %s, %s, %s, %s, %s, %s, %s)", new_id(), t["org_id"],
               body["principal_type"], body["principal_id"], body["role"], body["scope_type"], body["scope_id"],
               body["expires_at"], t["user"]["email"])
    except UniqueViolation:
        raise HTTPException(409, "That assignment exists already.") from None
    audit(t["org_id"], t["user"]["email"], "role.assign", body["principal_id"],
          detail=f"{body['role']} on {body['scope_type']} {body['scope_id']}")
    return "Role assigned."


@router.post("/iam/assignments")
def assign(body: Assignment, t=Depends(tenant)):
    payload = body.model_dump(mode="json")
    if body.expires_at and body.expires_at <= datetime.now(timezone.utc):
        raise HTTPException(400, "The expiry is in the past.")
    role = check_assignment(t, payload)
    approvals.authorize(t, "users.manage", None, "role_assignment", payload, f"Assign the role {role['name']}")
    apply_assignment(t, payload)
    return {"ok": True}


@router.delete("/iam/assignments/{assignment_id}")
def unassign(assignment_id: str, t=Depends(tenant)):
    org = t["org_id"]
    row = one("role_assignment", org, assignment_id)
    role = access.roles(org).get(row["role"])
    if role:
        may_grant(t, role["permissions"], row["role"])
    db.run("delete from role_assignment where id = %s", assignment_id)
    audit(org, who(t), "role.unassign", row["principal_id"], detail=row["role"])
    return {"ok": True}


class Role(BaseModel):
    name: str = Field(min_length=1, max_length=60)
    description: str = Field(default="", max_length=200)
    permissions: list[str] = Field(min_length=1, max_length=100)


@router.post("/iam/roles")
def add_role(body: Role, t=Depends(tenant)):
    if set(body.permissions) - set(ALL):
        raise HTTPException(400, "Unknown or reserved permission.")
    may_grant(t, body.permissions, body.name)
    role_id = new_id()
    try:
        db.run("insert into custom_role (id, org_id, name, description, permissions) values (%s, %s, %s, %s, %s)",
               role_id, t["org_id"], body.name.strip(), body.description.strip(), sorted(set(body.permissions)))
    except UniqueViolation:
        raise HTTPException(409, "A role with that name exists.") from None
    audit(t["org_id"], who(t), "role.create", body.name, detail=", ".join(sorted(body.permissions)))
    return {"id": role_id}


@router.delete("/iam/roles/{role_id}")
def remove_role(role_id: str, t=Depends(tenant)):
    org = t["org_id"]
    row = one("custom_role", org, role_id)
    may_grant(t, row["permissions"], row["name"])
    db.run("delete from role_assignment where org_id = %s and role = %s", org, role_id)
    db.run("delete from custom_role where id = %s", role_id)
    audit(org, who(t), "role.delete", row["name"])
    return {"ok": True}


# ---- policies ----

class Policy(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    document: dict


@router.get("/iam/policies")
def policies(t=Depends(tenant)):
    org = t["org_id"]
    rows = db.all_rows("select id, name, status, version, document, updated_at from access_policy "
                       "where org_id = %s order by lower(name)", org)
    active = [r for r in rows if r["status"] == "active"]
    for row in rows:
        row["warnings"] = engine.lint(row["document"]) + engine.overlaps(
            row["document"], [o for o in active if o["id"] != row["id"]])
        row["history"] = db.all_rows("select version, name, author, at, activated_by, activated_at from "
                                     "access_policy_version where policy_id = %s order by version desc", row["id"])
    return {"policies": rows}


def cleaned(body):
    try:
        return engine.validate(body.document)
    except (ValueError, TypeError, AttributeError) as err:
        raise HTTPException(400, str(err) or "The policy is not valid.") from None


def keep_version(policy_id, version, name, document, author):
    db.run("insert into access_policy_version (policy_id, version, name, document, author) values (%s, %s, %s, %s, %s)",
           policy_id, version, name, Jsonb(document), author)


@router.post("/iam/policies")
def add_policy(body: Policy, t=Depends(tenant)):
    document, policy_id = cleaned(body), new_id()
    try:
        db.run("insert into access_policy (id, org_id, name, document) values (%s, %s, %s, %s)",
               policy_id, t["org_id"], body.name.strip(), Jsonb(document))
    except UniqueViolation:
        raise HTTPException(409, "A policy with that name exists.") from None
    keep_version(policy_id, 1, body.name.strip(), document, who(t))
    audit(t["org_id"], who(t), "policy.create", body.name)
    return {"id": policy_id, "warnings": engine.lint(document)}


class PolicyChange(Policy):
    version: int  # the version that was edited, so two editors cannot silently overwrite each other


@router.put("/iam/policies/{policy_id}")
def change_policy(policy_id: str, body: PolicyChange, t=Depends(tenant)):
    org = t["org_id"]
    row = one("access_policy", org, policy_id)
    document = cleaned(body)
    if row["status"] == "active":
        raise HTTPException(409, "Disable the policy before editing it.")
    if not db.run("update access_policy set name = %s, document = %s, version = version + 1, status = 'draft', "
                  "updated_at = now() where id = %s and version = %s", body.name.strip(), Jsonb(document),
                  policy_id, body.version):
        raise HTTPException(409, "Someone else changed this policy. Reload and try again.")
    keep_version(policy_id, body.version + 1, body.name.strip(), document, who(t))
    audit(org, who(t), "policy.change", body.name, detail=f"version {body.version + 1}")
    return {"ok": True, "warnings": engine.lint(document)}


@router.delete("/iam/policies/{policy_id}")
def remove_policy(policy_id: str, t=Depends(tenant)):
    row = one("access_policy", t["org_id"], policy_id)
    if row["status"] == "active":
        raise HTTPException(409, "Disable the policy before deleting it.")
    db.run("delete from access_policy where id = %s", policy_id)
    audit(t["org_id"], who(t), "policy.delete", row["name"])
    return {"ok": True}


class Status(BaseModel):
    status: Literal["active", "disabled"]
    version: int


@router.post("/iam/policies/{policy_id}/status")
def policy_status(policy_id: str, body: Status, t=Depends(tenant)):
    fresh(t)
    org = t["org_id"]
    row = one("access_policy", org, policy_id)
    if not db.run("update access_policy set status = %s, updated_at = now() where id = %s and version = %s",
                  body.status, policy_id, body.version):
        raise HTTPException(409, "Someone else changed this policy. Reload and try again.")
    if body.status == "active":
        db.run("update access_policy_version set activated_by = %s, activated_at = now() where policy_id = %s "
               "and version = %s", who(t), policy_id, body.version)
    audit(org, who(t), "policy.activate" if body.status == "active" else "policy.disable", row["name"],
          detail=f"version {body.version}")
    return {"ok": True}


class Simulation(BaseModel):
    principal_type: Literal["user", "service"] = "user"
    principal_id: str = Field(max_length=64)  # member id or service account id
    permission: str = Field(max_length=60)
    resource_type: Literal["org", "server", "workload"] = "org"
    resource_id: str = Field(default="", max_length=200)
    mfa: bool = True
    network: str = Field(default="", max_length=60)


@router.post("/iam/simulate")
def simulate(body: Simulation, t=Depends(tenant)):
    """What would be decided, and why. Changes nothing."""
    org = t["org_id"]
    if body.permission not in ALL and body.permission not in RESERVED:
        raise HTTPException(400, "Unknown permission.")
    row = one(TABLES[body.principal_type], org, body.principal_id)
    context = {"context.mfa": body.mfa, "context.auth_age_minutes": 0, "context.network": body.network or None}
    principal = access.Principal(org, body.principal_type, row["user_id"] if body.principal_type == "user" else row["id"],
                                 context)
    resource = None
    if body.resource_type != "org":
        with db.unscoped():
            known = access.servers(org)
            found = known if body.resource_type == "server" else access.assets(org, known)
        resource = found.get(body.resource_id)
        if not resource:
            raise HTTPException(404, "That resource does not exist.")
    if not principal.active:
        return {"allowed": False, "reason": "The account is suspended, revoked or expired.", "matched": [],
                "granted_by": [], "approvals": 0}
    decision = principal.decide(body.permission, resource)
    catalogue = access.roles(org)
    for grant in decision["granted_by"]:
        grant["role"] = catalogue.get(grant["role"], {}).get("name", grant["role"])
    return decision


class Attributes(BaseModel):
    resource_type: Literal["server", "workload"]
    resource_id: str = Field(max_length=200)
    environment: str = Field(default="", max_length=40)
    tags: list[str] = Field(default=[], max_length=20)


@router.put("/iam/resource-attributes")
def set_attributes(body: Attributes, t=Depends(tenant)):
    org = t["org_id"]
    if body.resource_id not in scope_names(org)[body.resource_type]:
        raise HTTPException(404, "That resource does not exist.")
    tags = sorted({x.strip()[:40] for x in body.tags if x.strip()})
    db.run("insert into resource_attribute values (%s, %s, %s, %s, %s) on conflict (org_id, resource_type, "
           "resource_id) do update set environment = excluded.environment, tags = excluded.tags",
           org, body.resource_type, body.resource_id, body.environment.strip(), tags)
    audit(org, who(t), "resource.attributes", body.resource_id, detail=f"{body.environment} {tags}")
    return {"ok": True}


# ---- approvals ----

@router.get("/approvals")
def list_approvals(t=Depends(tenant)):
    org = t["org_id"]
    db.run("update approval set status = 'expired' where org_id = %s and status = 'pending' and expires_at < now()", org)
    sees_all = t["principal"].can("approvals.view")
    rows = db.all_rows(
        "select id, kind, permission, summary, requester, requester_id, justification, ticket, steps, status, result, "
        "created_at, expires_at from approval where org_id = %s and (%s or requester_id = %s) "
        "order by (status <> 'pending'), created_at desc limit 200", org, sees_all, t["user"]["id"])
    for row in rows:
        row["decisions"] = db.all_rows("select approver, approved, comment, at from approval_decision "
                                       "where approval_id = %s order by at", row["id"])
        row["mine"] = row.pop("requester_id") == t["user"]["id"]
    return {"approvals": rows, "can_decide": t["principal"].can("approvals.decide")}


class Justification(BaseModel):
    justification: str = Field(min_length=5, max_length=1000)
    ticket: str = Field(default="", max_length=80)


def own_pending(t, approval_id):
    row = db.one("select * from approval where id = %s and org_id = %s and requester_id = %s and status = 'pending'",
                 approval_id, t["org_id"], t["user"]["id"])
    if not row:
        raise HTTPException(404, "No pending request of yours with that id.")
    return row


@router.put("/approvals/{approval_id}")
def justify(approval_id: str, body: Justification, t=Depends(tenant)):
    own_pending(t, approval_id)
    if db.one("select 1 from approval_decision where approval_id = %s", approval_id):
        raise HTTPException(409, "Someone has already decided on it, so it cannot change.")
    db.run("update approval set justification = %s, ticket = %s where id = %s",
           body.justification.strip(), body.ticket.strip(), approval_id)
    return {"ok": True}


@router.post("/approvals/{approval_id}/cancel")
def cancel(approval_id: str, t=Depends(tenant)):
    row = own_pending(t, approval_id)
    db.run("update approval set status = 'cancelled' where id = %s", approval_id)
    audit(t["org_id"], who(t), "approval.cancel", row["summary"])
    return {"ok": True}


class Decision(BaseModel):
    approve: bool
    comment: str = Field(default="", max_length=500)


@router.post("/approvals/{approval_id}/decide")
def decide(approval_id: str, body: Decision, t=Depends(tenant)):
    fresh(t)
    org = t["org_id"]
    row = db.one("select * from approval where id = %s and org_id = %s", approval_id, org)
    if not row:
        raise HTTPException(404, "Not found.")
    if row["requester_id"] == t["user"]["id"]:
        audit(org, who(t), "access.denied", row["summary"], "denied", "self-approval")
        raise HTTPException(403, "You cannot approve your own request.")
    # The approver needs the authority over the same resource.
    server = row["payload"].get("server")
    resource = access.resource_for(org, *server.split(":")) if server else None
    if not t["principal"].can("approvals.decide", resource):
        raise HTTPException(403, "Your approval authority does not cover this resource.")
    if body.approve and not row["justification"]:
        raise HTTPException(409, "The requester has not given a justification yet.")
    with db.transaction() as conn:
        current = conn.execute("select * from approval where id = %s for update", (approval_id,)).fetchone()
        if current["status"] != "pending" or current["expires_at"] < datetime.now(timezone.utc):
            raise HTTPException(409, "This request is no longer open.")
        if conn.execute("select 1 from approval_decision where approval_id = %s and approver_id = %s",
                        (approval_id, t["user"]["id"])).fetchone():
            raise HTTPException(409, "You have already decided.")
        conn.execute("insert into approval_decision (approval_id, approver_id, approver, approved, comment) "
                     "values (%s, %s, %s, %s, %s)", (approval_id, t["user"]["id"], who(t), body.approve, body.comment))
        given = conn.execute("select approver from approval_decision where approval_id = %s and approved",
                             (approval_id,)).fetchall()
        final = not body.approve or len(given) >= current["steps"]
        status = "pending" if not final else "approved" if body.approve else "rejected"
        conn.execute("update approval set status = %s where id = %s", (status, approval_id))
    audit(org, who(t), "approval.approve" if body.approve else "approval.reject", row["summary"], detail=body.comment)
    if status != "approved":
        return {"status": status}
    with db.unscoped():  # it runs as the requester, not with the approver's view of the data
        ok, result = approvals.execute({**current, "approved_by": ", ".join(g["approver"] for g in given)})
    status = "executed" if ok else "failed"
    db.run("update approval set status = %s, result = %s where id = %s", status, result[:500], approval_id)
    audit(org, row["requester"], "approval.execute", row["summary"], "ok" if ok else "denied", result[:300])
    return {"status": status, "result": result}


# ---- service accounts ----

class Service(BaseModel):
    name: str = Field(min_length=1, max_length=60)
    days: int = Field(default=90, ge=1, le=365)


@router.get("/iam/service-accounts")
def service_accounts(t=Depends(tenant)):
    org = t["org_id"]
    rows = db.all_rows("select id, name, expires_at, revoked_at, last_used, last_ip, created_by, created_at "
                       "from service_account where org_id = %s order by lower(name)", org)
    held = assignments_of(org)
    for row in rows:
        row["assignments"] = [a for a in held if a["principal_type"] == "service" and a["principal_id"] == row["id"]]
    return {"accounts": rows}


def issue(account_id, days):
    token = SERVICE_PREFIX + secrets.token_urlsafe(32)
    db.run("update service_account set token_hash = %s, expires_at = %s, revoked_at = null where id = %s",
           digest(token), datetime.now(timezone.utc) + timedelta(days=days), account_id)
    return {"id": account_id, "token": token}  # shown once; only the hash is kept


@router.post("/iam/service-accounts")
def add_service(body: Service, t=Depends(tenant)):
    fresh(t)
    account_id = new_id()
    try:
        db.run("insert into service_account (id, org_id, name, created_by) values (%s, %s, %s, %s)",
               account_id, t["org_id"], body.name.strip(), who(t))
    except UniqueViolation:
        raise HTTPException(409, "A service account with that name exists.") from None
    audit(t["org_id"], who(t), "service.create", body.name)
    return issue(account_id, body.days)


@router.post("/iam/service-accounts/{account_id}/rotate")
def rotate(account_id: str, body: Service, t=Depends(tenant)):
    fresh(t)
    row = one("service_account", t["org_id"], account_id)
    catalogue = access.roles(t["org_id"])
    for a in db.all_rows("select role from role_assignment where principal_type = 'service' and principal_id = %s",
                         account_id):  # a new secret hands its powers to whoever rotates it
        may_grant(t, catalogue.get(a["role"], {}).get("permissions", ()), a["role"])
    audit(t["org_id"], who(t), "service.rotate", row["name"])
    return issue(account_id, body.days)


@router.delete("/iam/service-accounts/{account_id}")
def revoke_service(account_id: str, t=Depends(tenant)):
    row = one("service_account", t["org_id"], account_id)
    db.run("update service_account set revoked_at = now(), token_hash = null where id = %s", account_id)
    with db.unscoped():
        db.run("update action_request set status = 'expired', detail = 'The service account was revoked.' "
               "where org_id = %s and requester_id = %s and status in ('requested', 'authorized', 'queued')",
               t["org_id"], account_id)
    audit(t["org_id"], who(t), "service.revoke", row["name"])
    return {"ok": True}


# ---- sessions and own access ----

SESSIONS = ("select s.id, s.created_at, s.last_seen, s.expires_at, s.ip, s.agent, s.mfa, u.email, u.name "
            "from session s join users u on u.id = s.user_id ")


@router.get("/iam/sessions")
def sessions(t=Depends(tenant)):
    rows = db.all_rows(SESSIONS + "join member m on m.user_id = u.id and m.org_id = %s where not s.mfa_pending "
                       "and s.expires_at > now() and (s.org_id = %s or s.org_id is null) order by s.last_seen desc",
                       t["org_id"], t["org_id"])
    return {"sessions": [{**r, "current": r["id"] == t["user"].get("session_id")} for r in rows]}


@router.delete("/iam/sessions/{session_id}")
def end_session(session_id: str, t=Depends(tenant)):
    row = db.one("delete from session s using member m where s.id = %s and m.user_id = s.user_id and m.org_id = %s "
                 "and (s.org_id = %s or s.org_id is null) returning s.user_id", session_id, t["org_id"], t["org_id"])
    if not row:
        raise HTTPException(404, "Session not found.")
    audit(t["org_id"], who(t), "session.revoke", row["user_id"])
    return {"ok": True}


@router.get("/iam/me")
def mine(t=Depends(tenant)):
    org = t["org_id"]
    catalogue, names = access.roles(org), scope_names(org)
    rows = db.all_rows(SESSIONS + "where s.user_id = %s and not s.mfa_pending and s.expires_at > now() "
                       "order by s.last_seen desc", t["user"]["id"])
    return {
        "sessions": [{**r, "current": r["id"] == t["user"]["session_id"]} for r in rows],
        "assignments": [{"role": catalogue[a["role"]]["name"], "via": a["via"],
                         "scope": a["scope_type"], "scope_name": names[a["scope_type"]].get(a["scope_id"], ""),
                         "expires_at": a.get("expires_at")} for a in t["principal"].assignments],
        "permissions": t["principal"].held(),
    }


@router.delete("/iam/me/sessions/{session_id}")
def end_own_session(session_id: str, t=Depends(tenant)):
    if not db.run("delete from session where id = %s and user_id = %s", session_id, t["user"]["id"]):
        raise HTTPException(404, "Session not found.")
    audit(t["org_id"], who(t), "session.revoke", who(t))
    return {"ok": True}


# ---- security settings ----

class Settings(BaseModel):
    require_mfa: bool
    session_hours: int = Field(ge=1, le=168)


@router.get("/iam/settings")
def settings(t=Depends(tenant)):
    return db.one("select require_mfa, session_hours from org_security where org_id = %s", t["org_id"]) \
        or {"require_mfa": False, "session_hours": 168}


@router.put("/iam/settings")
def save_settings(body: Settings, t=Depends(tenant)):
    fresh(t)
    if body.require_mfa and not t["user"]["totp_secret"]:
        raise HTTPException(409, "Turn on two-factor sign-in for yourself first, or you would be locked out.")
    db.run("insert into org_security values (%s, %s, %s) on conflict (org_id) do update set "
           "require_mfa = excluded.require_mfa, session_hours = excluded.session_hours",
           t["org_id"], body.require_mfa, body.session_hours)
    audit(t["org_id"], who(t), "settings.security", detail=f"mfa {body.require_mfa}, {body.session_hours}h")
    return {"ok": True}


# ---- access reviews ----

class Review(BaseModel):
    name: str = Field(min_length=1, max_length=80)


@router.get("/iam/reviews")
def reviews(t=Depends(tenant)):
    rows = db.all_rows("select id, name, created_by, created_at, completed_at from access_review where org_id = %s "
                       "order by created_at desc limit 20", t["org_id"])
    for row in rows:
        row["items"] = db.all_rows("select id, kind, principal, detail, decision, decided_by, decided_at "
                                   "from access_review_item where review_id = %s order by principal, detail", row["id"])
    return {"reviews": rows}


@router.post("/iam/reviews")
def start_review(body: Review, t=Depends(tenant)):
    org, review_id = t["org_id"], new_id()
    catalogue = access.roles(org)
    people = {r["id"]: r for r in db.all_rows(
        "select m.id, m.role, m.status, u.email, (select max(last_seen) from session s where s.user_id = u.id) "
        "as last_seen from member m join users u on u.id = m.user_id where m.org_id = %s", org)}
    groups = {r["id"]: r["name"] for r in db.all_rows("select id, name from user_group where org_id = %s", org)}
    services = {r["id"]: r for r in db.all_rows("select id, name, last_used from service_account "
                                                "where org_id = %s and revoked_at is null", org)}
    items = []
    for member_id, m in people.items():
        if m["role"] != "none":
            items.append(("base", member_id, m["email"], f"{catalogue[m['role']]['name']} (membership), "
                          f"{m['status']}, last seen {m['last_seen']:%Y-%m-%d}" if m["last_seen"] else
                          f"{catalogue[m['role']]['name']} (membership), {m['status']}, no recent sign-in"))
    for a in assignments_of(org):
        if a["expired"]:
            continue
        name = (people.get(a["principal_id"], {}).get("email") or groups.get(a["principal_id"])
                or services.get(a["principal_id"], {}).get("name") or "removed")
        label = {"user": name, "group": f"group {name}", "service": f"service {name}"}[a["principal_type"]]
        until = f", until {a['expires_at']:%Y-%m-%d}" if a["expires_at"] else ""
        items.append(("assignment", a["id"], label, f"{a['role_name']} on {a['scope_name']}{until}"))
    with db.transaction() as conn:
        conn.execute("insert into access_review (id, org_id, name, created_by) values (%s, %s, %s, %s)",
                     (review_id, org, body.name.strip(), who(t)))
        for kind, reference, principal, detail in items:
            conn.execute("insert into access_review_item (id, review_id, kind, reference, principal, detail) "
                         "values (%s, %s, %s, %s, %s, %s)", (new_id(), review_id, kind, reference, principal, detail))
    audit(org, who(t), "review.start", body.name)
    return {"id": review_id}


class Verdict(BaseModel):
    keep: bool


@router.post("/iam/reviews/{review_id}/items/{item_id}")
def review_item(review_id: str, item_id: str, body: Verdict, t=Depends(tenant)):
    org = t["org_id"]
    review = one("access_review", org, review_id)
    item = db.one("select * from access_review_item where id = %s and review_id = %s", item_id, review_id)
    if not item or review["completed_at"]:
        raise HTTPException(404, "Nothing to decide.")
    if item["decision"]:
        raise HTTPException(409, "Already decided.")
    if not body.keep:  # removing goes through the same guards as removing by hand
        if item["kind"] == "base":
            row = db.one("select * from member where id = %s and org_id = %s", item["reference"], org)
            if row:
                change_user(row["id"], Member(role="none", status=row["status"], department=row["department"],
                                              team=row["team"], clearance=row["clearance"]), t)
        elif db.one("select 1 from role_assignment where id = %s and org_id = %s", item["reference"], org):
            unassign(item["reference"], t)
    db.run("update access_review_item set decision = %s, decided_by = %s, decided_at = now() where id = %s",
           "keep" if body.keep else "removed", who(t), item_id)
    audit(org, who(t), "review.keep" if body.keep else "review.remove", item["principal"], detail=item["detail"])
    return {"ok": True}


@router.post("/iam/reviews/{review_id}/complete")
def complete_review(review_id: str, t=Depends(tenant)):
    review = one("access_review", t["org_id"], review_id)
    if db.one("select 1 from access_review_item where review_id = %s and decision is null", review_id):
        raise HTTPException(409, "Decide every line first.")
    db.run("update access_review set completed_at = now() where id = %s", review_id)
    audit(t["org_id"], who(t), "review.complete", review["name"])
    return {"ok": True}
