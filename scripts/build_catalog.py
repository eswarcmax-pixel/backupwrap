"""Build the capability registry and FEATURE-PARITY-MATRIX.md from the two vendor operation lists.

    python scripts/build_catalog.py

Features are written here by hand; which operations belong to them, what BackupWrap calls today and how each is
classified are computed, so the matrix cannot claim more than the lists and the code support.
"""

import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CATALOG = ROOT / "backend/app/catalog"

# What the connectors call today, as "METHOD path" in the vendor list's own spelling (checked by a test).
IMPLEMENTED = {
    "veeam": [
        "POST /api/oauth2/token", "GET /api/v1/serverInfo", "GET /api/v1/jobs/states", "GET /api/v1/sessions",
        "GET /api/v1/sessions/{id}/logs", "GET /api/v1/sessions/{id}/taskSessions",
        "POST /api/v1/jobs/{id}/start", "POST /api/v1/jobs/{id}/stop", "POST /api/v1/jobs/{id}/retry",
        "POST /api/v1/jobs/{id}/enable", "POST /api/v1/jobs/{id}/disable",
        "GET /api/v1/backupInfrastructure/managedServers", "GET /api/v1/backupInfrastructure/proxies/states",
        "GET /api/v1/backupInfrastructure/repositories/states",
        "GET /api/v1/backupInfrastructure/scaleOutRepositories", "GET /api/v1/agents/protectionGroups",
        "GET /api/v1/backups", "GET /api/v1/backupObjects", "GET /api/v1/restorePoints",
        "GET /api/v1/jobs", "POST /api/v1/jobs", "GET /api/v1/jobs/{id}", "PUT /api/v1/jobs/{id}",
        "POST /api/v1/jobs/{id}/clone",
        "POST /api/v1/backupInfrastructure/proxies/{id}/enable", "POST /api/v1/backupInfrastructure/proxies/{id}/disable",
        "POST /api/v1/backupInfrastructure/repositories/rescan", "POST /api/v1/backupInfrastructure/managedServers/{id}/rescan",
        "POST /api/v1/backupInfrastructure/scaleOutRepositories/{id}/enableMaintenanceMode",
        "POST /api/v1/backupInfrastructure/scaleOutRepositories/{id}/disableMaintenanceMode",
        "POST /api/v1/restore/instantRecovery/vSphere/vm", "GET /api/v1/restore/instantRecovery/vSphere/vm",
        "POST /api/v1/restore/instantRecovery/vSphere/vm/{mountId}/unmount",
        "GET /api/v1/replicas", "GET /api/v1/replicas/{id}", "GET /api/v1/replicas/{id}/replicaPoints",
        "POST /api/v1/failover/failoverNow/vSphere/snapshot", "POST /api/v1/failover/undoFailover/vSphere/snapshot",
        "POST /api/v1/failover/plannedFailover/vSphere/snapshot",
        "POST /api/v1/failover/permanentFailover/vSphere/snapshot",
        "POST /api/v1/failback/failbackToProduction/vSphere/snapshot",
        "POST /api/v1/failback/switchToProduction/vSphere/snapshot",
        "POST /api/v1/failback/commitFailback/vSphere/snapshot",
        "POST /api/v1/failback/undoFailback/vSphere/snapshot",
        "POST /api/v1/restore/flr", "POST /api/v1/restore/flr/{sessionId}/unmount",
        "POST /api/v1/backupBrowser/flr/{sessionId}/browse", "POST /api/v1/backupBrowser/flr/{sessionId}/restore",
        "GET /api/v1/tasks/{id}",
        "GET /api/v1/malwareDetection/events", "GET /api/v1/license",
    ],
    "commvault": [
        "POST /Login",
        "POST /Subclient/{subclientId}/action/backup", "POST /Backupset/{backupsetId}/action/backup",
        "POST /Subclient", "POST /Backupset", "POST /Subclient/{subclientId}",
        "POST /Job/{jobId}/action/pause", "POST /Job/{jobId}/action/resume", "POST /DoBrowse", "POST /CreateTask",
        "GET /Library/{libraryId}",
        "GET /v4/user",
        "GET /v4/VirtualMachines",
        "GET /V4/UserGroup",
        "GET /V4/Role",
        "GET /CommcellRegistrationInformation",
        "GET /ReplicationGroups",
        "GET /FailoverGroups",
        "GET /RecoveryGroups",
        "GET /V4/RecoveryTargets",
        "GET /V4/DRBackup/BackupDestinations",
        "GET /V2/MediaAgents/{mediaAgentId}",
        "GET /Organization",
        "GET /Workflow",
        "GET /CommCell/KeyManagementServers",
        "GET /OperationWindow/OpWindowList",
        "POST /Job/{jobId}/action/kill",
        "GET /Job",
        "GET /CommServ",
        "GET /Client",
        "GET /Client/{clientID}",
        "GET /ClientGroup",
        "GET /ClientGroup/{clientGroupId}",
        "GET /Agent",
        "GET /V2/MediaAgents",
        "GET /Library",
        "GET /StoragePool",
        "GET /StoragePool/{storagePoolId}",
        "GET /StoragePolicy",
        "GET /V2/Plan",
        "POST /JobDetails",
        "GET /JobStreamInfo",
        "GET /Events",
        "GET /Alert",
        "GET /AlertRule",
        "GET /AlertRule/{alertId}",
        "GET /instance",
        "GET /Client/VMPseudoClient",
        "GET /VSAclientlist",
        "GET /IndexServers",
        "GET /DDBInformation/{ddbStoreId}",
        "GET /V2/StoragePolicy/{STORAGEPOLICYID}",
        "GET /V2/StoragePolicy/{STORAGEPOLICYID}/Copy/{COPYID}",
        "GET /V2/StoragePolicy/{STORAGEPOLICYID}/Copy/{COPYID}/Size",
        "GET /Backupset",
        "GET /Subclient",
        "GET /Subclient/{subclientId}",
        "GET /SubclientPolicies",
        "GET /Plan/{planId}/AssociatedEntities",
        "GET /SchedulePolicy",
        "GET /SchedulePolicy/{taskId}",
        "GET /Schedules",
        "GET /Schedules/{taskId}",
    ],
}

