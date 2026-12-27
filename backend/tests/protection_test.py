"""Rules, periods, figures, CSV import and exports. Run inside the web container:

    docker compose exec -T web python - < backend/tests/protection_test.py
"""

import io
import unittest
from datetime import date, datetime, timedelta, timezone

from openpyxl import load_workbook

from app import export, metrics, periods, rules
from app.inventory_sources import CsvSource

NOW = datetime(2026, 6, 15, 12, tzinfo=timezone.utc)
ago = lambda hours: NOW - timedelta(hours=hours)


def state(**kwargs):
    base = {"stale": False, "jobs": [{"state": "success"}], "points_collected": True, "latest": ago(2), "rpo_hours": 24}
    return rules.classify(NOW, **{**base, **kwargs})[0]


class Classification(unittest.TestCase):
    def test_states(self):
        self.assertEqual("healthy", state())
        self.assertEqual("rpo_breached", state(latest=ago(25)))
        self.assertEqual("at_risk", state(latest=ago(22)))
        self.assertEqual("at_risk", state(jobs=[{"state": "warning"}]))
        self.assertEqual("at_risk", state(jobs=[]))
        self.assertEqual("at_risk", state(malware="Infected"))
        self.assertEqual("backup_failed", state(jobs=[{"state": "failed"}]))
        self.assertEqual("no_recovery_point", state(latest=None))
        self.assertEqual("disabled", state(jobs=[{"state": "disabled"}]))

    def test_missing_or_old_information_is_never_healthy_or_unprotected(self):
        self.assertEqual("stale", state(stale=True))
        self.assertEqual("unknown", state(rpo_hours=None))
        self.assertEqual("unknown", state(points_collected=False, latest=None))
        self.assertIsNone(rules.classify(NOW, stale=True, jobs=[], points_collected=True, latest=None, rpo_hours=24)[2])

    def test_unprotected_needs_complete_coverage_and_no_namesake(self):
        self.assertEqual("unprotected", rules.inventory_only(candidates=False, coverage_complete=True)[0])
        self.assertEqual("unknown", rules.inventory_only(candidates=False, coverage_complete=False)[0])
        self.assertEqual("unknown", rules.inventory_only(candidates=True, coverage_complete=True)[0])

    def test_most_specific_objective_wins(self):
        asset = {"id": "a", "criticality": "high", "kind": "VM", "site_id": None}
        found = {("default", ""): "d", ("kind", "VM"): "k", ("criticality", "high"): "c"}
        self.assertEqual("c", rules.pick_objective(asset, found))
        self.assertEqual("x", rules.pick_objective(asset, {**found, ("asset", "a"): "x"}))
        self.assertIsNone(rules.pick_objective(asset, {}))

    def test_missed_intervals_and_ratio(self):
        points = [ago(100), ago(76), ago(2)]
        self.assertEqual(3, rules.missed(points, 24, ago(200), NOW))  # a 74 hour gap holds three
        self.assertEqual(0, rules.missed([], 24, ago(200), NOW))
        self.assertEqual(99.9, rules.ratio(9999, 10000))
        self.assertIsNone(rules.ratio(0, 0))


class Periods(unittest.TestCase):
    def test_day_across_daylight_saving(self):
        start, end = periods.bounds(date(2026, 3, 29), date(2026, 3, 29), "Europe/London")
        self.assertEqual(timedelta(hours=23), end - start)

    def test_previous_period(self):
        today = date(2026, 3, 4)
        self.assertEqual((date(2026, 2, 23), date(2026, 3, 1)), periods.previous("weekly", today))
        self.assertEqual((date(2026, 2, 1), date(2026, 2, 28)), periods.previous("monthly", today))
        self.assertEqual((date(2026, 2, 18), date(2026, 3, 3)), periods.previous(14, today))

    def test_next_run_keeps_local_hour(self):
        after = datetime(2026, 3, 28, 12, tzinfo=timezone.utc)
        self.assertEqual(datetime(2026, 3, 29, 6, tzinfo=timezone.utc),
                         periods.next_run(after, "daily", 7, 0, "Europe/London"))
        with self.assertRaises(ValueError):
            periods.zone("Mars/Base")


class Figures(unittest.TestCase):
    def test_summary_leaves_unknown_out_of_coverage(self):
        row = lambda s, point, met: {"state": s, "latest_point": point, "rpo_met": met, "linked_to": None,
                                     "criticality": "critical", "points_collected": True}
        found = metrics.summarize([row("healthy", NOW, True), row("unprotected", None, None),
                                   row("unknown", None, None), row("stale", NOW, None)])
        self.assertEqual((50.0, 100.0, 2), (found["coverage"], found["rpo_compliance"], found["unknown"]))

    def test_violations_are_clipped_to_the_period(self):
        violations = [{"started": ago(48), "ended": None}, {"started": ago(90), "ended": ago(80)}]
        self.assertEqual((1, 24 * 3600), metrics.violation_overlap(violations, ago(24), NOW))


class Files(unittest.TestCase):
    def test_csv_import(self):
        rows, problems = CsvSource().parse("Name,Site,Criticality\na,x,HIGH\na,x,\n,x,\nb,,urgent\n")
        self.assertEqual([("a", "high")], [(r["name"], r["criticality"]) for r in rows])
        self.assertEqual(3, len(problems))
        with self.assertRaises(ValueError):
            CsvSource().parse("host\nx")

    def test_exports_do_not_run_formulas(self):
        report = {"template": "t", "title": "T", "organization": "O", "period": "p", "generated": "g", "filters": {},
                  "summary": [{"label": "L", "value": "1", "definition": "d"}], "columns": ["A"],
                  "rows": [["=1+1"], ["<b>"]], "chart": [("06-01", 50.0)], "freshness": [], "notes": []}
        self.assertIn(b"'=1+1", export.to_csv(report))
        sheet = load_workbook(io.BytesIO(export.to_xlsx(report)))["Data"]
        self.assertEqual("'=1+1", sheet["A2"].value)
        self.assertTrue(export.to_pdf(report).startswith(b"%PDF"))


unittest.main(argv=["protection"], verbosity=1)
