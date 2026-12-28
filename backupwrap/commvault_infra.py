"""Read-only discovery of a CommServe.

Paths and reply fields come from Commvault's REST API pages (docs.commvault.com/11.40) and its Python SDK
(github.com/Commvault/cvpysdk); catalog/commvault-contracts.json says which for each operation. Where a page shows
only XML, the JSON key names are taken to be the same, which is unconfirmed. Nothing has been tried against a real
CommServe, so every reply is checked: a list that does not look as expected is reported, never taken as empty.

Lists are read whole. Details that take one request per object are read DETAIL_BUDGET objects at a time: a large
CommServe is covered over several syncs, carrying on from a checkpoint, and says how far it has got.
"""

import os
import threading
import time
import urllib.parse
from concurrent.futures import ThreadPoolExecutor

from .common import SourceError

DETAIL_BUDGET = int(os.environ.get("BACKUPWRAP_DETAIL_BUDGET") or 500)  # parents asked about in one step of one sync
WORKERS = int(os.environ.get("BACKUPWRAP_COLLECT_CONCURRENCY") or 4)    # requests in flight to one CommServe
EVENT_LIMIT = 5000   # newest events of the window; more are reported as left out
GIVE_UP = ("auth", "rate_limited", "unreachable", "tls", "timeout")  # failures that are not about one object
EVENT_HOURS = 24

TYPES = ("commserve", "client", "clientgroup", "mediaagent", "library", "storagepool", "tapedrive", "storagepolicy",
         "storagecopy", "ddb", "ddbpartition", "plan", "ida", "instance", "backupset", "subclient", "subclientpolicy",
         "hypervisor", "accessnode", "indexserver", "schedulepolicy", "schedule", "alertrule", "consolealert", "cvevent",
         "cvuser", "cvusergroup", "cvrole", "organization", "cvworkflow", "keyprovider", "cvlicense", "replicationgroup", "failovergroup", "recoverygroup", "recoverytarget", "drdestination", "operationwindow", "vm")


def walk(value, *keys):
    """Every object found along `keys`. A list at any step is gone through, so one object and many read alike."""
    values = value if isinstance(value, list) else [value]
    for key in keys:
        found = []
        for item in values:
            child = item.get(key) if isinstance(item, dict) else None
            found += child if isinstance(child, list) else [] if child is None else [child]
        values = found
    return [v for v in values if isinstance(v, dict)]


def first(value, *keys):
    for key in keys:
        if isinstance(value, list):
            value = value[0] if value else None
        value = value.get(key) if isinstance(value, dict) else None
    if isinstance(value, list) and value and isinstance(value[0], dict):
        return value[0]
    return value


def get(source, path, top, query=None, **more):
    """A GET whose reply must hold `top`; an entirely empty reply means there is nothing."""
    body = source._call("GET", path, **({"query": query} if query else {}), **more)
    if body == {}:
        return body
    if not isinstance(body, dict) or top not in body:
        raise SourceError(f"unexpected response from {path}: no '{top}'")
    return body


def quote(value):
    return urllib.parse.quote(str(value), safe="")


def component(kind, key, name, raw_status="", meta=None, links=(), capacity=None):
    return {"id": f"{kind}:{key}", "type": kind, "name": str(name or "(unnamed)"), "status": "unknown",
            "raw_status": str(raw_status), "capacity": capacity,
            "meta": {k: str(v) for k, v in (meta or {}).items() if v not in (None, "", [])},
            "links": [{"to": to, "kind": why} for to, why in links]}


