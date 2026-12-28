"""Large inventories: read in turns, never cut off, and one bad object does not lose the rest."""

import threading
import unittest

from backupwrap.common import SourceError
from backupwrap.commvault_infra import Discovery, component


class Collection(unittest.TestCase):
    def setUp(self):
        self.checkpoint, self.asked, self.lock = {}, [], threading.Lock()

    def one_sync(self, clients=25, budget=10, broken=(), stop=None):
        found = Discovery(None, self.checkpoint, budget, 4)
        for n in range(1, clients + 1):
            found.add(component("client", n, f"c{n}"))

        def work(item, key):
            if stop == key:
                raise SourceError("slow down", 429)
            if key in broken:
                raise SourceError("gone", 404)
            with self.lock:
                self.asked.append(int(key))
            found.add(component("backupset", key, f"set {key}"))

        found.each("backup sets", "backupset", "client", work)
        return found, found.kinds["backupset"]

    def test_every_parent_is_asked_over_several_syncs_and_then_again(self):
        for expected_read in (10, 20, 25):
            found, record = self.one_sync()
            self.assertEqual((record["parents_read"], record["parents_total"], record["complete"]),
                             (expected_read, 25, False))
        self.assertEqual(sorted(self.asked), list(range(1, 26)))
        self.assertIn("gone_after_seconds", record)  # a whole turn: what was not seen in it may be marked gone
        self.asked = []
        self.one_sync()
        self.assertEqual(sorted(self.asked), list(range(1, 11)))

    def test_a_small_server_is_read_whole_every_time(self):
        found, record = self.one_sync(clients=8)
        self.assertEqual((len(self.asked), record["complete"], self.checkpoint), (8, True, {}))
        self.assertFalse(any(c.get("partial") for c in found.of("client")))

    def test_one_unreadable_object_is_counted_and_nothing_is_removed_for_that_turn(self):
        records = [self.one_sync(broken=("3",))[1] for _ in range(3)]
        self.assertEqual(len(self.asked), 24)
        self.assertFalse(records[0]["ok"])
        self.assertIn("1 of 10", records[0]["error"])
        self.assertNotIn("gone_after_seconds", records[2])

    def test_a_rate_limit_stops_the_step_and_the_same_objects_are_asked_again(self):
        self.one_sync()
        found, record = self.one_sync(stop="11")
        self.assertEqual(record["error_kind"], "rate_limited")
        self.assertEqual(self.checkpoint["backup sets"]["after"], "client:10")

    def test_those_not_asked_keep_what_was_read_before(self):
        found = Discovery(None, {}, 2, 1)
        for n in (1, 2, 3):
            found.add(component("subclient", n, f"s{n}"))
        found.each("content", None, "subclient", lambda item, key: None)
        self.assertEqual([bool(c.get("partial")) for c in found.of("subclient")], [False, False, True])


if __name__ == "__main__":
    unittest.main()
