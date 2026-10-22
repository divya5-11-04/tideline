import unittest

from tideline.datagen import seed_database
from tideline.db import connect
from tideline.triage import triage
from tests.helpers import NOW, make_app


class ApiTests(unittest.TestCase):
    def setUp(self):
        self.app, self.path = make_app()
        self.client = self.app.test_client()

    def test_create_validates_input(self):
        for payload in (None, [], {}, {"text": "  "}, {"text": 5}, {"text": "x" * 4001}, {"text": "ok", "author": 7}):
            r = self.client.post("/api/requests", json=payload) if payload is not None else self.client.post("/api/requests", data="{bad")
            self.assertEqual(r.status_code, 400, payload)

    def test_create_triages_and_persists(self):
        r = self.client.post("/api/requests", json={"text": "airflow dag failed, traceback in the task log", "author": "dee"})
        self.assertEqual(r.status_code, 201)
        self.assertEqual(r.get_json()["triage"]["service"], "airflow")
        got = self.client.get(f"/api/requests/{r.get_json()['id']}").get_json()
        self.assertEqual((got["author"], got["status"]), ("dee", "open"))
        self.assertEqual(self.client.get("/api/requests/999").status_code, 404)

    def test_status_transitions_set_timestamps(self):
        rid = self.client.post("/api/requests", json={"text": "spark job failed"}).get_json()["id"]
        r = self.client.patch(f"/api/requests/{rid}", json={"status": "in_progress"}).get_json()
        self.assertIsNotNone(r["first_response_at"])
        self.assertIsNone(r["resolved_at"])
        r = self.client.patch(f"/api/requests/{rid}", json={"status": "resolved"}).get_json()
        self.assertIsNotNone(r["resolved_at"])
        self.assertEqual(self.client.patch(f"/api/requests/{rid}", json={"status": "bogus"}).status_code, 400)

    def test_token_protects_writes(self):
        app, _ = make_app(api_token="s3cret")
        c = app.test_client()
        self.assertEqual(c.post("/api/requests", json={"text": "spark failed"}).status_code, 401)
        ok = c.post("/api/requests", json={"text": "spark failed"}, headers={"Authorization": "Bearer s3cret"})
        self.assertEqual(ok.status_code, 201)

    def test_empty_database_pages_render(self):
        for url in ("/", "/requests", "/metrics", "/healthz", "/api/metrics"):
            self.assertEqual(self.client.get(url).status_code, 200, url)
        self.assertEqual(self.client.get("/api/metrics?days=0").status_code, 400)
        self.assertEqual(self.client.get("/requests/42").status_code, 404)

    def test_ask_endpoint(self):
        r = self.client.post("/api/ask", json={"question": "trino query exceeded per node memory"}).get_json()
        self.assertEqual(r["mode"], "local")
        self.assertIn("trino-query-memory-limit", r["answer"])
        self.assertEqual(self.client.post("/api/ask", json={}).status_code, 400)


class SeededPageTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app, cls.path = make_app()
        conn = connect(cls.path)
        from tideline.config import Config
        from tideline.search import RunbookIndex, load_runbooks
        index = RunbookIndex(load_runbooks(Config().runbook_dir))
        seed_database(conn, lambda t: triage(t, index), count=120, days=30, end=NOW, seed=3, incidents=8)
        conn.close()
        cls.client = cls.app.test_client()

    def test_dashboard_has_charts_and_health(self):
        html = self.client.get("/").get_data(as_text=True)
        self.assertIn("<svg", html)
        self.assertIn("Service health", html)

    def test_pagination_and_filters(self):
        page1 = self.client.get("/requests").get_data(as_text=True)
        self.assertIn("page 1 of 5", page1)
        spark = self.client.get("/requests?service=spark&status=resolved").get_data(as_text=True)
        self.assertNotIn("<td>flink</td>", spark)
        self.assertIn("No requests match", self.client.get("/requests?q=zzzznotfound").get_data(as_text=True))

    def test_filter_value_is_not_injectable(self):
        self.assertEqual(self.client.get("/requests?service=spark'%20OR%201=1--").status_code, 200)

    def test_prometheus_output(self):
        text = self.client.get("/metrics").get_data(as_text=True)
        self.assertIn('tideline_service_health{service="spark"}', text)
        total = self.client.get("/api/metrics").get_json()["total"]
        self.assertIn(f"tideline_requests_total {total}", text)


if __name__ == "__main__":
    unittest.main()