class Discovery:
    def __init__(self, source, checkpoint=None, budget=None, workers=None):
        self.source, self.components, self.problems, self.kinds = source, {}, [], {}
        self.checkpoint = checkpoint if isinstance(checkpoint, dict) else {}
        self.budget, self.workers = budget or DETAIL_BUDGET, workers or WORKERS
        self.lock = threading.RLock()

    def add(self, item):
        with self.lock:  # details are read in several threads
            self.components[item["id"]] = item
        return item

    def of(self, kind):
        with self.lock:
            return [c for c in self.components.values() if c["type"] == kind]

    def part(self, name, kind, work, complete=True):
        """One category, read on its own so that a failure hides nothing else. `kind` None only adds detail."""
        record = self.kinds.setdefault(kind, {"category": name, "type": kind, "ok": True, "complete": complete}) if kind else None
        try:
            work()
        except SourceError as err:
            self.problems.append({"part": name, "error": str(err), "kind": err.kind})
            if record:
                record.update(ok=False, complete=False, error=str(err), error_kind=err.kind)

    def each(self, name, kind, parents, work, complete=True, follows=False, enriches=None):
        """One request per parent, `workers` at a time.

        At most `budget` parents are asked in one sync, starting after the last one asked; `follows` is for details of
        what an earlier step found in this same sync, which are all read. An object that cannot be read does not stop
        the others. `enriches` says the step adds to the parents, so those not asked keep what was read before.
        """
        items = sorted(self.of(parents), key=lambda c: (len(c["id"]), c["id"]))
        enriches = kind is None if enriches is None else enriches
        state = self.checkpoint.get(name)
        picked, rotating = items, not follows and len(items) > self.budget
        if rotating:
            if not state or state.get("after") is None:
                state = {"after": None, "since": time.time(), "failed": False}
            after = state["after"]
            start = 0 if after is None else next(
                (i for i, c in enumerate(items) if (len(c["id"]), c["id"]) > (len(after), after)), len(items))
            picked = items[start:start + self.budget]
        else:
            self.checkpoint.pop(name, None)
        if enriches:
            chosen = {c["id"] for c in picked}
            for item in items:
                if item["id"] not in chosen:
                    item["partial"] = True
        failed, stop = [], []

        def one(item):
            if stop:
                return
            try:
                work(item, item["id"].split(":", 1)[1])
            except SourceError as err:
                if err.kind in GIVE_UP:
                    stop.append(err)
                else:
                    failed.append(err)
                    if enriches:
                        item["partial"] = True

        def run():
            # one first: if the step cannot work at all, the rest are not sent
            if picked:
                one(picked[0])
            if len(picked) > 1 and not stop and not (failed and self.kinds.get(kind, {}).get("unsupported")):
                with ThreadPoolExecutor(max_workers=self.workers) as pool:
                    list(pool.map(one, picked[1:]))
            if stop:
                raise stop[0]
            if failed:
                raise SourceError(f"{len(failed)} of {len(picked)} could not be read; first: {failed[0]}",
                                  kind=failed[0].kind)

        self.part(name, kind, run, complete)
        record = self.kinds.get(kind)
        parents_ok = self.kinds.get(parents, {}).get("ok") is not False
        if kind and not parents_ok:  # children of parents never asked about must not be marked as gone
            record["complete"] = False
        if rotating:
            if stop:  # nothing is known about where it got to: the same ones are asked again
                self.checkpoint[name] = state
                return
            done = start + len(picked)
            state["failed"] = state["failed"] or bool(failed) or not parents_ok
            if record:
                record.update(complete=False, parents_read=done, parents_total=len(items))
            if done >= len(items):
                # every parent has been asked since `since`: what was not seen in all that time is gone
                if record and complete and not state["failed"]:
                    record["gone_after_seconds"] = int(time.time() - state["since"]) + 60
                state = {"after": None, "since": time.time(), "failed": False}
            else:
                state["after"] = picked[-1]["id"]
            self.checkpoint[name] = state

    def listing(self, name, kind, path, top, keys, entity, id_field, name_field, query=None, meta=None, **more):
        def run():
            for row in walk(get(self.source, path, top, query, **more), top, *keys):
                found = walk(row, *entity)[:1] if entity else [row]
                if not found or found[0].get(id_field) is None:
                    raise SourceError(f"unexpected response from {path}: an entry has no '{id_field}'")
                entry = found[0]
                self.add(component(kind, entry[id_field], entry.get(name_field), meta=meta(row, entry) if meta else None))

        self.part(name, kind, run, **({"complete": False} if kind in ("cvevent", "consolealert") else {}))


def _commserve(found):
    body = get(found.source, "/CommServ", "commcell")
    name = first(body, "commcell", "commCellName")
    if name is None:
        raise SourceError("unexpected response from /CommServ: no CommCell name")
    found.add(component("commserve", "commserve", name, meta={
        "host": body.get("hostName"), "commcellId": first(body, "commcell", "commCellId"),
        "version": body.get("csVersionInfo"), "servicePack": body.get("currentSPVersion"),
        "release": body.get("releaseName"), "timeZone": first(body, "csTimeZone", "TimeZoneName")}))


