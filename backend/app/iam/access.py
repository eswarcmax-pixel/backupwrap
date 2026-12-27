"""Loads who someone is and what they may reach, and limits their database queries to it."""

from contextlib import contextmanager
from datetime import datetime, timezone

from .. import db
from . import engine
from .permissions import BUILTIN


def roles(org_id):
    found = {key: {"name": name, "description": text, "permissions": set(p), "builtin": True}
             for key, (name, text, p) in BUILTIN.items()}
    for r in db.all_rows("select * from custom_role where org_id = %s", org_id):
        found[r["id"]] = {"name": r["name"], "description": r["description"], "permissions": set(r["permissions"]),
                          "builtin": False}
    return found


class Principal:
    """A member or service account of one organization, with its current assignments and the active policies."""

    def __init__(self, org_id, kind, ident, context=None):
        self.org_id, self.kind, self.id = org_id, kind, ident
        self.context = context or {}
        catalogue = roles(org_id)
        member, groups = None, []
        base = None
        if kind == "user":
            member = db.one("select * from member where org_id = %s and user_id = %s and status = 'active'", org_id, ident)
            if member:
                groups = db.all_rows("select g.id, g.name from group_member x join user_group g on g.id = x.group_id "
                                     "where x.member_id = %s", member["id"])
                base = member["role"] if member["role"] != "none" else None
        self.active = bool(member) if kind == "user" else bool(db.one(
            "select 1 from service_account where id = %s and org_id = %s and revoked_at is null "
            "and (expires_at is null or expires_at > now())", ident, org_id))
        self.member = member
        assignments = []
        if self.active:
            keys = [(kind, member["id"] if member else ident)] + [("group", g["id"]) for g in groups]
            for principal_type, principal_id in keys:
                for a in db.all_rows(
                        "select * from role_assignment where org_id = %s and principal_type = %s and principal_id = %s "
                        "and (expires_at is null or expires_at > now())", org_id, principal_type, principal_id):
                    role = catalogue.get(a["role"])
                    if role:
                        name = next((g["name"] for g in groups if g["id"] == principal_id), "")
                        assignments.append({**a, "permissions": role["permissions"],
                                            "via": f"group {name}" if name else "direct"})
            if base:
                assignments.append({"role": base, "scope_type": "org", "scope_id": "", "via": "membership",
                                    "permissions": catalogue[base]["permissions"]})
        self.assignments = assignments
        self.subject = {
            "subject.id": ident, "subject.groups": [g["id"] for g in groups],
            "subject.roles": sorted({a["role"] for a in assignments}),
            "subject.department": member["department"] if member else "", "subject.team": member["team"] if member else "",
            "subject.clearance": member["clearance"] if member else 0,
            "subject.sites": [a["scope_id"] for a in assignments if a["scope_type"] == "site"],
        }
        self.policies = db.all_rows("select id, name, document from access_policy where org_id = %s "
                                    "and status = 'active' order by name", org_id)

    def decide(self, permission, resource=None):
        context = dict(self.context)
        if resource is not None:
            context["context.maintenance"] = bool(resource.get("maintenance"))
        return engine.decide(permission, self.subject, self.assignments, self.policies, resource, context)

    def can(self, permission, resource=None):
        return self.decide(permission, resource)["allowed"]

    def held(self):
        """Permissions held at any scope, for deciding what to show. Each request is still checked."""
        return sorted({p for a in self.assignments for p in a["permissions"]})

    def org_wide(self):
        """Permissions held for the whole organization: what may be passed on to others."""
        return {p for a in self.assignments if a["scope_type"] == "org" for p in a["permissions"]}

    def unrestricted(self, permission):
        """Organization-wide, with no policy that could single out resources."""
        if not any(a["scope_type"] == "org" and permission in a["permissions"] for a in self.assignments):
            return False
        return not any(engine.matches_permission(p["document"]["permissions"], permission)
                       and any(c["attribute"].startswith("resource.") for c in p["document"]["conditions"])
                       for p in self.policies)


