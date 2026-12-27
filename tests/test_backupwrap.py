import base64
import json
import os
import socket
import ssl
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from backupwrap.commvault import Commvault
from backupwrap.common import Http, SourceError, describe_certificate
from backupwrap.core import Cache, check, collect, demo_sources, load_sources
from backupwrap.diagnostics import explain, network_kind
from backupwrap.veeam import Veeam
from backupwrap.veeam_infra import infrastructure

# The forecast has no dependencies, so it is tested here without the app's packages.
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend" / "app"))
from forecast import anomaly, forecast  # noqa: E402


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
        "subclient": {"clientName": "fs01", "subclientName": subclient, "clientId": 7,
                      "subclientId": {"default": 11, "logs": 12}.get(subclient, 99)},
    }}


class VeeamTests(unittest.TestCase):
    def test_login_pagination_and_states(self):
        first = [veeam_job(n) for n in range(200)]
        second = [veeam_job(200, "Running", "Failed"), veeam_job(201, "Disabled"),
                  veeam_job(202, result="None")]
        http = FakeHttp({"access_token": "t"}, {"data": first}, {"data": second}, {"data": []})
        jobs = Veeam(http, "u", "p").jobs()
        self.assertEqual(len(jobs), 203)
        self.assertEqual([j.state for j in jobs[-3:]], ["running", "disabled", "idle"])
        self.assertEqual(http.calls[2][2]["query"]["skip"], 200)
        self.assertEqual(http.calls[1][2]["headers"]["Authorization"], "Bearer t")

    def test_unexpected_response_is_an_error(self):
        with self.assertRaises(SourceError):
            Veeam(FakeHttp({"access_token": "t"}, {}), "u", "p").jobs()


class UnvalidatedOperationTests(unittest.TestCase):
    """Operations no real server has been validated for are neither offered nor sent to anything but a simulator."""

    def sources(self, simulator):
        http = FakeHttp()
        http.simulator = simulator
        return (Veeam(http, allow_actions=True, allow_configuration=True),
                Commvault(http, "u", "p", allow_actions=True)), http

    def test_a_real_server_is_not_offered_them(self):
        (veeam, commvault), http = self.sources(False)
        self.assertEqual(veeam.actions_for("success", "Backup"), ["start", "disable"])
        self.assertEqual(commvault._actions("Backup", "running", "1"), ["stop"])
        self.assertEqual(commvault._actions("Backup", "success", "1"), ["start"])
        job = type("Job", (), {"id": "j", "run_id": "9", "ref": "1"})()
        for source, action in ((veeam, "full"), (veeam, "clone"), (commvault, "full"), (commvault, "suspend"),
                               (commvault, "resume")):
            with self.assertRaises(SourceError):
                source.act(job, action)
        self.assertEqual(http.calls, [])
        self.assertEqual(veeam.capabilities()["clone"]["status"], "unverified")

    def test_a_simulator_is(self):
        (veeam, commvault), _ = self.sources(True)
        self.assertEqual(veeam.actions_for("success", "Backup"), ["start", "disable", "full", "clone"])
        self.assertEqual(commvault._actions("Backup", "running", "1"), ["stop", "suspend"])
        self.assertEqual(commvault._actions("Backup", "running", "1", paused=True), ["stop", "resume"])

    def test_configuration_changes_need_their_own_permission(self):
        _, http = self.sources(True)
        self.assertNotIn("clone", Veeam(http, allow_actions=True).actions_for("success", "Backup"))