# (domain, feature, vendor, selector). A selector is "s:Section" (Veeam section or Commvault resource), optionally
# followed by a regular expression over "METHOD path"; "r:" alone matches the expression in any section; None
# means the vendor feature exists but the operation list has nothing for it. First match wins.
F = [
    ("Monitoring", "Job states and sessions", "veeam", [("s:Jobs", r"GET .*/jobs/states"), ("s:Sessions", r"^GET "), ("s:Tasks", r"^GET ")]),
    ("Backup jobs", "Run control (start, stop, retry, enable, disable)", "veeam", [("s:Jobs", r"POST .*/jobs/\{id\}/(start|stop|retry|enable|disable)$"), ("s:Sessions", r"POST "), ("s:Tasks", r"POST ")]),
    ("Backup jobs", "Quick backup and VeeamZIP", "veeam", [("s:Jobs", r"(quickBackup|veeamZip)")]),
    ("Backup onboarding", "Job configuration (create, edit, clone, delete)", "veeam", [("s:Jobs", "")]),
    ("Backup onboarding", "Inventory selection", "veeam", [("s:Inventory Browser", ""), ("s:Cloud Browser", "")]),
    ("Workloads", "Agent-managed computers and protection groups", "veeam", [("s:Agents", ""), ("s:Active Directory Domains", "")]),
    ("Workloads", "Backups, backup objects and restore points", "veeam", [("s:Backups", ""), ("s:Backup Objects", ""), ("s:Restore Points", ""), ("s:Application Backup Repositories", "")]),
    ("Recovery", "Restore and instant recovery", "veeam", [("s:Restore", ""), ("s:Application Items Restore", ""), ("s:DiskManagement", "")]),
    ("Recovery", "Backup browsing and item recovery", "veeam", [("s:Backup Browser", "")]),
    ("Recovery", "Recovery media and disk publishing", "veeam", [("s:Recovery Media", ""), ("s:Data Integration API", ""), ("s:Helper Appliance Templates", "")]),
    ("Replication and DR", "Replicas", "veeam", [("s:Replicas", ""), ("s:Replica Restore Points", "")]),
    ("Replication and DR", "Failover and failback", "veeam", [("s:Failover", ""), ("s:Failback", "")]),
    ("Replication and DR", "Failover plans", "veeam", None),
    ("Cyber resilience", "Malware detection and scanning", "veeam", [("s:Malware Detection", "")]),
    ("Cyber resilience", "Security & Compliance Analyzer", "veeam", [("s:Security", r"securityAnalyzer")]),
    ("Cyber resilience", "Security, authorization and approval events", "veeam", [("s:Security", "")]),
    ("Recovery assurance", "SureBackup, Virtual Labs, Application Groups", "veeam", None),
    ("Infrastructure", "Managed servers", "veeam", [("s:Managed Servers", ""), ("s:Connection", "")]),
    ("Infrastructure", "Backup proxies", "veeam", [("s:Proxies", "")]),
    ("Infrastructure", "Mount servers and WAN accelerators", "veeam", [("s:Mount Servers", ""), ("s:WAN Accelerators", "")]),
    ("Infrastructure", "Gateway servers", "veeam", None),
    ("Infrastructure", "High availability cluster", "veeam", [("s:High Availability (HA) Cluster", "")]),
    ("Storage", "Backup repositories and scale-out repositories", "veeam", [("s:Repositories", ""), ("s:External Repositories", "")]),
    ("Storage", "Storage systems and snapshots", "veeam", [("s:Storage Hosts", ""), ("s:Storage Plugins", ""), ("s:Storage Snapshots", ""), ("s:Storage Volumes", "")]),
    ("Tape", "Tape libraries, drives, media, pools and jobs", "veeam", None),
    ("Administration", "Server information and services", "veeam", [("s:Service", ""), ("s:Services", "")]),
    ("Administration", "Licensing", "veeam", [("s:License", "")]),
    ("Administration", "Configuration backup", "veeam", [("s:Configuration Backup", "")]),
    ("Administration", "General options, traffic rules and exclusions", "veeam", [("s:General Options", ""), ("s:Traffic Rules", ""), ("s:Global Exclusions", "")]),
    ("Administration", "Resource tags", "veeam", [("s:Resource Tags", "")]),
    ("Administration", "Deployment kits and log export", "veeam", [("s:Deployment", ""), ("s:Log export", "")]),
    ("Administration", "DataAI Command Platform events", "veeam", [("s:DataAI Command Platform", "")]),
    ("Automation", "Import, export and automation sessions", "veeam", [("s:Automation", "")]),
    ("Identity and access", "Sign-in", "veeam", [("s:Login", "")]),
    ("Identity and access", "Users, roles, applications and ACL", "veeam", [("s:Users and Roles", ""), ("s:Applications", ""), ("s:ACL", "")]),
    ("Identity and access", "Credentials, encryption passwords and KMS", "veeam", [("s:Credentials", ""), ("s:Encryption", "")]),

    ("Monitoring", "Job list and job details", "commvault", [("s:job", r"^GET |JobDetails")]),
    ("Monitoring", "Events and console alerts", "commvault", [("s:event", ""), ("s:alert", "")]),
    ("Backup jobs", "Backup Now and job control (suspend, resume, kill)", "commvault", [("s:job", "action/"), ("r:", r"POST .*/action/backup")]),
    ("Backup onboarding", "Clients, installation and virtualization clients", "commvault", [("s:client", r"(InstallClient|POST /Client$|POST /Client/\{clientID\}|VMBrowse|VSBrowse|VSAclientlist|PseudoClientType|VMPseudo)")]),
    ("Workloads", "Clients, agents and instances", "commvault", [("s:client", ""), ("s:agent", ""), ("s:instance", "")]),
    ("Protection policies", "Backup sets and subclients", "commvault", [("s:backup set", ""), ("s:subclient", ""), ("s:subclient policy", "")]),
    ("Protection policies", "Plans", "commvault", [("s:plan", "")]),
    ("Protection policies", "Schedules and schedule policies", "commvault", [("s:schedule", ""), ("s:schedule policy", ""), ("s:operation rule", "")]),
    ("Protection policies", "Client groups", "commvault", [("s:client computer group", "")]),
    ("Data lifecycle", "Storage policies and copies", "commvault", [("s:storage policy", ""), ("s:storage policy copy", "")]),
    ("Recovery", "Browse and restore", "commvault", [("s:backup", r"(DoBrowse|retrieveToClient|CreateTask)"), ("s:email messages", ""), ("s:data source", "")]),
    ("Recovery", "Backup on a backup set or subclient (CreateTask)", "commvault", [("s:backup set or subclient", "")]),
    ("Recovery assurance", "Recovery testing", "commvault", None),
    ("Replication and DR", "Replication, live sync and DR orchestration", "commvault", [("s:replication group", ""), ("s:failover group", ""), ("s:recovery group", ""), ("s:recovery target", "")]),
    ("Cyber resilience", "Threat Scan and anomaly detection", "commvault", None),
    ("Infrastructure", "MediaAgents", "commvault", [("s:MediaAgent", "")]),
    ("Infrastructure", "CommServe settings and databases", "commvault", [("s:CommServe", r"^(?!.*DRBackup)"), ("s:CommServe database", ""), ("s:web server", ""), ("s:HTTP proxy server", ""), ("s:email server", ""), ("s:Syslog server", "")]),
    ("Storage", "Libraries", "commvault", [("s:library", "")]),
    ("Storage", "Deduplication databases", "commvault", [("s:deduplication database", "")]),
    ("Storage", "Storage pools and mount paths", "commvault", [("s:storage pool", "")]),
    ("Tape", "Tape libraries, drives and media", "commvault", None),
    ("Administration", "CommServe disaster recovery backup", "commvault", [("s:CommServe", "DRBackup")]),
    ("Administration", "Licensing", "commvault", [("r:", "License|CommcellRegistrationInformation")]),
    ("Automation", "Workflows and QCommand", "commvault", [("s:workflow", ""), ("s:QCommand", "")]),
    ("Identity and access", "Sign-in", "commvault", [("s:user", r"(/Login|/Logout)")]),
    ("Identity and access", "Users, groups, roles, companies and security", "commvault", [("s:user", ""), ("s:user group", ""), ("s:user and user group", ""), ("s:role", ""), ("s:company", ""), ("s:domain", ""), ("s:entity", ""), ("s:security association", "")]),
    ("Identity and access", "Key management servers", "commvault", [("s:key management server", "")]),
    ("Administration", "Content store and Edge Drive", "commvault", [("s:ContentStore", ""), ("s:Edge Drive", "")]),
]

