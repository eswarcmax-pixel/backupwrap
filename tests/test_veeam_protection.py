import unittest

from backupwrap.common import SourceError
from backupwrap.veeam_protection import protection


class FakeVeeam:
    def __init__(self, objects, points, fail=()):
        self.objects, self.points, self.fail = objects, points, fail

    def _call(self, method, path, query=None):
        if path == "/api/v1/backups":
            return {"data": [{"id": "b1", "jobId": "j1", "name": "Daily", "repositoryId": "r1", "repositoryName": "Main"},
                             {"id": "b2", "jobId": "j2", "name": "Copy"}]}
        if path == "/api/v1/backupObjects":
            return {"data": self.objects}
        key = query["backupObjectIdFilter"]
        if key in self.fail:
            raise SourceError("HTTP 500")
        return {"data": self.points.get(key, [])}


def item(key, backup, object_id, name):
    return {"id": key, "backupId": backup, "objectId": object_id, "name": name, "platformName": "VMware",
            "platformId": "p", "type": "VM"}


POINT = {"id": "rp1", "backupId": "b1", "creationTime": "2026-01-01T00:00:00Z", "type": "Full"}


class Protection(unittest.TestCase):
    def test_one_machine_in_two_backups_is_one_workload_with_both_jobs(self):
        found = protection(FakeVeeam([item("o1", "b1", "vm-1", "a"), item("o2", "b2", "vm-1", "a")], {"o1": [POINT]}))
        [asset] = found["assets"]
        self.assertEqual(["j1", "j2"], asset["jobs"])
        self.assertEqual("Main", asset["points"][0]["repository_name"])
        self.assertTrue(found["complete"])

    def test_the_same_id_under_another_name_is_not_merged(self):
        found = protection(FakeVeeam([item("o1", "b1", "vm-1", "a"), item("o2", "b2", "vm-1", "b")], {}))
        self.assertEqual(2, len(found["assets"]))

    def test_an_unreadable_point_list_is_not_reported_as_empty(self):
        found = protection(FakeVeeam([item("o1", "b1", "vm-1", "a")], {}, fail={"o1"}))
        self.assertFalse(found["assets"][0]["points_collected"])
        self.assertFalse(found["complete"])


if __name__ == "__main__":
    unittest.main()