def _streams(found):
    info = first(get(found.source, "/JobStreamInfo", "jobStreamInfo"), "jobStreamInfo")
    server = found.components.get("commserve:commserve")
    if info and server:
        server["meta"].update({k: str(info[k]) for k in ("activeStreams", "highWatermark") if k in info})


def _clients(found):
    found.listing("clients", "client", "/Client", "clientProperties", (), ("client", "clientEntity"), "clientId",
                  "clientName", meta=lambda row, e: {"host": e.get("hostName"), "displayName": e.get("displayName")})

    def facts(client, key):
        body = first(get(found.source, f"/Client/{quote(key)}", "clientProperties"), "clientProperties")
        if not isinstance(body, dict):
            raise SourceError("unexpected response from /Client/{clientID}: no client properties")
        client["meta"].update({k: str(v) for k, v in (
            ("os", first(body, "client", "osInfo", "OsDisplayInfo", "OSName")),
            ("release", first(body, "client", "versionInfo", "GalaxyRelease", "ReleaseString")),
            ("version", first(body, "client", "versionInfo", "version")),
            ("networkReadiness", first(body, "clientProps", "networkReadiness", "status"))) if v})

    found.each("client details", None, "client", facts)

    def agents(client, key):
        for row in walk(get(found.source, "/Agent", "agentProperties", {"clientId": key}), "agentProperties", "idaEntity"):
            found.add(component("ida", f"{key}-{row.get('applicationId')}", f"{row.get('appName')} on {client['name']}",
                                meta={"agentType": row.get("appName")}, links=[(client["id"], "installed on")]))

    found.each("installed agents", "ida", "client", agents)

    def instances(client, key):
        for row in walk(get(found.source, "/instance", "instanceProperties", {"clientId": key}),
                        "instanceProperties", "instance"):
            found.add(component("instance", row.get("instanceId"), f"{row.get('instanceName')} on {client['name']}",
                                meta={"agentType": row.get("appName"), "instance": row.get("instanceName"),
                                      "client": row.get("clientName") or client["name"], "clientId": key}, links=[(client["id"], "installed on")]))

    found.each("application instances", "instance", "client", instances)


def _groups(found):
    found.listing("client groups", "clientgroup", "/ClientGroup", "groups", (), (), "Id", "name")
    by_name = {c["name"].lower(): c["id"] for c in found.of("client")}

    def members(group, key):
        detail = first(get(found.source, f"/ClientGroup/{quote(key)}", "clientGroupDetail"), "clientGroupDetail")
        if not isinstance(detail, dict):
            raise SourceError("unexpected response from /ClientGroup/{clientGroupId}")
        names = [c.get("clientName") or "" for c in walk(detail, "associatedClients")]
        group["meta"]["members"] = str(len(names))
        group["links"] = [{"to": by_name[n.lower()], "kind": "has member"} for n in names if n.lower() in by_name]

    found.each("client group members", None, "clientgroup", members)


def _roles(found):
    found.listing("virtualization clients", "hypervisor", "/Client/VMPseudoClient", "VSPseudoClientsList", (),
                  ("client",), "clientId", "clientName",
                  meta=lambda row, e: {"host": e.get("hostName"), "hypervisorType": row.get("VSInstanceType")})
    found.listing("virtual server access nodes", "accessnode", "/VSAclientlist", "clients", (), (), "clientId",
                  "clientName", meta=lambda row, e: {"host": e.get("hostName")})

    def index_servers():
        for row in walk(get(found.source, "/IndexServers", "indexServers"), "indexServers"):
            for client in walk(row, "clients"):
                found.add(component("indexserver", client.get("clientId"), client.get("clientName"),
                                    meta={"os": first(row, "osInfo", "Type")}))

    found.part("index servers", "indexserver", index_servers)
    for kind in ("accessnode", "indexserver"):
        for item in found.of(kind):
            client = f"client:{item['id'].split(':', 1)[1]}"
            if client in found.components:
                item["links"] = [{"to": client, "kind": "runs on"}]


