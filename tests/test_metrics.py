import unittest
from datetime import timedelta

from tideline.db import connect, init_db, insert_request, iso
from tideline.metrics import percentile, service_health, summary
from tests.helpers import NOW


class Dummy:
    service, category, severity, confidence, runbooks = "spark", "failure", "sev3", 0.9, []


class MetricsTests(unittest.TestCase):
    def setUp(self):
        self.conn = connect(":memory:")
        init_db(self.conn)

    def add(self, minutes_ago, first_min=None, resolved_h=None, status="open", sev="sev3", svc="spark"):
        t = Dummy()
        t.severity, t.service = sev, svc
        created = NOW - timedelta(minutes=minutes_ago)
        insert_request(self.conn, text="x", created_at=created, triage=t, status=status,
                       first_response_at=created + timedelta(minutes=first_min) if first_min is not None else None,
                       resolved_at=created + timedelta(hours=resolved_h) if resolved_h is not None else None)

    def test_percentile(self):
        self.assertEqual(percentile([10, 20, 30, 40], 50), 25)
        self.assertEqual(percentile([5], 90), 5)
        self.assertIsNone(percentile([], 50))

    def test_summary_values(self):
        self.add(1000, first_min=10, resolved_h=2, status="resolved")
        self.add(900, first_min=30, status="in_progress")
        self.add(800, first_min=300)                       # misses the 240 minute sev3 SLA
        self.add(700)                                      # unanswered
        m = summary(self.conn, NOW, 30)
        self.assertEqual((m["total"], m["open"], m["resolved"], m["unanswered"]), (4, 3, 1, 1))
        self.assertEqual(m["first_response_p50_min"], 30)
        self.assertEqual(m["resolution_p50_hours"], 2)
        self.assertAlmostEqual(m["sla_met_pct"], 200 / 3)

    def test_period_excludes_old_requests(self):
        self.add(60 * 24 * 40)
        self.assertEqual(summary(self.conn, NOW, 30)["total"], 0)

    def test_empty_database_gives_none_not_crash(self):
        m = summary(self.conn, NOW, 7)
        self.assertEqual(m["total"], 0)
        self.assertIsNone(m["first_response_p50_min"])
        self.assertIsNone(m["sla_met_pct"])

    def test_health_levels(self):
        self.conn.execute("INSERT INTO incidents (service, severity, title, started_at) VALUES ('flink','sev2','x',?)", (iso(NOW),))
        self.conn.execute("INSERT INTO incidents (service, severity, title, started_at) VALUES ('trino','sev3','x',?)", (iso(NOW),))
        for _ in range(5):
            self.add(600, svc="druid")                     # five unanswered requests older than 4 hours
        h = service_health(self.conn, NOW)
        self.assertEqual((h["flink"]["status"], h["trino"]["status"], h["druid"]["status"], h["spark"]["status"]),
                         ("red", "amber", "amber", "green"))


if __name__ == "__main__":
    unittest.main()


class HardHeldoutTests(unittest.TestCase):
    def test_hard_set_loads_and_errors_are_reported(self):
        from pathlib import Path
        from tideline.evaluate import errors, load_heldout
        from tideline.search import RunbookIndex, load_runbooks
        root = Path(__file__).resolve().parents[1]
        rows = load_heldout(root / "tests/data/heldout_hard.csv")
        self.assertEqual(len(rows), 24)
        errs = errors(rows, RunbookIndex(load_runbooks(root / "runbooks")))
        self.assertTrue(all(field in ("service", "category", "severity") for _, field, _, _ in errs))
