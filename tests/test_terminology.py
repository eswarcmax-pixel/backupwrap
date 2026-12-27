"""The terminology registry and how vendor operations map onto it."""

import importlib.util
import re
import unittest
from pathlib import Path

from backupwrap import commvault_admin
from backupwrap import veeam
from backupwrap.commvault import Commvault
from backupwrap.commvault_infra import TYPES

ROOT = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("terms", ROOT / "backend" / "app" / "terms.py")
terms = importlib.util.module_from_spec(spec)
spec.loader.exec_module(terms)
REGISTRY = terms.REGISTRY
SOURCES = [p for p in (ROOT / "frontend" / "src").rglob("*.js*")]


LAB = type("Lab", (), {"simulator": True})()  # operations not validated on a real server are offered only here


def commvault_actions():
    source = Commvault(LAB, None, None, allow_actions=True, unverified=True)
    return {a for state in ("running", "failed", "warning", "success") for paused in (False, True)
            for a in source._actions("Backup", state, "1", paused)}


def veeam_actions():
    source = veeam.Veeam(LAB, allow_actions=True, allow_configuration=True)
    return {a for state in veeam.ACTIONS for a in source.actions_for(state, "Backup")}


class Registry(unittest.TestCase):
    def test_every_entry_is_complete(self):
        for key, entry in REGISTRY["entities"].items():
            self.assertTrue(entry["unified"] or entry["veeam"] or entry["commvault"], key)
            self.assertTrue(entry["description"] and entry["context"], key)
        self.assertEqual(set(REGISTRY["versions"]), {"veeam", "commvault"})

    def test_offered_operations_are_the_implemented_ones(self):
        offered = {"veeam": veeam_actions() | {"create", "edit", "proxy_enable", "proxy_disable", "repository_rescan",
                                                            "server_rescan", "maintenance_on", "maintenance_off",
                                                            "failover_now", "failover_undo", "failover_planned", "failover_permanent",
                                                            "failback_start", "failback_switch", "failback_commit", "failback_undo", "instant_recovery", "instant_recovery_stop"}, "commvault": commvault_actions() | set(commvault_admin.OPERATIONS)}
        for vendor, actions in offered.items():
            implemented = {k for k, a in REGISTRY["actions"].items() if (a[vendor] or {}).get("implemented")}
            self.assertEqual(actions, implemented, vendor)

    def test_commvault_operations_keep_commvault_names(self):
        self.assertEqual([terms.action_label(a, "commvault") for a in ("start", "stop", "retry")],
                         ["Backup Now", "Kill", "Resubmit"])
        self.assertEqual([terms.action_label(a, "veeam") for a in ("start", "stop", "retry")], ["Start", "Stop", "Retry"])

    def test_every_operation_explains_its_effect(self):
        for key, action in REGISTRY["actions"].items():
            for vendor in ("veeam", "commvault"):
                if action[vendor]:
                    self.assertTrue(action[vendor]["effect"], f"{key} {vendor}")

    def test_concepts_are_not_mixed_between_vendors(self):
        entities = REGISTRY["entities"]
        self.assertIsNone(entities["backup_proxy"]["commvault"])
        self.assertIsNone(entities["media_agent"]["veeam"])
        self.assertNotEqual(entities["job"]["veeam"], entities["job"]["commvault"])

    def test_component_types_and_vendor_fields_are_registered(self):
        collected = (ROOT / "backupwrap" / "veeam_infra.py").read_text(encoding="utf-8")
        types = set(re.findall(r'\("[\w -]+", "(\w+)", \w+\)', collected)) | set(TYPES)
        self.assertEqual(types, set(REGISTRY["components"]))
        for key in list(REGISTRY["components"].values()) + ["client", "cv_agent", "backup_set", "subclient"]:
            self.assertIn(key, REGISTRY["entities"])


class Frontend(unittest.TestCase):
    def test_terms_used_by_screens_exist(self):
        for path in SOURCES:
            text = path.read_text(encoding="utf-8")
            for key in re.findall(r'\b(?:term|tip)\("(\w+)"', text):
                self.assertIn(key, REGISTRY["entities"], path.name)
            for key in re.findall(r"\bPAGES\.(\w+)", text):
                self.assertIn(key, REGISTRY["pages"], path.name)

    def test_screens_that_use_the_registry_import_it(self):
        for path in SOURCES:
            text = path.read_text(encoding="utf-8")
            imported = " ".join(re.findall(r'import \{([^}]*)\} from "[./]+/terms"', text))
            for name in ("PAGES", "term", "tip", "actionLabel", "actionEffect", "actionFor", "componentName", "componentKey"):
                used = re.search(r"\bPAGES\." if name == "PAGES" else rf"\b{name}\(", text)
                if used and path.name != "terms.js":
                    self.assertIn(name, imported, path.name)

    def test_retired_module_names_do_not_return(self):
        retired = ("Job Center", "Live Activity", "Protection Center", "Infrastructure Center", "Storage Intelligence",
                   "Run History", "Alerts & Incidents")
        for path in SOURCES:
            text = path.read_text(encoding="utf-8")
            for name in retired:
                self.assertNotIn(name, text, path.name)


if __name__ == "__main__":
    unittest.main()
