"""Authorization decisions. Pure functions: everything they need is passed in.

Order: a role must grant the permission on the resource (default deny); then active policies may only
take away: deny wins, "allow only when" conditions must hold, and approval may be required. An attribute
that is not known never helps the person asking.
"""

import ipaddress
import re
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

SUBJECT = ("subject.id", "subject.groups", "subject.roles", "subject.department", "subject.team", "subject.clearance",
           "subject.sites")
RESOURCE = ("resource.type", "resource.site", "resource.vendor", "resource.server", "resource.workload",
            "resource.environment", "resource.owner", "resource.criticality", "resource.tags")
CONTEXT = ("context.time", "context.mfa", "context.auth_age_minutes", "context.network", "context.maintenance")
ATTRIBUTES = SUBJECT + RESOURCE + CONTEXT
OPERATORS = ("eq", "neq", "in", "not_in", "contains", "lte", "gte", "within", "in_network")
EFFECTS = ("deny", "allow", "require_approval")
WINDOW = re.compile(r"^([01]\d|2[0-3]):[0-5]\d-([01]\d|2[0-3]):[0-5]\d$")


def validate(document):
    """The policy as it will be stored, or ValueError saying what is wrong."""
    if not isinstance(document, dict):
        raise ValueError("A policy is an object.")
    effect = document.get("effect")
    if effect not in EFFECTS:
        raise ValueError("Effect is deny, allow or require_approval.")
    permissions = document.get("permissions")
    from .permissions import ALL, RESERVED
    known = set(ALL) | set(RESERVED)
    modules = {p.split(".")[0] for p in known}
    if not isinstance(permissions, list) or not permissions:
        raise ValueError("Choose at least one permission.")
    for p in permissions:
        if p != "*" and p not in known and not (isinstance(p, str) and p.endswith(".*") and p[:-2] in modules):
            raise ValueError(f"Unknown permission: {p}")
    principals = document.get("principals") or {}
    clean_principals = {}
    for key in ("roles", "groups", "users"):
        value = principals.get(key) or []
        if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
            raise ValueError(f"Principals {key} must be a list.")
        clean_principals[key] = value
    conditions = []
    for c in document.get("conditions") or []:
        attribute, op, value = c.get("attribute"), c.get("op"), c.get("value")
        if attribute not in ATTRIBUTES:
            raise ValueError(f"Unknown attribute: {attribute}")
        if op not in OPERATORS:
            raise ValueError(f"Unknown operator: {op}")
        if op in ("in", "not_in", "in_network"):
            if not isinstance(value, list) or not value or not all(isinstance(v, str) for v in value):
                raise ValueError(f"{op} needs a list of values.")
            if op == "in_network":
                if attribute != "context.network":
                    raise ValueError("in_network applies to context.network.")
                for v in value:
                    ipaddress.ip_network(v, strict=False)
        elif op == "within":
            if attribute != "context.time" or not isinstance(value, dict) or not WINDOW.match(str(value.get("window"))):
                raise ValueError('within applies to context.time: {"window": "22:00-06:00", "days": [0-6], "tz": "UTC"}.')
            days = value.get("days", list(range(7)))
            if not days or not all(d in range(7) for d in days):
                raise ValueError("Days are 0 (Monday) to 6 (Sunday).")
            try:
                ZoneInfo(value.get("tz", "UTC"))
            except Exception:
                raise ValueError("Unknown time zone.") from None
            value = {"window": value["window"], "days": days, "tz": value.get("tz", "UTC")}
        elif op in ("lte", "gte"):
            if not isinstance(value, (int, float)) or isinstance(value, bool):
                raise ValueError(f"{op} needs a number.")
        elif not isinstance(value, (str, int, bool)):
            raise ValueError(f"{op} needs a single value.")
        conditions.append({"attribute": attribute, "op": op, "value": value})
    if effect == "allow" and not conditions:
        raise ValueError("An allow policy states when access is allowed: add a condition. It never grants by itself.")
    approvals = document.get("approvals", 1)
    if effect == "require_approval" and approvals not in (1, 2):
        raise ValueError("One or two approvals.")
    return {"effect": effect, "description": str(document.get("description", ""))[:500], "permissions": permissions,
            "principals": clean_principals, "conditions": conditions,
            **({"approvals": approvals} if effect == "require_approval" else {})}


def matches_permission(patterns, permission):
    return any(p in ("*", permission) or (p.endswith(".*") and permission.startswith(p[:-1])) for p in patterns)


def applies_to(principals, subject):
    if not any(principals.values()):
        return True
    return (subject.get("subject.id") in principals.get("users", ())
            or bool(set(principals.get("roles", ())) & set(subject.get("subject.roles") or ()))
            or bool(set(principals.get("groups", ())) & set(subject.get("subject.groups") or ())))