def attributes_of(org_id):
    return {(r["resource_type"], r["resource_id"]): r for r in db.all_rows(
        "select * from resource_attribute where org_id = %s", org_id)}


def maintenance(org_id):
    rows = db.all_rows("select agent_id from maintenance_window where org_id = %s and starts_at <= now() "
                       "and ends_at > now() and component_id is null", org_id)
    return {r["agent_id"] for r in rows}


def servers(org_id):
    """{'agent:source': resource attributes} for every server whose data is held."""
    extra, quiet = attributes_of(org_id), maintenance(org_id)
    found = {}
    for r in db.all_rows(
            "select x.agent_id, x.source, a.site_id, s.name as site from (select agent_id, source from server "
            "where org_id = %s union select data_agent_id, vendor from connection where org_id = %s) x "
            "join agent a on a.id = x.agent_id left join site s on s.id = a.site_id", org_id, org_id):
        key = f"{r['agent_id']}:{r['source']}"
        more = extra.get(("server", key), {})
        found[key] = {"resource.type": "server", "resource.server": key, "resource.vendor": r["source"],
                      "resource.site": r["site"], "resource.site_id": r["site_id"],
                      "resource.environment": more.get("environment"), "resource.tags": more.get("tags"),
                      "maintenance": None in quiet or r["agent_id"] in quiet}
    return found


def assets(org_id, known_servers):
    extra, found = attributes_of(org_id), {}
    for r in db.all_rows("select x.id, x.agent_id, x.source, x.kind, x.owner, x.criticality, x.site_id, "
                         "s.name as site from asset x left join site s on s.id = x.site_id where x.org_id = %s", org_id):
        server = known_servers.get(f"{r['agent_id']}:{r['source']}", {})
        more = extra.get(("workload", r["id"]), {})
        found[r["id"]] = {
            **server, "resource.type": "workload", "resource.workload": r["id"], "resource.vendor": r["source"],
            "resource.site": server.get("resource.site") or r["site"],
            "resource.site_id": server.get("resource.site_id") or r["site_id"],
            "resource.owner": r["owner"], "resource.criticality": r["criticality"],
            "resource.environment": more.get("environment") or server.get("resource.environment"),
            "resource.tags": more.get("tags") or server.get("resource.tags"),
        }
    return found


def visible(principal, permission):
    """None when everything is visible, else the database settings that limit a request."""
    if principal.unrestricted(permission):
        return None
    with db.unscoped():
        known = servers(principal.org_id)
        allowed = [k for k, r in known.items() if principal.can(permission, r)]
        workloads = [k for k, r in assets(principal.org_id, known).items() if principal.can(permission, r)]
        agents = {k.split(":")[0] for k in allowed}
        if workloads:  # an agent's name may be shown beside a workload read through it
            agents |= {r["agent_id"] for r in db.all_rows(
                "select agent_id from asset where id = any(%s) and agent_id is not null", workloads)}
        # A connection's records sit under a child agent; its parent names the program that reads it.
        agents |= {r["parent_id"] for r in db.all_rows(
            "select parent_id from agent where id = any(%s) and parent_id is not null", list(agents))}
    return {"bw.servers": ",".join(allowed), "bw.assets": ",".join(workloads), "bw.agents": ",".join(agents)}


def reaches(principal, permission):
    """Is there anything at all this permission applies to?"""
    return any(permission in a["permissions"] for a in principal.assignments)


def resource_for(org_id, agent_id, source):
    with db.unscoped():
        return servers(org_id).get(f"{agent_id}:{source}")


def org_members_with(org_id, permission):
    """Emails of active members who hold the permission for the whole organization right now."""
    found = set()
    for row in db.all_rows("select m.user_id, u.email from member m join users u on u.id = m.user_id "
                           "where m.org_id = %s and m.status = 'active'", org_id):
        if Principal(org_id, "user", row["user_id"]).unrestricted(permission):
            found.add(row["email"].lower())
    return found