def _storage(found):
    found.listing("MediaAgents", "mediaagent", "/V2/MediaAgents", "mediaAgentList", (), ("mediaAgent",),
                  "mediaAgentId", "mediaAgentName",
                  meta=lambda row, e: {"os": first(row, "osInfo", "OsDisplayInfo", "OSName"),
                                       "reportedStatus": row.get("status")})
    found.listing("libraries", "library", "/Library", "response", (), ("entityInfo",), "id", "name")
    def library(item, key):
        info = first(get(found.source, f"/Library/{quote(key)}", "libraryInfo"), "libraryInfo") or {}
        if info.get("libraryType") is None:
            return
        item["meta"]["libraryType"] = "Tape" if str(info["libraryType"]) == "1" else "Other"
        for drive in walk(info, "DriveList"):
            found.add(component("tapedrive", drive.get("driveId"), drive.get("driveName"),
                                links=[(item["id"], "drive of")]))

    found.each("library details", "tapedrive", "library", library, enriches=True)
    found.listing("storage pools", "storagepool", "/StoragePool", "storagePoolList", (), ("storagePoolEntity",),
                  "storagePoolId", "storagePoolName", meta=lambda row, e: {"poolType": row.get("storageType")},
                  headers={"Accept": "application/json"})
    found.listing("storage policies", "storagepolicy", "/StoragePolicy", "policies", (), (), "storagePolicyId",
                  "storagePolicyName", query={"getAll": "TRUE"})
    stores = []

    def pool(item, key):
        detail = first(get(found.source, f"/StoragePool/{quote(key)}", "storagePoolDetails"), "storagePoolDetails") or {}
        for library in walk(detail, "libraryList", "library"):
            item["links"].append({"to": f"library:{library.get('libraryId')}", "kind": "stored in"})
        for agent in walk(detail, "mediaAgents", "mediaAgent"):
            item["links"].append({"to": f"mediaagent:{agent.get('mediaAgentId')}", "kind": "served by"})
        stores.extend((s.get("storeId"), item["id"]) for s in walk(detail, "dedupDBDetailsList") if s.get("storeId"))

    found.each("storage pool details", None, "storagepool", pool)

    def copies(policy, key):
        body = get(found.source, f"/V2/StoragePolicy/{quote(key)}", "policies", {"propertyLevel": "10"})
        for row in walk(body, "policies", "copies"):
            entity = first(row, "StoragePolicyCopy") or {}
            if entity.get("copyId") is None:
                raise SourceError("unexpected response from /V2/StoragePolicy/{id}: a copy has no 'copyId'")
            links = [(policy["id"], "copy of")]
            for field, id_field, kind, why in (("library", "libraryId", "library", "stored in"),
                                               ("mediaAgent", "mediaAgentId", "mediaagent", "written by"),
                                               ("storagePool", "storagePoolId", "storagepool", "in pool")):
                if first(row, field, id_field) is not None:
                    links.append((f"{kind}:{first(row, field, id_field)}", why))
            found.add(component("storagecopy", f"{key}-{entity['copyId']}",
                                f"{entity.get('copyName')} ({policy['name']})", links=links, meta={
                                    "precedence": row.get("copyPrecedence"), "primary": row.get("isDefault"),
                                    "snapCopy": row.get("isSnapCopy"),
                                    "retentionDays": first(row, "retentionRules", "retainBackupDataForDays"),
                                    "retentionCycles": first(row, "retentionRules", "retainBackupDataForCycles")}))

    found.each("storage policy copies", "storagecopy", "storagepolicy", copies)

    def copy_facts(copy, key):
        policy, number = (quote(p) for p in key.split("-", 1))
        body = get(found.source, f"/V2/StoragePolicy/{policy}/Copy/{number}", "copy")
        extra = first(body, "copy", "extendedRetentionRules") or first(body, "copy", "retentionRules") or {}
        source = first(body, "copy", "sourceCopy", "copyName")
        copy["meta"].update({k: str(v) for k, v in (
            ("sourceCopy", source), ("active", first(body, "copy", "active")),
            ("archiverDays", extra.get("retainArchiverDataForDays") if isinstance(extra, dict) else None)) if v is not None})
        size = first(get(found.source, f"/V2/StoragePolicy/{policy}/Copy/{number}/Size", "copyInfo"), "copyInfo") or {}
        copy["meta"].update({k: str(size[v]) for k, v in (("dataSizeGB", "dataSizeInGB"),
                             ("dataWrittenGB", "dataWrittenInGB"), ("oldestJob", "oldestJobStartTime")) if v in size})

    found.each("storage policy copy details", None, "storagecopy", copy_facts, follows=True)

    def databases():
        for store, pool_id in stores:
            info = first(get(found.source, f"/DDBInformation/{quote(store)}", "dedupDBInfo"), "dedupDBInfo") or {}
            details = first(info, "dedupDBDetails")
            if not isinstance(details, dict):
                raise SourceError("unexpected response from /DDBInformation/{ddbStoreId}")
            ddb = found.add(component("ddb", store, details.get("storeName"), f"Status {details.get('status')}",
                                      meta={"partitions": details.get("noOfPartitions"),
                                            "savingPercent": details.get("deDupSavingPercent"),
                                            "sizeOnMedia": details.get("sizeOnMedia"),
                                            "applicationSize": details.get("totalAppSize"),
                                            "jobs": details.get("numberOfJobs"),
                                            "version": details.get("ddbVersion")},
                                      links=[(pool_id, "used by")]))
            for partition in walk(info, "subStoreList"):
                agent = first(partition, "MediaAgent") or {}
                total, free = partition.get("totalCapacityMB"), partition.get("freeDiskSpaceMB")
                capacity = {"total_bytes": int(total * 1048576), "free_bytes": int(free * 1048576)} if isinstance(total, (int, float)) and \
                    isinstance(free, (int, float)) and total else None
                found.add(component(
                    "ddbpartition", f"{store}-{partition.get('subStoreId')}",
                    f"{details.get('storeName')} partition {partition.get('subStoreId')}",
                    f"Status {partition.get('status')}", capacity=capacity,
                    meta={"path": partition.get("Path"), "offlineReason": partition.get("offlineReason")},
                    links=[(ddb["id"], "partition of")] +
                          ([(f"mediaagent:{agent['id']}", "hosted on")] if agent.get("id") is not None else [])))

    # stores are only known through pools, so these lists can never show that one is gone
    found.part("deduplication databases", "ddb", databases, complete=False)
    found.kinds.setdefault("ddbpartition", {"category": "deduplication partitions", "type": "ddbpartition",
                                            "ok": found.kinds["ddb"]["ok"], "complete": False})