SENSITIVE = ("Identity and access",)


def key(vendor, op):
    # a query that selects a different kind of result makes a separate operation
    path = op["path"] if "PseudoClientType=" in op["path"] else op["path"].split("?")[0]
    return f"{op['method']} {path if path.startswith('/') else '/' + path}"


def matches(op, vendor, selector):
    where, expression = selector
    section = op.get("section", op.get("resource"))
    if where != "r:" and section != where[2:]:
        return False
    return not expression or bool(re.search(expression, f"{op['method']} {op['path']}"))


def risk(domain, ops):
    if all(o["method"] == "GET" for o in ops):
        return "read-only"
    if domain in SENSITIVE:
        return "security-sensitive"
    if domain in ("Recovery", "Replication and DR"):
        return "recovery"
    if any(o["method"] == "DELETE" for o in ops):
        return "destructive"
    if domain == "Infrastructure":
        return "infrastructure-critical"
    return "operational" if domain == "Backup jobs" else "configuration"


def classify(vendor, ops, done):
    if not ops:
        return "Native console required" if vendor == "veeam" else "Unverified"
    if not done:
        return "Native console required"
    if len(done) == len(ops):
        return "Fully supported"
    changes = [o for o in done if o["method"] != "GET" and "oauth2" not in o["path"] and o["path"] != "/Login"]
    return "Partially supported" if changes else "Monitoring only"