class CommvaultTests(unittest.TestCase):
    def test_latest_run_per_subclient(self):
        http = FakeHttp({"token": "QSDK x"}, {"totalRecordsWithoutPaging": 3, "jobs": [
            cv_job(1, 100, "Failed"),
            cv_job(2, 200, "Completed"),
            cv_job(3, 150, "Completed w/ one or more errors", "logs"),
        ]})
        jobs = Commvault(http, "u", "pw").jobs()
        self.assertEqual({j.id: (j.state, j.run_id) for j in jobs},
                         {"cv:11:Backup": ("success", "2"), "cv:12:Backup": ("warning", "3")})
        self.assertEqual([r["run_id"] for r in jobs[0].runs], ["2", "1"])
        self.assertEqual(jobs[0].workload, {"id": "7", "name": "fs01"})
        sent = http.calls[0][2]["json_body"]["password"]
        self.assertEqual(base64.b64decode(sent), b"pw")

    def test_discovery_reads_each_list_and_reports_a_broken_one(self):
        http = FakeHttp(
            {"token": "QSDK x"}, {"totalRecordsWithoutPaging": 1, "jobs": [cv_job(1, 100, "Completed")]},
            {"clientProperties": [{"client": {"clientEntity": {"clientId": 7, "clientName": "fs01", "hostName": "h"}}}]},
            {"groups": [{"Id": 2, "name": "Files"}]},
            {"mediaAgentList": [{"mediaAgent": {"mediaAgentId": 1, "mediaAgentName": "ma01"}, "status": 1}]},
            {"unexpected": []},
            {"policies": [{"storagePolicyId": 9, "storagePolicyName": "Gold"}]},
            {"plans": [{"plan": {"planId": 3, "planName": "Server plan"}}]},
            {"commcell": {"commCellName": "Cell", "commCellId": 2}, "hostName": "cs"},
            {"clientProperties": [{"client": {"osInfo": {"OsDisplayInfo": {"OSName": "Linux"}}}}]},
            {"agentProperties": [{"idaEntity": {"applicationId": 33, "appName": "File System"}}]},
            {"clientGroupDetail": {"associatedClients": [{"clientName": "FS01"}]}})
        found = Commvault(http, "u", "pw").inventory()
        self.assertEqual({c["id"]: c["name"] for c in found["components"]},
                         {"client:7": "fs01", "clientgroup:2": "Files", "mediaagent:1": "ma01",
                          "storagepolicy:9": "Gold", "plan:3": "Server plan", "commserve:commserve": "Cell",
                          "ida:7-33": "File System on fs01"})
        by_id = {c["id"]: c for c in found["components"]}
        self.assertEqual(by_id["client:7"]["meta"]["os"], "Linux")
        self.assertEqual(by_id["clientgroup:2"]["links"], [{"to": "client:7", "kind": "has member"}])
        self.assertEqual(by_id["ida:7-33"]["links"], [{"to": "client:7", "kind": "installed on"}])
        self.assertEqual([p["part"] for p in found["problems"]], ["libraries"])
        self.assertFalse(next(c for c in found["categories"] if c["type"] == "library")["complete"])
        self.assertEqual([c[:2] for c in http.calls[2:8]],
                         [("GET", "/Client"), ("GET", "/ClientGroup"), ("GET", "/V2/MediaAgents"), ("GET", "/Library"),
                          ("GET", "/StoragePolicy"), ("GET", "/V2/Plan")])
        self.assertEqual(found["protection"]["assets"][0]["jobs"], ["cv:11:Backup"])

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
        failed = report["sources"]["commvault"]
        self.assertEqual((failed["ok"], failed["error"], failed["error_kind"]), (False, "boom", "error"))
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


class TokenTests(unittest.TestCase):
    def test_token_is_reused_and_renewed_after_a_401(self):
        http = FakeHttp({"access_token": "a"}, {"data": []}, {"data": []})
        source = Veeam(http, "u", "p", api_version="1.3-rev3")
        source._call("GET", "/x")
        source._call("GET", "/y")
        self.assertEqual([c[1] for c in http.calls], ["/api/oauth2/token", "/x", "/y"])

        class Expired(FakeHttp):
            def request(self, method, path, **kwargs):
                reply = super().request(method, path, **kwargs)
                if isinstance(reply, Exception):
                    raise reply
                return reply

        http = Expired({"access_token": "a"}, SourceError("no", 401), {"access_token": "b"}, {"data": 1})
        self.assertEqual(Veeam(http, "u", "p")._call("GET", "/x"), {"data": 1})
        self.assertEqual(http.calls[-1][2]["headers"]["Authorization"], "Bearer b")

    def test_older_api_revision_is_used_when_the_newest_is_refused(self):
        class Picky(FakeHttp):
            def request(self, method, path, **kwargs):
                self.calls.append((method, path, kwargs))
                if kwargs["headers"]["x-api-version"] != "1.3-rev1":
                    raise SourceError("bad version", 400)
                return {"access_token": "t"}

        source = Veeam(Picky(), "u", "p")
        source._login()
        self.assertEqual(source.api_version, "1.3-rev1")

    def test_registered_application_sends_no_password_grant(self):
        http = FakeHttp({"access_token": "t"})
        Veeam(http, password="s:ecret", client_id="app", api_version="1.3-rev3")._login()
        kwargs = http.calls[0][2]
        self.assertEqual(kwargs["form"], {"grant_type": "client_credentials"})
        self.assertEqual(base64.b64decode(kwargs["headers"]["Authorization"][6:]), b"app:s%3Aecret")

    def test_read_only_connection_refuses_changes(self):
        http = Http("https://127.0.0.1:1", timeout=2, read_only=True)
        with self.assertRaisesRegex(SourceError, "read-only"):
            http.request("POST", "/api/v1/jobs/1/start")

    def test_error_kinds(self):
        self.assertEqual([SourceError("x", code).kind for code in (401, 403, 404, 429, 500, None)],
                         ["auth", "permission", "unsupported", "rate_limited", "server_unavailable", "error"])
        with self.assertRaises(SourceError) as caught:
            Http("https://127.0.0.1:1", timeout=2).request("GET", "/x")
        self.assertIn(caught.exception.kind, ("port", "unreachable"))  # refused, or timed out by a firewall

    def test_network_failure_categories(self):
        expired = ssl.SSLCertVerificationError()
        expired.verify_code = 10
        self.assertEqual([network_kind(e) for e in (socket.gaierror(), ConnectionRefusedError(), TimeoutError(),
                                                    ssl.SSLError(), expired)],
                         ["dns", "port", "unreachable", "tls", "tls_expired"])
        self.assertEqual(explain("something new"), explain("error"))
        self.assertIsNone(describe_certificate({}))
        found = describe_certificate({"subject": ((("commonName", "veeam01"),),), "notAfter": "Jan  2 00:00:00 2031 GMT",
                                      "issuer": ((("organizationName", "Corp CA"),),)})
        self.assertEqual((found["subject"], found["issuer"], found["expires"][:10]), ("veeam01", "Corp CA", "2031-01-02"))