def _protection(found):
    def backup_sets(client, key):
        for row in walk(get(found.source, "/Backupset", "backupsetProperties", {"clientId": key}),
                        "backupsetProperties", "backupSetEntity"):
            found.add(component("backupset", row.get("backupsetId"),
                                f"{row.get('backupsetName')} ({row.get('appName')}, {client['name']})",
                                meta={"agentType": row.get("appName"), "backupset": row.get("backupsetName"),
                                      "client": row.get("clientName") or client["name"], "clientId": key},
                                links=[(client["id"], "belongs to")]))

    found.each("backup sets", "backupset", "client", backup_sets)

    def subclients(client, key):
        for row in walk(get(found.source, "/Subclient", "subClientProperties", {"clientId": key}),
                        "subClientProperties", "subClientEntity"):
            parent = f"backupset:{row.get('backupsetId')}"
            found.add(component("subclient", row.get("subclientId"),
                                f"{row.get('subclientName')} ({row.get('appName')}, {client['name']})",
                                meta={"agentType": row.get("appName"), "clientName": row.get("clientName") or client["name"],
                                      "clientId": key, **{k: row.get(k) for k in (
                                          "appName", "applicationId", "instanceName", "instanceId", "backupsetName",
                                          "backupsetId", "subclientName", "subclientId")}},
                                links=[(client["id"], "protects data of")] +
                                      ([(parent, "in backup set")] if row.get("backupsetId") else [])))

    found.each("subclients", "subclient", "client", subclients)

    def content(subclient, key):
        body = get(found.source, f"/Subclient/{quote(key)}", "subClientProperties")
        entry = first(body, "subClientProperties") or {}
        items = walk(entry, "content")
        common = first(entry, "commonProperties") or {}
        policy = first(common, "storageDevice", "dataBackupStoragePolicy", "storagePolicyId")
        subclient["meta"].update({k: str(v)[:1000] for k, v in (
            ("content", ", ".join(c["path"] for c in items if c.get("path"))),
            ("exclusions", ", ".join(c["excludePath"] for c in items if c.get("excludePath"))),
            ("backupEnabled", common.get("enableBackup")), ("streams", common.get("numberOfBackupStreams")),
            ("intelliSnap", first(common, "snapCopyInfo", "isSnapBackupEnabled")),
            ("snapEngine", first(common, "snapCopyInfo", "snapToTapeSelectedEngine", "snapShotEngineName"))) if v not in (None, "")})
        if policy is not None:
            subclient["links"].append({"to": f"storagepolicy:{policy}", "kind": "backs up to"})

    found.each("subclient content", None, "subclient", content, follows=True)

    def policies():
        for row in walk(get(found.source, "/SubclientPolicies", "subClientPolicies"), "subClientPolicies"):
            entity = first(row, "subclientPolicyEntity") or {}
            found.add(component("subclientpolicy", entity.get("subclientPolicyId"), entity.get("subclientPolicyName"),
                                meta={"agentType": row.get("idaType")}))

    found.part("subclient policies", "subclientpolicy", policies)
    found.listing("plans", "plan", "/V2/Plan", "plans", (), ("plan",), "planId", "planName")

    def associations(plan, key):
        body = get(found.source, f"/v2/Plan/{quote(key)}/AssociatedEntities", "entities")
        for row in walk(body, "entities"):
            target = f"subclient:{row.get('subclientId')}"
            if target in found.components:
                plan["links"].append({"to": target, "kind": "protects"})

    found.each("plan associations", None, "plan", associations)


