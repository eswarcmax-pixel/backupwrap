"""The permission registry and the built-in roles. A permission is `module.action`."""

MODULES = (  # label, {permission: description}
    ("Dashboard", {"dashboard.view": "See the Command Center"}),
    ("Backup jobs", {"jobs.view": "See jobs, runs and history"}),
    ("Backup operations", {"jobs.start": "Start a job (Commvault: Backup Now)", "jobs.stop": "Stop or kill a job", "jobs.retry": "Retry or resubmit a job",
                           "jobs.enable": "Enable a job", "jobs.disable": "Disable a job",
                           "jobs.full": "Run a full backup", "jobs.suspend": "Suspend a running job",
                           "jobs.resume": "Resume a suspended job", "jobs.clone": "Clone a job (changes configuration)",
                           "jobs.create": "Create a backup job (changes configuration)",
                           "jobs.edit": "Change a job's retention, schedule and workloads"}),
    ("Protected workloads", {"workloads.view": "See workloads and compliance",
                             "workloads.manage": "Set criticality and owners, import machines"}),
    ("Restore points", {"recovery.view": "See restore points",
                        "recovery.execute": "Publish a restore point (Instant Recovery) and stop it"}),
    ("Disaster recovery", {"dr.failover": "Fail over to a replica, and fail back", "dr.manage": "Edit recovery plans and record drills",
                           "dr.view": "See recovery plans and readiness"}),
    ("SLA objectives", {"policies.view": "See objectives", "policies.manage": "Change objectives and thresholds"}),
    ("Infrastructure", {"infrastructure.view": "See infrastructure",
                        "infrastructure.operate": "Enable, disable, rescan and maintain infrastructure"}),
    ("Storage", {"storage.view": "See storage", "storage.manage": "Change storage thresholds"}),
    ("Alerts and security", {"incidents.view": "See alerts", "incidents.manage": "Acknowledge, resolve, maintenance"}),
    ("Reports", {"reports.view": "Preview reports", "reports.export": "Export reports",
                 "reports.schedule": "Schedule report delivery"}),
    ("Onboarding", {"connections.view": "See connected servers", "connections.manage": "Add, edit and test servers",
                    "connections.delete": "Disconnect servers"}),
    ("Agents", {"agents.view": "See site agents", "agents.manage": "Pair, place and remove agents"}),
    ("Integrations", {"integrations.manage": "Configure webhooks"}),
    ("Audit logs", {"audit.view": "Read the audit log"}),
    ("User management", {"users.view": "See the team", "users.manage": "Invite, suspend, group and assign roles",
                         "roles.manage": "Create custom roles", "sessions.manage": "See and revoke sessions",
                         "service_accounts.manage": "Manage service accounts"}),
    ("Access control", {"access.view": "See policies, reviews and effective access",
                        "access.manage": "Write policies and run reviews", "access.activate": "Activate policies",
                        "approvals.view": "See approval requests", "approvals.decide": "Approve or reject"}),
    ("Platform configuration", {"settings.manage": "Authentication and organization security settings"}),
)

# Named so that they are never granted by accident. No operation in BackupWrap performs them.
RESERVED = {
    "onboarding.provision": "Create backup configuration", "decommission.execute": "Decommission protection",
    "restore.execute": "Restore data", "restore.overwrite": "Overwrite production data",
    "backup_data.delete": "Delete backup data", "failover.execute": "Fail over", "automation.manage": "Automation",
}

ALL = {p: text for _, group in MODULES for p, text in group.items()}
VIEW = {p for p in ALL if p.endswith(".view") and p not in ("audit.view", "access.view")}
OPERATE = {"jobs.start", "jobs.stop", "jobs.retry", "jobs.enable", "jobs.disable", "jobs.full", "jobs.suspend",
           "jobs.resume"}

MEMBER = VIEW | {"reports.export"}
ADMIN = MEMBER | OPERATE | {
    "infrastructure.operate", "recovery.execute", "dr.failover", "dr.manage", "dr.view", "jobs.clone", "jobs.create", "jobs.edit",
    "workloads.manage", "policies.manage", "storage.manage", "incidents.manage", "reports.schedule",
    "connections.manage", "connections.delete", "agents.manage", "integrations.manage", "audit.view",
    "users.manage", "approvals.decide"}

BUILTIN = {  # key: (name, description, permissions)
    "owner": ("Organization Owner", "Everything in this organization.", set(ALL)),
    "org_admin": ("Organization Administrator", "Runs the organization. Cannot write access policies.",
                  ADMIN | {"roles.manage", "sessions.manage", "service_accounts.manage", "settings.manage", "access.view"}),
    "admin": ("Administrator", "What an Admin could already do before fine-grained roles.", ADMIN),
    "member": ("Viewer", "What a Member could already do: read and export.", MEMBER),
    "site_admin": ("Site Administrator", "Operate and maintain the servers in scope.",
                   VIEW | OPERATE | {"incidents.manage", "connections.manage", "workloads.manage", "reports.export"}),
    "backup_admin": ("Backup Administrator", "Jobs, workloads, objectives and reports.",
                     VIEW | OPERATE | {"workloads.manage", "policies.manage", "incidents.manage", "reports.export",
                                       "reports.schedule"}),
    "backup_operator": ("Backup Operator", "Start, stop and retry jobs; handle alerts.",
                        {"dashboard.view", "jobs.view", "jobs.start", "jobs.stop", "jobs.retry", "incidents.view",
                         "incidents.manage", "infrastructure.view", "agents.view", "workloads.view"}),
    "recovery_operator": ("Recovery Operator", "Inspect restore points and publish copies of them.",
                          {"dashboard.view", "workloads.view", "recovery.view", "recovery.execute", "jobs.view", "dr.view"}),
    "infra_admin": ("Infrastructure Administrator", "Infrastructure, storage, servers and agents.",
                    {"dashboard.view", "infrastructure.view", "infrastructure.operate", "storage.view", "storage.manage", "connections.view",
                     "connections.manage", "agents.view", "agents.manage", "incidents.view", "incidents.manage"}),
    "security_admin": ("Security Administrator", "Access policies, sessions, service accounts and audit.",
                       {"dashboard.view", "users.view", "users.manage", "audit.view", "access.view", "access.manage",
                        "access.activate", "sessions.manage", "service_accounts.manage", "settings.manage",
                        "approvals.view", "approvals.decide"}),
    "auditor": ("Compliance Auditor", "Read everything, including audit and access; change nothing.",
                MEMBER | {"audit.view", "access.view"}),
    "report_viewer": ("Report Viewer", "Read and export reports.", {"reports.view", "reports.export"}),
    "app_owner": ("Application Owner", "See the workloads in scope and their restore points.",
                  {"workloads.view", "recovery.view", "reports.view", "reports.export", "incidents.view"}),
}
# Too powerful or too broad to hand to a program.
NOT_FOR_SERVICES = {"users.manage", "roles.manage", "access.manage", "access.activate", "approvals.decide",
                    "sessions.manage", "service_accounts.manage", "settings.manage"}
