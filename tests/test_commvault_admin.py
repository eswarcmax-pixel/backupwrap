import unittest

from backupwrap import commvault_admin, component_ops
from backupwrap.common import SourceError
from tests.test_commvault_contract import simulator as server


class Fake:
    """Records what is sent; answers reads as the simulator does and writes as told."""

    def __init__(self, replies=None, keep=True):
        self.sent, self.replies, self.keep = [], replies or {}, keep

    def _call(self, method, path, query=None, json_body=None, headers=None):
        self.sent.append((method, path, query, json_body))
        if method == "GET":
            return server.commvault_read(method, path, query or {}) or {}
        if self.keep and path == "/Subclient":
            props = json_body["subClientProperties"]
            server.CV_MADE["subclients"].append({"client": 11, "content": props["content"], "entity": {
                "subclientId": 700, "subclientName": props["subClientEntity"]["subclientName"],
                "appName": "File System", "backupsetId": 1100}})
        return self.replies.get(path, {"response": {"errorCode": 0}})


TARGET = {"client": "fs01", "clientId": "11", "agentType": "File System", "backupset": "defaultBackupSet"}


class CommvaultOperations(unittest.TestCase):
    def setUp(self):
        for made in server.CV_MADE.values():
            made.clear()

    def test_each_level_is_sent_as_named_and_reported_as_started_only(self):
        for name, level in commvault_admin.LEVELS.items():
            fake = Fake({"/Subclient/102/action/backup": {"taskId": 1, "jobIds": ["9"]}})
            said = commvault_admin.operate(fake, "subclient:102", name)
            self.assertEqual(fake.sent, [("POST", "/Subclient/102/action/backup", {"backupLevel": level}, None)])
            self.assertIn("started job 9", said)

    def test_a_reply_without_a_job_or_with_an_error_is_not_success(self):
        for reply in ({}, {"errorCode": 5, "jobIds": ["9"]}):
            with self.assertRaises(SourceError):
                commvault_admin.operate(Fake({"/Backupset/1100/action/backup": reply}), "backupset:1100",
                                        "cv_backupset_backup")

    def test_a_new_subclient_is_read_back_before_it_is_called_confirmed(self):
        ask = {"name": "logs", "paths": ["/var/log"], "policy": "Gold", "target": TARGET}
        fake = Fake()
        said = commvault_admin.operate(fake, "backupset:1100", "cv_create_subclient", ask)
        self.assertTrue(said.startswith(component_ops.CONFIRMED), said)
        body = next(s[3] for s in fake.sent if s[0] == "POST")["subClientProperties"]
        self.assertEqual(body["content"], [{"path": "/var/log"}])
        self.assertEqual(body["commonProperties"]["storageDevice"]["dataBackupStoragePolicy"],
                         {"storagePolicyName": "Gold"})
        with self.assertRaises(SourceError):  # the name is taken now, so nothing more is sent
            commvault_admin.operate(Fake(), "backupset:1100", "cv_create_subclient", ask)
        server.CV_MADE["subclients"].clear()
        said = commvault_admin.operate(Fake(keep=False), "backupset:1100", "cv_create_subclient", ask)
        self.assertTrue(said.startswith("Not confirmed"), said)

    def test_a_new_backup_set_is_sent_as_the_sdk_sends_it_and_read_back(self):
        class Writes(Fake):
            def _call(self, method, path, query=None, json_body=None, headers=None):
                if (method, path) == ("POST", "/Backupset"):
                    entity = json_body["association"]["entity"][0]
                    server.CV_MADE["backupsets"].append({"client": 11, "backupsetId": 800, "appName": entity["appName"],
                                                         "backupsetName": entity["backupsetName"]})
                return super()._call(method, path, query, json_body, headers)

        fake = Writes()
        said = commvault_admin.operate(fake, "instance:110", "cv_create_backupset",
                                       {"name": "weekly", "target": {**TARGET, "instance": "default"}})
        self.assertTrue(said.startswith(component_ops.CONFIRMED), said)
        self.assertEqual(next(s[3] for s in fake.sent if s[0] == "POST")["association"]["entity"][0],
                         {"clientName": "fs01", "appName": "File System", "instanceName": "default",
                          "backupsetName": "weekly"})

    def test_a_plan_is_sent_as_the_sdk_sends_it_and_read_back(self):
        class Planned(Fake):
            def _call(self, method, path, query=None, json_body=None, headers=None):
                if method == "POST":
                    server.CV_MADE["plans"]["102"] = (json_body["subClientProperties"].get("planEntity") or {}).get("planName")
                return super()._call(method, path, query, json_body, headers)

        fake = Planned()
        said = commvault_admin.operate(fake, "subclient:102", "cv_assign_plan", {"plan": "Server plan"})
        self.assertTrue(said.startswith(component_ops.CONFIRMED), said)
        self.assertEqual(fake.sent[0][3], {"subClientProperties": {"planEntity": {"planName": "Server plan"},
                                                                   "useContentFromPlan": True}})
        fake = Planned()
        self.assertTrue(commvault_admin.operate(fake, "subclient:102", "cv_remove_plan").startswith(component_ops.CONFIRMED))
        self.assertEqual(fake.sent[0][3], {"subClientProperties": {"removePlanAssociation": True}})
        said = commvault_admin.operate(Fake(), "subclient:102", "cv_assign_plan", {"plan": "Server plan"})
        self.assertTrue(said.startswith("Not confirmed"), said)  # accepted, but the plan is not there
        for name in ("cv_assign_plan", "cv_remove_plan"):
            self.assertIn(name, component_ops.DISRUPTIVE)

    def test_what_was_not_read_is_never_guessed(self):
        fake = Fake()
        with self.assertRaises(SourceError):
            commvault_admin.operate(fake, "backupset:1100", "cv_create_subclient",
                                    {"name": "x", "paths": ["/x"], "policy": "Gold", "target": {}})
        self.assertEqual(fake.sent, [])

    def test_log_backups_are_for_databases_and_creating_needs_a_second_person(self):
        self.assertNotIn("cv_backup_log", commvault_admin.offered("subclient", {"agentType": "File System"}))
        self.assertIn("cv_backup_log", commvault_admin.offered("subclient", {"agentType": "Oracle"}))
        for name in commvault_admin.CREATES:
            self.assertIn(name, component_ops.DISRUPTIVE)
            self.assertEqual(component_ops.MODE[name], "allow_configuration")