def _schedules(found):
    def tasks(kind, body, links):
        for row in walk(body, "taskDetail"):
            task = first(row, "task") or {}
            if task.get("taskId") is None:
                raise SourceError("unexpected response: a schedule has no 'taskId'")
            key = f"{kind}:{task['taskId']}"
            with found.lock:
                existing = found.components.get(key)
                if existing:
                    existing["links"] += [{"to": to, "kind": why} for to, why in links]
                else:
                    item = found.add(component(kind, task["taskId"], task.get("taskName") or f"Schedule {task['taskId']}",
                                               meta={"disabled": first(task, "taskFlags", "disabled")}, links=links))
                    # other clients of this schedule may have been asked in an earlier sync
                    if len(found.of("client")) > found.budget:
                        item["partial"] = True

    found.part("schedule policies", "schedulepolicy", lambda: tasks(
        "schedulepolicy", get(found.source, "/SchedulePolicy", "taskDetail"), []))
    found.each("schedules", "schedule", "client", lambda client, key: tasks(
        "schedule", get(found.source, "/Schedules", "taskDetail", {"clientId": key}), [(client["id"], "scheduled for")]))

    def patterns(path):
        def work(item, key):
            info = first(get(found.source, f"{path}/{quote(key)}", "taskInfo"), "taskInfo") or {}
            steps = walk(info, "subTasks")
            text = [first(s, "pattern", "description") or first(s, "subTask", "subTaskName") for s in steps]
            zone = next((first(s, "pattern", "timeZone", "TimeZoneID") for s in steps), None)
            item["meta"].update({k: str(v)[:1000] for k, v in (("pattern", "; ".join(t for t in text if t)),
                                                               ("timeZone", zone)) if v not in (None, "")})
        return work

    found.each("schedule policy details", None, "schedulepolicy", patterns("/SchedulePolicy"))
    found.each("schedule details", None, "schedule", patterns("/Schedules"), follows=True)