def holds(condition, attributes):
    """True, False, or None when the attribute is not known."""
    actual = attributes.get(condition["attribute"])
    if actual is None or actual == "":
        return None
    op, value = condition["op"], condition["value"]
    try:
        if op == "within":
            local = actual.astimezone(ZoneInfo(value["tz"]))
            start, end = value["window"].split("-")
            now = local.strftime("%H:%M")
            inside = start <= now < end if start <= end else now >= start or now < end
            day = local.weekday() if start <= end or now >= start else (local.weekday() - 1) % 7
            return inside and day in value["days"]
        if op == "in_network":
            address = ipaddress.ip_address(actual)
            return any(address in ipaddress.ip_network(v, strict=False) for v in value)
        if isinstance(actual, (list, tuple, set)):
            items = {str(a) for a in actual}
            if op == "contains":
                return str(value) in items
            if op in ("in", "not_in"):
                return bool(items & set(value)) == (op == "in")
            return None
        if op in ("lte", "gte"):
            return float(actual) <= value if op == "lte" else float(actual) >= value
        text = str(actual).lower() if isinstance(actual, bool) else str(actual)
        wanted = str(value).lower() if isinstance(value, bool) else value
        if op == "eq":
            return text == str(wanted)
        if op == "neq":
            return text != str(wanted)
        if op in ("in", "not_in"):
            return (text in wanted) == (op == "in")
    except (ValueError, TypeError, KeyError):
        return None
    return None


def covers(assignment, resource):
    """Does a role assigned at this scope reach the resource? A resource of None means organization-wide."""
    kind, value = assignment["scope_type"], assignment["scope_id"]
    if kind == "org":
        return True
    if resource is None:
        return False
    return {"site": resource.get("resource.site_id"), "server": resource.get("resource.server"),
            "workload": resource.get("resource.workload")}.get(kind) == value


def decide(permission, subject, assignments, policies, resource=None, context=None):
    """assignments: [{role, permissions, scope_type, scope_id, via}]. policies: active ones, [{id, name, document}].
    Returns {allowed, reason, granted_by, matched, approvals}."""
    context = {"context.time": datetime.now(timezone.utc), **(context or {})}
    attributes = {**subject, **(resource or {}), **context}
    granted = [a for a in assignments if permission in a["permissions"] and covers(a, resource)]
    result = {"allowed": False, "approvals": 0, "matched": [],
              "granted_by": [{"role": a["role"], "scope": a["scope_type"], "via": a.get("via", "")} for a in granted]}
    if not granted:
        return {**result, "reason": "No role grants this here."}
    failed_allow = []
    for policy in policies:
        document = policy["document"]
        if not matches_permission(document["permissions"], permission) or not applies_to(document["principals"], subject):
            continue
        # The owner can always reach the policies, so no policy can lock the organization out of them.
        if "owner" in (subject.get("subject.roles") or ()) and permission.startswith("access."):
            continue
        outcomes = [holds(c, attributes) for c in document["conditions"]]
        entry = {"id": policy["id"], "name": policy["name"], "effect": document["effect"]}
        if document["effect"] == "allow":
            if all(o is True for o in outcomes):
                result["matched"].append(entry)
            else:
                failed_allow.append(entry)
        elif not any(o is False for o in outcomes):  # deny and approval also apply when something is unknown
            result["matched"].append(entry)
            if document["effect"] == "deny":
                return {**result, "reason": f"Denied by the policy “{policy['name']}”."}
            result["approvals"] = max(result["approvals"], document["approvals"])
    if failed_allow:
        result["matched"] += failed_allow
        return {**result, "reason": f"The conditions of the policy “{failed_allow[0]['name']}” are not met."}
    reason = "Allowed by a role" + (", after approval." if result["approvals"] else ".")
    return {**result, "allowed": True, "reason": reason}


def lint(document):
    """Warnings about a policy that is legal but probably not what was meant."""
    notes = []
    everyone = not any(document["principals"].values())
    if document["effect"] == "deny" and everyone and not document["conditions"]:
        notes.append("This denies these permissions to everyone, at all times.")
    if "*" in document["permissions"]:
        notes.append("This covers every permission, including ones added later.")
    seen = {}
    for c in document["conditions"]:
        if c["op"] == "eq":
            if c["attribute"] in seen and seen[c["attribute"]] != c["value"]:
                notes.append(f"{c['attribute']} cannot equal two values at once, so this never matches as intended.")
            seen[c["attribute"]] = c["value"]
    return notes


def overlaps(document, others):
    """Other active policies that duplicate or pull against this one."""
    notes = []
    for other in others:
        o = other["document"]
        if o["principals"] == document["principals"] and set(o["permissions"]) == set(document["permissions"]) \
                and o["conditions"] == document["conditions"]:
            notes.append(f"Same principals, permissions and conditions as “{other['name']}” "
                         + ("(redundant)." if o["effect"] == document["effect"] else "(conflicting: deny wins)."))
    return notes
