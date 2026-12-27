import unittest

from backupwrap.common import SourceError, network_guard


class Outbound(unittest.TestCase):
    def refused(self, guard, address):
        with self.assertRaises(SourceError):
            guard(address)

    def test_nothing_is_allowed_until_networks_are_listed(self):
        for empty in ("", None, " , "):
            self.refused(network_guard(empty), "10.0.0.5")

    def test_only_listed_networks(self):
        guard = network_guard("10.20.0.0/16")
        guard("10.20.1.1")
        for address in ("10.21.0.1", "192.168.1.1", "8.8.8.8"):
            self.refused(guard, address)

    def test_this_machine_and_metadata_are_refused_even_when_listed(self):
        guard = network_guard("0.0.0.0/0,::/0", own=lambda: {"10.0.0.9"})
        for address in ("127.0.0.1", "::1", "::ffff:127.0.0.1", "169.254.169.254", "0.0.0.0", "224.0.0.1", "10.0.0.9"):
            self.refused(guard, address)


if __name__ == "__main__":
    unittest.main()
