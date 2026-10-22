import unittest
from pathlib import Path

from tideline.config import Config
from tideline.evaluate import load_heldout, score
from tideline.search import BM25, RunbookIndex, load_runbooks, tokenize
from tideline.triage import triage

INDEX = RunbookIndex(load_runbooks(Config().runbook_dir))
HELDOUT = Path(__file__).parent / "data" / "heldout.csv"


class SearchTests(unittest.TestCase):
    def test_tokenize_drops_stopwords_and_lowercases(self):
        self.assertEqual(tokenize("The Spark job IS failing"), ["spark", "job", "failing"])

    def test_bm25_ranks_matching_doc_first(self):
        bm = BM25(["spark executor memory", "airflow dag scheduler", "trino query"])
        self.assertEqual(bm.top("dag scheduler stuck", 1)[0][0], 1)

    def test_bm25_no_overlap_returns_nothing(self):
        self.assertEqual(BM25(["spark executor"]).top("zzz", 3), [])

    def test_all_runbooks_load_with_metadata(self):
        self.assertGreaterEqual(len(INDEX.runbooks), 15)
        self.assertTrue(all(r.title and r.service and r.category for r in INDEX.runbooks))

    def test_search_finds_flink_checkpoint_runbook(self):
        self.assertEqual(INDEX.search("flink checkpoint expired", 1)[0].id, "flink-checkpoint-failures")


class TriageTests(unittest.TestCase):
    def test_empty_text_is_unknown(self):
        r = triage("", INDEX)
        self.assertEqual((r.service, r.category, r.confidence), ("unknown", "other", 0.0))

    def test_severity_rules(self):
        self.assertEqual(triage("outage: all airflow dags failed", INDEX).severity, "sev1")
        self.assertEqual(triage("urgent spark job failed in production", INDEX).severity, "sev2")
        self.assertEqual(triage("how do I tune spark partitions? urgent", INDEX).severity, "sev3")

    def test_service_and_category(self):
        r = triage("403 forbidden from the trino coordinator", INDEX)
        self.assertEqual((r.service, r.category), ("trino", "access"))

    def test_heldout_regression_floor(self):
        # Floors sit below the numbers recorded in docs/evaluation.md so small rule edits do not break CI
        # but a real regression does.
        m = score(load_heldout(HELDOUT), INDEX)
        self.assertGreaterEqual(m["service"], 0.9)
        self.assertGreaterEqual(m["category"], 0.85)


if __name__ == "__main__":
    unittest.main()