def build():
    lists = {v: json.loads((CATALOG / f"{v}-operations.json").read_text(encoding="utf-8")) for v in IMPLEMENTED}
    taken = {v: set() for v in lists}
    features = []
    for number, (domain, name, vendor, selectors) in enumerate(F, 1):
        ops = []
        for selector in selectors or []:
            for index, op in enumerate(lists[vendor]["operations"]):
                if index not in taken[vendor] and matches(op, vendor, selector):
                    taken[vendor].add(index)
                    ops.append(op)
        done = [o for o in ops if key(vendor, o) in IMPLEMENTED[vendor]]
        veeam = vendor == "veeam"
        features.append({
            "id": f"{'VBR' if veeam else 'CV'}-{number:03d}", "domain": domain, "vendor": vendor, "name": name,
            "operations": [key(vendor, o) for o in ops], "implemented": [key(vendor, o) for o in done],
            "documented": len(ops), "built": len(done), "classification": classify(vendor, ops, done),
            "api": "documented" if ops else ("not in the REST API" if veeam else "not found in the API library"),
            "roles": sorted({r.strip() for o in ops for r in o.get("roles", "").split(",") if r.strip()}),
            "read_available": any(o["method"] == "GET" for o in ops),
            "change_available": any(o["method"] != "GET" for o in ops),
            "risk": risk(domain, ops) if ops else "not assessed",
            "approval": "required" if ops and risk(domain, ops) in ("destructive", "recovery", "security-sensitive") else "per policy",
            "license": "not researched",
            "versions": "REST 1.3-rev3" if veeam else "11.40 API library",
            "documentation": "specification read" if veeam and ops else "operation list read" if ops else "not found",
            "simulator": "tested" if done else "not tested", "real_server": "not validated",
            "source": lists[vendor]["source"],
            "fallback": "Veeam Backup & Replication console" if veeam else "Commvault Command Center or CommCell Console",
        })
    missed = {v: [key(v, o) for i, o in enumerate(lists[v]["operations"]) if i not in taken[v]] for v in lists}
    return lists, features, missed