class InfrastructureTests(unittest.TestCase):
    """Response samples in the shape of Veeam's documentation."""

    def source(self, fail=None):
        repo = lambda key, total, free, **more: {"id": key, "name": key, "type": "LinuxLocal", "hostId": "h1",
                                                 "capacityGB": total, "freeGB": free, "isOnline": True, **more}
        replies = {
            "managedServers": [{"id": "h1", "name": "host", "type": "LinuxHost", "status": "Available"}],
            "proxies/states": [{"id": "p1", "name": "proxy", "hostId": "h1", "isOnline": False}],
            "repositories/states": [repo("alone", 100.5, 10), repo("e1", 50, 20), repo("e2", 50, 30),
                                    repo("s3", 0, 0)],
            "excludeExtents": [repo("alone", 100.5, 10), repo("s3", 0, 0)],
            "sobrIdFilter": [repo("e1", 50, 20), repo("e2", 50, 30)],
            "scaleOutRepositories": [{"id": "sobr", "name": "SOBR"}],
            "protectionGroups": [{"id": "g1", "name": "group", "type": "IndividualComputers"}],
            "mountServers": [{"id": "h1", "type": "Linux", "isDefault": True}],
            "wanAccelerators": [{"id": "w1", "name": "wan", "server": {"hostId": "h1"},
                                 "cache": {"cacheSize": 100, "cacheSizeUnit": "GB"}}],
            "/api/v1/replicas": [{"id": "r1", "name": "vm_replica", "state": "Ready", "jobId": "j1"}],
            "/api/v1/malwareDetection/events": [{"id": "m1", "typeDisplayName": "Encrypted data", "severity": "Infected",
                                                 "state": "Created", "machine": {"displayName": "files01"}}],
            "/api/v1/license": {"status": "Valid", "edition": "Enterprise"},
        }

        class Source:
            def _call(self, method, path, query=None):
                assert method == "GET"
                key = next((k for k in ("sobrIdFilter", "excludeExtents") if k in (query or {})), None)
                key = key or path.split("backupInfrastructure/")[-1].split("/agents/")[-1]
                if path == "/api/v1/license":
                    if "license" == fail:
                        raise SourceError("refused", 403)
                    return replies[path]
                if key == fail:
                    raise SourceError("refused", 403)
                return {"data": replies[key]}

        return Source()

    def test_components_capacity_and_links(self):
        found = infrastructure(self.source())
        parts = {c["id"]: c for c in found["components"]}
        self.assertEqual(found["problems"], [])
        self.assertEqual(parts["server:h1"]["status"], "online")
        self.assertEqual(parts["proxy:p1"]["status"], "offline")
        self.assertEqual(parts["repository:alone"]["capacity"]["total_bytes"], int(100.5 * 1024 ** 3))
        self.assertIsNone(parts["repository:s3"]["capacity"])  # zero means unknown, not full
        self.assertIn({"to": "scaleout:sobr", "kind": "extent of"}, parts["repository:e1"]["links"])
        self.assertTrue(parts["repository:e1"]["meta"]["extent"])
        self.assertFalse(parts["repository:alone"]["meta"].get("extent"))
        self.assertEqual(parts["scaleout:sobr"]["capacity"]["total_bytes"], 100 * 1024 ** 3)

    def test_one_refused_part_does_not_lose_the_rest(self):
        found = infrastructure(self.source(fail="proxies/states"))
        self.assertEqual([(p["part"], p["kind"]) for p in found["problems"]], [("proxies", "permission")])
        self.assertIn("repository:alone", {c["id"] for c in found["components"]})
        records = {c["type"]: c["ok"] for c in found["categories"]}
        self.assertEqual((records["proxy"], records["repository"], len(records)), (False, True, 10))

    def test_further_resource_types(self):
        parts = {c["id"]: c for c in infrastructure(self.source())["components"]}
        self.assertEqual(parts["mountserver:h1"]["name"], "host")  # named after the managed server with its id
        self.assertEqual(parts["mountserver:h1"]["links"], [{"to": "server:h1", "kind": "runs on", "via": "mount servers"}])
        self.assertEqual(parts["wanaccelerator:w1"]["meta"]["cacheSize"], "100 GB")
        self.assertEqual(parts["replica:r1"]["meta"]["job"], "j1")
        self.assertEqual(parts["malwareevent:m1"]["status"], "degraded")
        self.assertEqual(parts["license:installed"]["status"], "online")


