"""The permission every signed-in API route needs. A route that is not listed here is refused.

(permission, whole): `whole` routes need the permission for the entire organization. The others are limited,
inside the database, to what the permission reaches. A permission of None is for any active member: the
route only deals with the caller's own things.
A tuple of permissions means any one of them.
"""

ORG, PART, SELF = True, False, (None, False)


def _table(entries):
    return {(method, "/api" + path): rule for method, path, rule in
            (line for group in entries for line in group)}


ROUTES = _table([[
    ("GET", "/dashboard", ("dashboard.view", PART)),
    ("GET", "/jobs", ("jobs.view", PART)), ("GET", "/jobs/detail", ("jobs.view", PART)),
    ("GET", "/activity", ("jobs.view", PART)), ("GET", "/history", ("jobs.view", PART)),
    # The action itself (start, stop...) is authorized per job inside.
    ("POST", "/actions", ("jobs.view", PART)), ("POST", "/actions/bulk", ("jobs.view", PART)),
    ("GET", "/audit", ("audit.view", ORG)),
    ("GET", "/views", SELF), ("POST", "/views", SELF), ("DELETE", "/views/{view_id}", SELF),
    ("GET", "/reports", ("reports.view", PART)), ("GET", "/reports/export.csv", ("reports.export", PART)),

    ("GET", "/agents", ("agents.view", PART)), ("PUT", "/agents/{agent_id}/site", ("agents.manage", ORG)),
    ("POST", "/agents/pairing-code", ("agents.manage", ORG)), ("DELETE", "/agents/{agent_id}", ("agents.manage", ORG)),

    ("GET", "/connections", ("connections.view", PART)),
    ("GET", "/coverage", ("connections.view", PART)),
    ("GET", "/connections/{connection_id}", ("connections.view", PART)),
    ("POST", "/connections", ("connections.manage", ORG)),
    ("POST", "/connections/validate", ("connections.manage", ORG)),
    ("PUT", "/connections/{connection_id}/credential", ("connections.manage", PART)),
    ("POST", "/connections/{connection_id}/sync", ("connections.manage", PART)),
    ("PUT", "/connections/{connection_id}", ("connections.manage", PART)),
    ("POST", "/connections/{connection_id}/test", ("connections.manage", PART)),
    ("POST", "/connections/{connection_id}/reconnect", ("connections.manage", PART)),
    ("POST", "/connections/{connection_id}/pause", ("connections.manage", PART)),
    ("DELETE", "/connections/{connection_id}", ("connections.delete", PART)),

    ("GET", "/infrastructure", ("infrastructure.view", PART)),
    ("GET", "/infrastructure/component", ("infrastructure.view", PART)),
    ("GET", "/infrastructure/list", ("infrastructure.view", PART)),
    ("GET", "/infrastructure/export.csv", ("infrastructure.view", PART)),
    ("GET", "/storage", ("storage.view", PART)), ("GET", "/storage/export.csv", ("storage.view", PART)),
    ("PUT", "/storage/settings", ("storage.manage", ORG)),
    ("GET", "/incidents", ("incidents.view", PART)),
    ("POST", "/incidents/{incident_id}/acknowledge", ("incidents.manage", PART)),
    ("POST", "/incidents/{incident_id}/resolve", ("incidents.manage", PART)),
    ("POST", "/maintenance", ("incidents.manage", PART)),
    ("DELETE", "/maintenance/{window_id}", ("incidents.manage", PART)),

    ("GET", "/plans", ("jobs.view", PART)), ("GET", "/plans/{agent_id}/{job_id}", ("jobs.view", PART)),
    ("POST", "/plans/{agent_id}/{job_id}/preview", ("jobs.edit", PART)), ("POST", "/plans/{agent_id}/{job_id}/change", ("jobs.edit", PART)),
    ("GET", "/infrastructure/operations", (("infrastructure.view", "recovery.view"), PART)),
    ("POST", "/infrastructure/operations", (("infrastructure.operate", "recovery.execute", "dr.failover", "jobs.start", "jobs.full", "jobs.create"), PART)),
    ("GET", "/recovery/executions", ("recovery.view", PART)),
    ("POST", "/recovery/executions/{request_id}/check", ("recovery.execute", PART)),
    ("GET", "/cyber", ("incidents.view", PART)), ("GET", "/cyber/event", ("incidents.view", PART)),
    ("POST", "/cyber/event", ("incidents.manage", PART)),
    # rules act across the organization, so managing them needs organization-wide settings permission
    ("GET", "/automation", ("settings.manage", ORG)), ("POST", "/automation/rules", ("settings.manage", ORG)),
    ("GET", "/automation/rules/{rule_id}/dry-run", ("settings.manage", ORG)),
    ("PUT", "/automation/rules/{rule_id}", ("settings.manage", ORG)),
    ("DELETE", "/automation/rules/{rule_id}", ("settings.manage", ORG)), ("POST", "/automation/stop", ("settings.manage", ORG)),
    ("GET", "/administration", ("infrastructure.view", PART)),
    ("GET", "/dr/plans", ("dr.view", ORG)), ("POST", "/dr/plans", ("dr.manage", ORG)),
    ("PUT", "/dr/plans/{plan_id}", ("dr.manage", ORG)), ("DELETE", "/dr/plans/{plan_id}", ("dr.manage", ORG)),
    ("POST", "/dr/plans/{plan_id}/dry-run", ("dr.manage", ORG)), ("POST", "/dr/plans/{plan_id}/drills", ("dr.manage", ORG)),
    ("GET", "/dr/runs", ("dr.view", ORG)), ("POST", "/dr/plans/{plan_id}/runs", ("dr.manage", ORG)),
    ("POST", "/dr/runs/{run_id}/steps/{number}", ("dr.manage", ORG)), ("POST", "/dr/runs/{run_id}/abort", ("dr.manage", ORG)),
    ("GET", "/system", ("settings.manage", ORG)),
    # the versioned API: the same permissions as the screens
    ("GET", "/v1/jobs", ("jobs.view", PART)), ("GET", "/v1/workloads", ("workloads.view", PART)),
    ("GET", "/v1/incidents", ("incidents.view", PART)), ("GET", "/v1/infrastructure", ("infrastructure.view", PART)),
    ("POST", "/v1/jobs/actions", ("jobs.view", PART)), ("GET", "/v1/operations/{operation_id}", ("jobs.view", PART)),
    ("GET", "/v1/openapi.json", ("dashboard.view", PART)),
    ("POST", "/files/commvault/browse", ("recovery.execute", PART)), ("POST", "/files/commvault/restore", ("recovery.execute", PART)),
    ("POST", "/files", ("recovery.execute", PART)), ("POST", "/files/{session_id}/browse", ("recovery.execute", PART)),
    ("POST", "/files/{session_id}/restore", ("recovery.execute", PART)),
    ("DELETE", "/files/{session_id}", ("recovery.execute", PART)),
    ("GET", "/onboarding", ("jobs.view", PART)),
    # authorized again for the server concerned inside
    ("POST", "/onboarding/requests", ("jobs.create", PART)), ("DELETE", "/onboarding/requests/{request_id}", ("jobs.create", PART)),
    ("POST", "/onboarding/requests/{request_id}/submit", (("jobs.create", "jobs.edit"), PART)),
    ("POST", "/onboarding/templates", ("jobs.create", ORG)),
    ("GET", "/protection", ("workloads.view", PART)), ("GET", "/protection/assets/{asset_id}", ("workloads.view", PART)),
    ("PUT", "/protection/assets/{asset_id}", ("workloads.manage", PART)),
    ("GET", "/compliance", ("workloads.view", PART)), ("GET", "/recovery-points", ("recovery.view", PART)),
    ("POST", "/objectives", ("policies.manage", ORG)), ("DELETE", "/objectives/{objective_id}", ("policies.manage", ORG)),
    ("PUT", "/objective-rules", ("policies.manage", ORG)),
    ("POST", "/inventory/import", ("workloads.manage", ORG)),
    ("DELETE", "/inventory/imported/{asset_id}", ("workloads.manage", ORG)),

    ("GET", "/report-center", ("reports.view", PART)), ("POST", "/report-center/preview", ("reports.view", PART)),
    ("POST", "/report-center/export", ("reports.export", PART)),
    ("POST", "/report-center/saved", ("reports.view", PART)),
    ("DELETE", "/report-center/saved/{config_id}", ("reports.view", PART)),
    ("POST", "/report-center/schedules", ("reports.schedule", ORG)),
    ("DELETE", "/report-center/schedules/{schedule_id}", ("reports.schedule", ORG)),
    ("POST", "/report-center/schedules/{schedule_id}/send", ("reports.schedule", ORG)),

    ("GET", "/team", ("users.view", ORG)), ("POST", "/team/invitations", ("users.manage", ORG)),
    ("DELETE", "/team/members/{member_id}", ("users.manage", ORG)),
    ("GET", "/alerts", ("integrations.manage", ORG)), ("PUT", "/alerts", ("integrations.manage", ORG)),
], [
    # The full picture (assignments, status, attributes) is for those who manage or audit access.
    ("GET", "/iam/catalog", (("users.manage", "access.view"), ORG)),
    ("GET", "/iam/users", (("users.manage", "access.view"), ORG)),
    ("PUT", "/iam/users/{member_id}", ("users.manage", ORG)),
    ("DELETE", "/iam/invitations/{invitation_id}", ("users.manage", ORG)),
    ("POST", "/iam/groups", ("users.manage", ORG)), ("DELETE", "/iam/groups/{group_id}", ("users.manage", ORG)),
    ("PUT", "/iam/groups/{group_id}/members", ("users.manage", ORG)),
    ("POST", "/iam/assignments", ("users.manage", ORG)),
    ("DELETE", "/iam/assignments/{assignment_id}", ("users.manage", ORG)),
    ("POST", "/iam/roles", ("roles.manage", ORG)), ("DELETE", "/iam/roles/{role_id}", ("roles.manage", ORG)),
    ("GET", "/iam/policies", ("access.view", ORG)), ("POST", "/iam/policies", ("access.manage", ORG)),
    ("PUT", "/iam/policies/{policy_id}", ("access.manage", ORG)),
    ("DELETE", "/iam/policies/{policy_id}", ("access.manage", ORG)),
    ("POST", "/iam/policies/{policy_id}/status", ("access.activate", ORG)),
    ("POST", "/iam/simulate", ("access.view", ORG)),
    ("PUT", "/iam/resource-attributes", ("access.manage", ORG)),
    ("GET", "/iam/reviews", ("access.view", ORG)), ("POST", "/iam/reviews", ("access.manage", ORG)),
    ("POST", "/iam/reviews/{review_id}/items/{item_id}", ("access.manage", ORG)),
    ("POST", "/iam/reviews/{review_id}/complete", ("access.manage", ORG)),
    ("GET", "/iam/service-accounts", ("service_accounts.manage", ORG)),
    ("POST", "/iam/service-accounts", ("service_accounts.manage", ORG)),
    ("POST", "/iam/service-accounts/{account_id}/rotate", ("service_accounts.manage", ORG)),
    ("DELETE", "/iam/service-accounts/{account_id}", ("service_accounts.manage", ORG)),
    ("GET", "/iam/sessions", ("sessions.manage", ORG)), ("DELETE", "/iam/sessions/{session_id}", ("sessions.manage", ORG)),
    ("GET", "/iam/settings", ("settings.manage", ORG)), ("PUT", "/iam/settings", ("settings.manage", ORG)),
    ("GET", "/iam/me", SELF), ("DELETE", "/iam/me/sessions/{session_id}", SELF),
    # Requesters see and withdraw their own requests; deciding is checked inside.
    ("GET", "/approvals", SELF), ("PUT", "/approvals/{approval_id}", SELF),
    ("POST", "/approvals/{approval_id}/cancel", SELF),
    ("POST", "/approvals/{approval_id}/decide", ("approvals.decide", PART)),
]])

# Reachable without a member permission: signing in, joining, and the site agent (its own token).
PUBLIC_PREFIXES = ("/api/auth/", "/api/agent/", "/api/health")
PUBLIC = {("POST", "/api/org"), ("POST", "/api/team/invitations/{token}/accept")}
