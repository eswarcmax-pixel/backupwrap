import ipaddress
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "backend"))
from app.net import client_address  # noqa: E402

PROXY = [ipaddress.ip_network("10.0.0.0/24")]


class ClientAddress(unittest.TestCase):
    def test_header_from_a_stranger_is_ignored(self):
        self.assertEqual(client_address("203.0.113.9", "1.2.3.4", PROXY), "203.0.113.9")
        self.assertEqual(client_address("10.0.0.2", "1.2.3.4", []), "10.0.0.2")

    def test_only_what_our_proxy_added_is_believed(self):
        # the caller wrote 1.2.3.4 themselves; the proxy appended where the connection really came from
        self.assertEqual(client_address("10.0.0.2", "1.2.3.4, 198.51.100.7", PROXY), "198.51.100.7")
        self.assertEqual(client_address("10.0.0.2", "198.51.100.7, 10.0.0.3", PROXY), "198.51.100.7")

    def test_nonsense_and_absence(self):
        self.assertEqual(client_address("10.0.0.2", "not-an-address", PROXY), "10.0.0.2")
        self.assertEqual(client_address("10.0.0.2", "", PROXY), "10.0.0.2")