def document(lists, features):
    out = ["# Feature parity matrix", "",
           "Generated by `python scripts/build_catalog.py`. Do not edit by hand.", "",
           "**Nothing here has been validated against a real server.** \"Built\" means BackupWrap calls the operation "
           "and it works against our simulator. The full record for each feature (operations, roles, risk, approval, "
           "sources) is in [backend/app/catalog/features.json](backend/app/catalog/features.json).", "",
           "| Vendor | Source | Operations listed | Built | List complete? |", "|---|---|---|---|---|"]
    for vendor, data in lists.items():
        built = sum(f["built"] for f in features if f["vendor"] == vendor)
        out.append(f"| {vendor.title()} | [{data['revision']}]({data['source']}) | {len(data['operations'])} | {built} | "
                   f"{'Yes, the whole specification' if data['complete'] else 'No: a documentation page, not a specification'} |")
    out += ["", "Coverage is built operations divided by listed operations. It is not a claim of feature parity.", "",
            "| Classification | Meaning here |", "|---|---|",
            "| Fully supported | Every listed operation of the feature is built |",
            "| Partially supported | Some reads and some changes are built |",
            "| Monitoring only | Only reading is built |",
            "| Native console required | Not built, or the API has no operation for it |",
            "| Unverified | Commvault feature with no operation in the page we could read |", "",
            "License and version restrictions have not been researched for any feature."]
    for domain in dict.fromkeys(f["domain"] for f in features):
        out += ["", f"## {domain}", "", "| ID | Vendor | Feature | Built / listed | Classification | API |", "|---|---|---|---|---|---|"]
        out += [f"| {f['id']} | {f['vendor'].title()} | {f['name']} | {f['built']} / {f['documented']} | "
                f"{f['classification']} | {f['api']} |" for f in features if f["domain"] == domain]
    return "\n".join(out) + "\n"


