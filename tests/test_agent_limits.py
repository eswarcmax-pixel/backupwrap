import unittest

from backupwrap.common import SourceError
from backupwrap.managed import Manager, permitted


class Job:
    def __init__(self, ident):
        self.id, self.actions = ident, ["start", "stop"]


class Source:
    def __init__(self):
        self.done = []

    def jobs(self):
        return [Job("1"), Job("2")]

    def act(self, job, action):
        self.done.append((job.id, action))
        return "accepted", None


class Limits(unittest.TestCase):
    def test_no_local_limit_allows_what_the_job_offers(self):
        self.assertEqual(permitted({}, "1", ["start", "stop"]), ["start", "stop"])

    def test_limits_on_operations_and_jobs(self):
        credential = {"allowed_actions": ["start"], "allowed_jobs": ["1"]}
        self.assertEqual(permitted(credential, "1", ["start", "stop"]), ["start"])
        self.assertEqual(permitted(credential, "2", ["start"]), [])
        self.assertEqual(permitted({"allowed_actions": []}, "1", ["start"]), [])

    def test_the_agent_refuses_and_names_the_account(self):
        source = Source()

        class Store:
            def get(self, key):
                return {"username": "svc-backup", "allowed_actions": ["start"]}

        manager = Manager(Store(), allow_actions=True)
        manager.update([{"id": "c"}])
        manager.source = lambda connection: (source, "present")
        with self.assertRaisesRegex(SourceError, "local settings"):
            manager.act("c", "1", "stop")
        self.assertEqual(source.done, [])
        self.assertEqual(manager.act("c", "1", "start")[0], "accepted (as svc-backup)")


if __name__ == "__main__":
    unittest.main()