def _alerts(found):
    def rules():
        for row in walk(get(found.source, "/AlertRule", "alertList"), "alertList"):
            alert = first(row, "alert") or {}
            found.add(component("alertrule", alert.get("id"), alert.get("name"), meta={
                "alertType": first(row, "alertType", "name"), "category": first(row, "alertCategory", "name")}))

    found.part("alert definitions", "alertrule", rules)

    def rule(item, key):
        # the reply also carries notification and file-share settings, which are not kept
        detail = first(get(found.source, f"/AlertRule/{quote(key)}", "alertDetail"), "alertDetail") or {}
        item["meta"].update({k: str(v) for k, v in (("severity", detail.get("alertSeverity")),
                             ("description", first(detail, "alert", "description"))) if v not in (None, "")})

    found.each("alert definition details", None, "alertrule", rule)

    def console():
        for row in walk(get(found.source, "/Alert", "feedsList", {"pageNo": "1", "pageCount": "1"}), "feedsList"):
            client = first(row, "client", "clientId")
            found.add(component("consolealert", row.get("liveFeedId"), row.get("alertName"), f"Severity {row.get('severity')}",
                                meta={"job": row.get("jobId"), "detected": first(row, "detectedTime", "timeValue")},
                                links=[(f"client:{client}", "about")] if client else []))

    found.part("console alerts", "consolealert", console, complete=False)

    def events():
        since = str(int(time.time()) - EVENT_HOURS * 3600)
        rows = walk(get(found.source, "/Events", "commservEvents", {"fromTime": since}), "commservEvents")
        if len(rows) > EVENT_LIMIT:
            found.problems.append({"part": "events", "kind": "limit",
                                   "error": f"Only the newest {EVENT_LIMIT} of {len(rows)} events of the last "
                                            f"{EVENT_HOURS} hours are kept."})
        for row in rows[-EVENT_LIMIT:]:
            client = first(row, "clientEntity", "clientId")
            found.add(component("cvevent", row.get("id"), f"{row.get('subsystem')}: {row.get('eventCode')}",
                                f"Severity {row.get('severity')}",
                                meta={"description": str(row.get("description") or "")[:1000], "job": row.get("jobId")},
                                links=[(f"client:{client}", "about")] if client else []))

    found.part("events", "cvevent", events, complete=False)


def _rows(found, name, kind, path, top, pick, query=None):
    """One list, read whole. `pick(row)` gives (id, name, meta); only those fields are kept."""
    def run():
        for row in walk(get(found.source, path, top, query), top):
            key, label, meta = pick(row)
            if key is None:
                raise SourceError(f"unexpected response from {path}: an entry has no id")
            found.add(component(kind, key, label, meta=meta))

    found.part(name, kind, run)


def _administration(found):
    """CommCell accounts, companies, workflows, key providers and the licence, as Commvault's SDK reads them.
    Names and ids only: no e-mail addresses, permissions of people, serial numbers or codes are kept."""
    _rows(found, "CommCell users", "cvuser", "/v4/user", "users",
          lambda r: (r.get("id"), r.get("name"), {}), {"additionalProperties": "true"})
    _rows(found, "user groups", "cvusergroup", "/V4/UserGroup", "userGroups",
          lambda r: (r.get("id"), r.get("name"), {}), {"includeSystemCreated": "true", "level": "10"})
    _rows(found, "roles", "cvrole", "/V4/Role", "roles",
          lambda r: (r.get("id"), r.get("name"), {"company": first(r, "company", "name")}))
    _rows(found, "companies", "organization", "/Organization", "providers",
          lambda r: (first(r, "shortName", "id"), r.get("connectName"), {"commcell": first(r, "commcell", "commCellName")}))
    _rows(found, "workflows", "cvworkflow", "/Workflow", "container",
          lambda r: (first(r, "entity", "workflowId"), first(r, "entity", "workflowName"),
                     {"description": str(r.get("description") or "")[:500]}))
    _rows(found, "key management servers", "keyprovider", "/CommCell/KeyManagementServers", "keyProviders",
          lambda r: (first(r, "provider", "keyProviderId"), first(r, "provider", "keyProviderName"),
                     {"providerType": r.get("keyProviderType")}))

    def licence():
        body = get(found.source, "/CommcellRegistrationInformation", "commcellId")
        if body:
            found.add(component("cvlicense", body["commcellId"], "CommCell licence", meta={
                "licenseMode": body.get("licenseMode"), "expiryDate": body.get("expiryDate"),
                "oemName": body.get("oemName")}))

    found.part("CommCell licence", "cvlicense", licence)