class ForecastTests(unittest.TestCase):
    def series(self, values):
        start = datetime(2026, 1, 1, tzinfo=timezone.utc)
        return [(start + timedelta(days=i), v) for i, v in enumerate(values)]

    def test_no_estimate_from_too_little_data(self):
        result = forecast(self.series([1, 2, 3]), 100)
        self.assertEqual((result["status"], result["days_to_full"]), ("insufficient", None))
        same_day = [(datetime(2026, 1, 1, h, tzinfo=timezone.utc), h) for h in range(20)]
        self.assertEqual(forecast(same_day, 100)["observations"], 1)

    def test_steady_growth(self):
        result = forecast(self.series([100 + 10 * i for i in range(10)]), 1000)
        self.assertEqual((result["status"], result["bytes_per_day"], result["days_to_full"]), ("ok", 10, 81))
        self.assertEqual(result["confidence"], "low")  # nine days is not enough to be sure
        self.assertEqual(forecast(self.series([100 + 10 * i for i in range(40)]), 1000)["confidence"], "high")

    def test_flat_or_irregular_usage_gives_no_date(self):
        self.assertEqual(forecast(self.series([500] * 10), 1000)["status"], "not_growing")
        self.assertEqual(forecast(self.series([100, 900] * 5), 1000)["status"], "irregular")

    def test_anomaly(self):
        steady = [1000 + i for i in range(10)]
        self.assertIsNone(anomaly(self.series(steady), 10000))
        self.assertEqual(anomaly(self.series(steady + [2000]), 10000)["bytes"], 991)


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
        http = FakeHttp({"access_token": "t"}, {"data": [veeam_job(1)]}, {"data": []})
        self.assertEqual(Veeam(http, "u", "p").jobs()[0].actions, [])

    def test_commvault_reply_must_confirm(self):
        job = demo_sources()[1].jobs()[1]
        run = lambda reply: Commvault(FakeHttp({"token": "x"}, reply), "u", "p").act(job, "stop")
        self.assertIn("accepted", run({"errors": [{"errList": [{"errorCode": 0}]}]})[0])
        for bad in ({}, {"errorCode": 5}):
            with self.assertRaises(SourceError):
                run(bad)

    def test_commvault_never_acts_on_restores(self):
        source = Commvault(None, "u", "p", allow_actions=True, unverified=True)
        self.assertEqual(source._actions("Restore", "running", "1"), [])
        self.assertEqual(source._actions("Backup", "failed", "1"), ["retry", "start"])

    def test_a_real_commserve_is_never_offered_unconfirmed_operations(self):
        real = type("Http", (), {"simulator": False})()
        source = Commvault(real, "u", "p", allow_actions=True)
        self.assertEqual(source._actions("Backup", "failed", "1"), ["start"])
        self.assertEqual(source._actions("Backup", "running", "1"), ["stop"])

    def test_read_only_http_refuses_changes_before_sending(self):
        http = Http("https://backup.example", read_only=True)
        for method, path in (("POST", "/api/v1/jobs/1/stop"), ("DELETE", "/api/v1/jobs/1"), ("PUT", "/Job/1")):
            with self.assertRaisesRegex(SourceError, "read-only"):
                http.request(method, path)

    def test_unavailable_action_is_refused(self):
        with self.assertRaisesRegex(SourceError, "not available"):
            Cache(demo_sources()).act("veeam", "demo-veeam-0", "stop")


if __name__ == "__main__":
    unittest.main()