READING_POSTS = {"POST /JobDetails", "POST /Login", "POST /DoBrowse"}  # requests that change nothing on the CommServe


def commvault_catalog(lists, features):
    """One entry for every listed Commvault operation. What is not known says so."""
    contracts = json.loads((CATALOG / "commvault-contracts.json").read_text(encoding="utf-8"))
    listed = {key("commvault", o): o for o in lists["commvault"]["operations"]}
    mine = [f for f in features if f["vendor"] == "commvault"]
    built = {o for f in mine for o in f["implemented"]}

    def status(name):
        if name in built:
            return "Built"
        note = contracts.get(name)
        return f"Not built: {note['not_built']}" if note else "Not researched"

    def safety(name):
        return "read" if name.startswith("GET ") or name in READING_POSTS else "change"

    out = ["# Commvault feature catalog", "",
           "Generated by `python scripts/build_catalog.py`. Do not edit by hand.", "",
           "**The list of operations is incomplete**: it is what Commvault's API library page lists, plus paths taken "
           "from Commvault's Python SDK. **Nothing has been tried on a real CommServe.** Product version: the 11.40 "
           "pages. None of the pages read states a required permission or license. Every built read is exercised "
           "against simulated replies by `tests/test_commvault_contract.py`. Everything not built is done in Command "
           "Center or the CommCell Console.", "",
           f"Operations listed: {len(listed)}. Built: {len(built)} ({sum(safety(o) == 'read' for o in built)} that "
           f"read, {sum(safety(o) == 'change' for o in built)} that change something). Page or SDK read but not built: "
           f"{sum(status(o).startswith('Not built') for o in listed)}. Not researched: "
           f"{sum(status(o) == 'Not researched' for o in listed)}."]
    for domain in dict.fromkeys(f["domain"] for f in mine):
        out += ["", f"## {domain}"]
        for f in (f for f in mine if f["domain"] == domain):
            out += ["", f"### {f['id']} {f['name']}", ""]
            if not f["operations"]:
                out.append("No operation found in the documentation read so far.")
                continue
            out += ["| Operation | Status | Does | Evidence | Reply fields read |", "|---|---|---|---|---|"]
            for o in f["operations"]:
                note = contracts.get(o, {})
                source = note.get("source") or ("https://github.com/Commvault/cvpysdk" if listed[o].get("via")
                                                else lists["commvault"]["source"])
                out.append(f"| `{o}` | {status(o)} | {safety(o)} | [{note.get('evidence', 'listed only')}]({source}) | "
                           f"{note.get('reply', '')} |")
    return "\n".join(out) + "\n"


def main():
    lists, features, missed = build()
    lines = ",\n ".join(json.dumps(f, ensure_ascii=False) for f in features)
    (CATALOG / "features.json").write_text("[\n " + lines + "\n]\n", encoding="utf-8")
    (ROOT / "FEATURE-PARITY-MATRIX.md").write_text(document(lists, features), encoding="utf-8")
    (ROOT / "COMMVAULT-FEATURE-CATALOG.md").write_text(commvault_catalog(lists, features), encoding="utf-8")
    return lists, features, missed


if __name__ == "__main__":
    lists, features, missed = main()
    for vendor, rest in missed.items():
        print(vendor, "unassigned:", len(rest), rest[:20])
    for vendor in lists:
        known = {key(vendor, o) for o in lists[vendor]["operations"]}
        print(vendor, "implemented but not listed:", [i for i in IMPLEMENTED[vendor] if i not in known])
        print(vendor, sum(f["built"] for f in features if f["vendor"] == vendor), "built")