def _recovery(found):
    """Replication, failover and recovery groups, their targets, DR backup destinations and operation windows."""
    def replication(row):
        group = row.get("replicationGroup") or {}
        if group.get("replicationGroupId"):
            return group["replicationGroupId"], group.get("replicationGroupName"), {}
        return (first(row, "taskDetail", "task", "taskId"),
                first(row, "taskDetail", "subTasks", "subTask", "subTaskName"), {})

    _rows(found, "replication groups", "replicationgroup", "/ReplicationGroups", "replicationGroups", replication)
    _rows(found, "failover groups", "failovergroup", "/FailoverGroups", "vApp",
          lambda r: (first(r, "vAppEntity", "vAppId"), first(r, "vAppEntity", "vAppName"), {}))
    _rows(found, "recovery groups", "recoverygroup", "/RecoveryGroups", "recoveryGroups",
          lambda r: (r.get("id"), r.get("name"), {}))
    _rows(found, "recovery targets", "recoverytarget", "/V4/RecoveryTargets", "recoveryTargets",
          lambda r: (r.get("id"), r.get("name"), {"applicationType": r.get("applicationType")}))
    _rows(found, "DR backup destinations", "drdestination", "/V4/DRBackup/BackupDestinations", "backupdestinations",
          lambda r: (first(r, "planBackupDestination", "id"), first(r, "planBackupDestination", "name"), {}))

    def windows(client, key):
        body = get(found.source, "/OperationWindow/OpWindowList", "error", {"clientId": key})
        if first(body, "error", "errorCode") not in (None, 0, "0"):
            raise SourceError("Commvault reported an error listing operation windows")
        for rule in walk(body, "operationWindow"):
            if rule.get("ruleId") is None:
                raise SourceError("unexpected response: an operation window has no 'ruleId'")
            found.add(component("operationwindow", f"{key}-{rule['ruleId']}", rule.get("name"),
                                meta={"enabled": rule.get("ruleEnabled")},
                                links=[(client["id"], "restricts operations of")]))

    found.each("operation windows", "operationwindow", "client", windows)


def _virtual_machines(found):
    """The virtual machines the CommServe knows (GET /v4/VirtualMachines, as the SDK reads it). The reply names no
    id, so a machine is identified by its hypervisor and name; two alike are numbered in the order listed."""
    def run():
        hypervisors = {c["name"].lower(): c["id"] for c in found.of("hypervisor")}
        seen = {}
        for row in walk(get(found.source, "/v4/VirtualMachines", "virtualMachines"), "virtualMachines"):
            name, host = row.get("name"), str(first(row, "hypervisor", "name") or "")
            if not name:
                raise SourceError("unexpected response from /v4/VirtualMachines: a machine has no name")
            key = f"{host}/{name}"
            seen[key] = seen.get(key, 0) + 1
            target = hypervisors.get(host.lower())
            found.add(component("vm", key if seen[key] == 1 else f"{key}#{seen[key]}", name,
                                meta={"hypervisor": host, "vendorType": row.get("vendor"),
                                      "displayName": row.get("displayName")},
                                links=[(target, "found on")] if target else []))

    found.part("virtual machines", "vm", run)


def _media_agents(found):
    def detail(agent, key):
        entry = first(get(found.source, f"/V2/MediaAgents/{quote(key)}", "mediaAgentList"), "mediaAgentList") or {}
        props = first(entry, "mediaAgentProps") or {}
        agent["meta"].update({k: str(v) for k, v in (
            ("indexCache", first(props, "indexLogsCacheInfo", "logsCachePath", "path")),
            ("powerManagement", first(entry, "powerManagementInfo", "isPowerManagementEnabled"))) if v not in (None, "")})

    found.each("MediaAgent details", None, "mediaagent", detail)


def discover(source, seen_clients, checkpoint=None, budget=None, workers=None):
    """Everything BackupWrap reads of a CommServe's configuration and infrastructure.

    `seen_clients` ({id: name}) are the clients named by recent jobs; they are kept even if /Client cannot be read.
    """
    found = Discovery(source, checkpoint, budget, workers)
    found.part("CommServe", "commserve", lambda: _commserve(found))
    found.part("job streams", None, lambda: _streams(found))
    _clients(found)
    for key, name in seen_clients.items():
        found.components.setdefault(f"client:{key}", component("client", key, name, "Seen in recent jobs"))
    _groups(found)
    _roles(found)
    _storage(found)
    _protection(found)
    _schedules(found)
    _alerts(found)
    _virtual_machines(found)
    _media_agents(found)
    _administration(found)
    _recovery(found)
    return {"components": list(found.components.values()), "problems": found.problems,
            "categories": list(found.kinds.values()), "checkpoint": found.checkpoint}
