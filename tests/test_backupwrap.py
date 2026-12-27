import base64
import json
import os
import tempfile
import unittest

from backupwrap.commvault import Commvault
from backupwrap.common import Http, SourceError
from backupwrap.core import Cache, check, collect, demo_sources, load_sources
from backupwrap.veeam import Veeam


class FakeHttp:
    def __init__(self, *replies):
        self.replies = list(replies)
        self.calls = []

    def request(self, method, path, **kwargs):
        self.calls.append((method, path, kwargs))
        return self.replies.pop(0)


def veeam_job(n, status="Inactive", result="Success"):
    return {"id": str(n), "name": f"job{n}", "status": status, "lastResult": result}


def cv_job(job_id, start, status, subclient="default"):
    return {"jobSummary": {
        "jobId": job_id, "jobStartTime": start, "status": status, "jobType": "Backup",
        "subclient": {"clientName": "fs01", "subclientName": subclient},
    }}


class VeeamTests(unittest.TestCase):
    def test_login_pagination_and_states(self):
        first = [veeam_job(n) for n in range(200)]
        second = [veeam_job(200, "Running", "Failed"), veeam_job(201, "Disabled"),
                  veeam_job(202, result="None")]
        http = FakeHttp({"access_token": "t"}, {"data": first}, {"data": second})
        jobs = Veeam(http, "u", "p").jobs()
        self.assertEqual(len(jobs), 203)
        self.assertEqual([j.state for j in jobs[-3:]], ["running", "disabled", "idle"])
        self.assertEqual(http.calls[2][2]["query"]["skip"], 200)
        self.assertEqual(http.calls[1][2]["headers"]["Authorization"], "Bearer t")

    def test_unexpected_response_is_an_error(self):
        with self.assertRaises(SourceError):
            Veeam(FakeHttp({"access_token": "t"}, {}), "u", "p").jobs()


class CommvaultTests(unittest.TestCase):
    def test_latest_run_per_subclient(self):
        http = FakeHttp({"token": "QSDK x"}, {"totalRecordsWithoutPaging": 3, "jobs": [
            cv_job(1, 100, "Failed"),
            cv_job(2, 200, "Completed"),
            cv_job(3, 150, "Completed w/ one or more errors", "logs"),
        ]})
        jobs = Commvault(http, "u", "pw").jobs()
        self.assertEqual({j.id: j.state for j in jobs}, {"2": "success", "3": "warning"})
        sent = http.calls[0][2]["json_body"]["password"]
        self.assertEqual(base64.b64decode(sent), b"pw")

    def test_failed_login(self):
        with self.assertRaises(SourceError):
            Commvault(FakeHttp({}), "u", "p").jobs()


class CoreTests(unittest.TestCase):
    def test_one_broken_source_does_not_hide_the_other(self):
        class Broken:
            name = "commvault"

            def jobs(self):
                raise SourceError("boom")

        report = collect([demo_sources()[0], Broken()])
        self.assertEqual(report["sources"]["commvault"], {"ok": False, "error": "boom"})
        self.assertEqual(len(report["jobs"]), 4)
        self.assertEqual(report["jobs"][0]["state"], "failed")

    def test_config_needs_password_variable_and_https(self):
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "c.json")
            entry = {"url": "http://x", "username": "u", "password_env": "PW"}
            with open(path, "w") as handle:
                json.dump({"veeam": entry}, handle)
            with self.assertRaisesRegex(SourceError, "PW is not set"):
                load_sources(path, {})
            with self.assertRaisesRegex(SourceError, "https"):
                load_sources(path, {"PW": "secret"})

    def test_unreachable_server(self):
        with self.assertRaises(SourceError):
            Http("https://127.0.0.1:1", timeout=2).request("GET", "/x")


class CheckTests(unittest.TestCase):
    def test_report_has_no_job_names(self):
        lines, passed = check(demo_sources())
        text = "\n".join(lines)
        self.assertTrue(passed)
        self.assertIn("veeam: OK - signed in and read 4 jobs", text)
        self.assertNotIn("SQL", text)


class ActionTests(unittest.TestCase):
    def test_veeam_requests(self):
        http = FakeHttp({"access_token": "t"}, {})
        job = demo_sources()[0].jobs()[1]
        job.id = "a/b"
        Veeam(http, "u", "p").act(job, "stop")
        method, path, kwargs = http.calls[1]
        self.assertEqual((method, path), ("POST", "/api/v1/jobs/a%2Fb/stop"))
        self.assertEqual(kwargs["json_body"], {"gracefulStop": True})

    def test_actions_are_off_by_default(self):
        http = FakeHttp({"access_token": "t"}, {"data": [veeam_job(1)]})
        self.assertEqual(Veeam(http, "u", "p").jobs()[0].actions, [])

    def test_commvault_reply_must_confirm(self):
        job = demo_sources()[1].jobs()[1]
        run = lambda reply: Commvault(FakeHttp({"token": "x"}, reply), "u", "p").act(job, "stop")
        self.assertIn("accepted", run({"errors": [{"errList": [{"errorCode": 0}]}]}))
        for bad in ({}, {"errorCode": 5}):
            with self.assertRaises(SourceError):
                run(bad)

    def test_commvault_never_acts_on_restores(self):
        source = Commvault(None, "u", "p", allow_actions=True)
        self.assertEqual(source._actions("Restore", "running", "1"), [])
        self.assertEqual(source._actions("Backup", "failed", "1"), ["retry", "start"])

    def test_unavailable_action_is_refused(self):
        with self.assertRaisesRegex(SourceError, "not available"):
            Cache(demo_sources()).act("veeam", "demo-veeam-0", "stop")


if __name__ == "__main__":
    unittest.main()
