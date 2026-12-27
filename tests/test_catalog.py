import importlib.util
import unittest
from pathlib import Path

spec = importlib.util.spec_from_file_location("build_catalog", Path(__file__).parents[1] / "scripts/build_catalog.py")
catalog = importlib.util.module_from_spec(spec)
spec.loader.exec_module(catalog)


class CatalogTests(unittest.TestCase):
    def setUp(self):
        self.lists, self.features, self.missed = catalog.build()

    def test_every_listed_operation_belongs_to_one_feature(self):
        self.assertEqual(self.missed, {"veeam": [], "commvault": []})
        for vendor, data in self.lists.items():
            self.assertEqual(sum(f["documented"] for f in self.features if f["vendor"] == vendor), len(data["operations"]))

    def test_nothing_is_claimed_that_the_vendor_list_does_not_contain(self):
        for vendor, data in self.lists.items():
            listed = {catalog.key(vendor, o) for o in data["operations"]}
            self.assertEqual([i for i in catalog.IMPLEMENTED[vendor] if i not in listed], [])

    def test_built_operations_appear_in_the_connector_code(self):
        code = "".join(p.read_text(encoding="utf-8") for p in (Path(__file__).parents[1] / "backupwrap").glob("*.py"))
        for vendor, operations in catalog.IMPLEMENTED.items():
            for operation in operations:
                path = operation.split(" ", 1)[1]
                words = [w for w in path.split("/") if w and not w.startswith("{") and w not in ("api", "v1")]
                if path.startswith("/api/v1/jobs/{id}/"):
                    words = words[-1:]
                self.assertTrue(all(w in code for w in words), operation)

    def test_no_feature_claims_real_server_validation(self):
        self.assertEqual({f["real_server"] for f in self.features}, {"not validated"})


if __name__ == "__main__":
    unittest.main()
