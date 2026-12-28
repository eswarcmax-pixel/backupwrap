"""Every Commvault operation counted as built must actually be sent, and nothing else may be.

The replies are the simulator's: made up, shaped as Commvault's pages and SDK show them. Passing says the connector
sends what the catalog claims and can read such replies, not that a real CommServe answers this way.
"""

import importlib.util
import os
import re
import unittest
from pathlib import Path

from backupwrap.commvault import Commvault

ROOT = Path(__file__).parents[1]


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, ROOT / path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


os.environ.setdefault("VENDOR", "commvault")
os.environ.setdefault("PASSWORD", "test-only")
simulator = load("simulator", "simulators/server.py")
catalog = load("build_catalog", "scripts/build_catalog.py")
CHANGES = {"POST /Login", "POST /Subclient/{subclientId}/action/backup", "POST /Job/{jobId}/action/kill",
           "POST /Backupset/{backupsetId}/action/backup", "POST /Subclient", "POST /Backupset",
           "POST /Subclient/{subclientId}",
           "POST /Job/{jobId}/action/pause", "POST /Job/{jobId}/action/resume", "POST /DoBrowse", "POST /CreateTask"}  # see test_commvault_admin


class Recording:
    simulator = True

    def __init__(self):
        self.sent = set()

    def request(self, method, path, query=None, **kwargs):
        if path == "/Login":
            return {"token": "x"}
        if path == "/Job":
            self.sent.add("GET /Job")
            return {"totalRecordsWithoutPaging": 1, "jobs": [{"jobSummary": {
                "jobId": 5, "jobStartTime": 100, "status": "Failed", "jobType": "Backup", "subclient": {
                    "clientName": "fs01", "clientId": 12, "subclientName": "default", "subclientId": 102}}}]}
        self.sent.add(f"{method} {path}")
        reply = simulator.commvault_read(method, path, query or {})
        assert reply is not None, f"the simulator has no answer for {method} {path}"
        return reply


def matches(template, request):
    if template == "GET /Plan/{planId}/AssociatedEntities":  # sent with the version prefix its page shows
        template = "GET /v2/Plan/{planId}/AssociatedEntities"
    return re.fullmatch(re.sub(r"\\\{[^}]*\\\}", "[^/]+", re.escape(template)), request) is not None


class CommvaultContract(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.http = Recording()
        cls.source = Commvault(cls.http, "u", "p")
        cls.jobs = cls.source.jobs()
        cls.found = cls.source.inventory()

    def test_every_built_read_is_sent_and_nothing_else(self):
        reads = [o for o in catalog.IMPLEMENTED["commvault"] if o not in CHANGES]
        self.assertEqual([o for o in reads if not any(matches(o, r) for r in self.http.sent)], [])
        self.assertEqual([r for r in self.http.sent if not any(matches(o, r) for o in reads)], [])
        self.assertFalse([r for r in self.http.sent if r.startswith("POST") and r != "POST /JobDetails"])

    def test_every_reply_is_understood_and_related(self):
        self.assertEqual(self.found["problems"], [])
        by_id = {c["id"]: c for c in self.found["components"]}
        linked = lambda key: {link["to"] for link in by_id[key]["links"]}
        self.assertEqual(linked("subclient:102"), {"client:12", "backupset:1200", "storagepolicy:9"})
        self.assertEqual(by_id["subclient:102"]["meta"]["exclusions"], "/data/tmp")
        self.assertIn("subclient:102", linked("plan:3"))
        self.assertEqual(linked("storagecopy:9-14"), {"storagepolicy:9", "library:4", "mediaagent:1", "storagepool:5"})
        self.assertEqual((by_id["replicationgroup:6"]["name"], by_id["cvworkflow:11"]["name"],
                          by_id["organization:4"]["name"]), ("DR VMs", "Nightly report", "Example company"))
        self.assertEqual(linked("operationwindow:12-1"), {"client:12"})
        self.assertEqual(by_id["vm:vcenter01/web01"]["meta"]["vendorType"], "VMware")
        self.assertNotIn("not-kept", str(self.found["components"]))
        self.assertEqual(linked("ddbpartition:77-1"), {"ddb:77", "mediaagent:1"})
        self.assertEqual((by_id["library:7"]["meta"]["libraryType"], linked("tapedrive:1")), ("Tape", {"library:7"}))
        self.assertGreater(by_id["ddbpartition:77-1"]["capacity"]["total_bytes"], 0)
        self.assertEqual(self.jobs[0].native["storage_policy"], "Gold")

    def test_a_reply_without_its_list_is_a_problem_not_an_empty_estate(self):
        class Broken(Recording):
            def request(self, method, path, query=None, **kwargs):
                if path == "/Subclient":
                    return {"errorCode": 5}
                return super().request(method, path, query, **kwargs)

        found = Commvault(Broken(), "u", "p").inventory()
        self.assertIn("subclients", [p["part"] for p in found["problems"]])
        self.assertFalse(next(c for c in found["categories"] if c["type"] == "subclient")["complete"])


if __name__ == "__main__":
    unittest.main()
