import json
import time
import unittest

from tideline.agent import Context, ToolBox, answer_question, local_answer
from tideline.config import Config
from tideline.db import connect, init_db
from tideline.search import RunbookIndex, load_runbooks
from tideline.slack import Poster, handle_command, handle_event, sign, verify_signature
from tests.helpers import NOW, SECRET, make_app

INDEX = RunbookIndex(load_runbooks(Config().runbook_dir))


def ctx(**cfg):
    conn = connect(":memory:")
    init_db(conn)
    return Context(conn, INDEX, Config(**cfg), NOW)


class FakePoster(Poster):
    def __init__(self):
        super().__init__("token")
        self.sent = []

    def post(self, channel, thread_ts, text):
        self.sent.append((channel, thread_ts, text))
        return True


class SignatureTests(unittest.TestCase):
    def test_valid_and_invalid(self):
        ts, body = str(int(time.time())), b"a=b"
        self.assertTrue(verify_signature(SECRET, ts, body, sign(SECRET, ts, body)))
        self.assertFalse(verify_signature(SECRET, ts, body, sign("other", ts, body)))
        self.assertFalse(verify_signature(SECRET, ts, b"tampered", sign(SECRET, ts, body)))

    def test_stale_timestamp_and_missing_secret(self):
        old = str(int(time.time()) - 1000)
        self.assertFalse(verify_signature(SECRET, old, b"x", sign(SECRET, old, b"x")))
        self.assertFalse(verify_signature("", "1", b"x", "v0=abc"))
        self.assertFalse(verify_signature(SECRET, "notanumber", b"x", "v0=abc"))


class EventTests(unittest.TestCase):
    def event(self, text="Spark job failed with exit code 137", ts="1773576000.000100", **extra):
        return {"type": "event_callback", "event": {"type": "message", "channel": "C1", "user": "U1", "ts": ts, "text": text, **extra}}

    def test_message_is_stored_and_answered(self):
        c, p = ctx(), FakePoster()
        out = handle_event(self.event(), c, p)
        self.assertEqual(out["action"], "stored")
        self.assertEqual(len(p.sent), 1)
        self.assertIn("spark-job-failure-triage", p.sent[0][2])
        self.assertEqual(c.conn.execute("SELECT service FROM requests").fetchone()[0], "spark")

    def test_duplicate_delivery_is_ignored(self):
        c, p = ctx(), FakePoster()
        handle_event(self.event(), c, p)
        self.assertEqual(handle_event(self.event(), c, p)["action"], "duplicate")
        self.assertEqual(c.conn.execute("SELECT COUNT(*) FROM requests").fetchone()[0], 1)
        self.assertEqual(len(p.sent), 1)

    def test_bots_threads_and_edits_are_ignored(self):
        c, p = ctx(), FakePoster()
        for extra in ({"bot_id": "B1"}, {"thread_ts": "1.0"}, {"subtype": "message_changed"}):
            self.assertEqual(handle_event(self.event(**extra), c, p)["action"], "ignored")
        self.assertEqual(c.conn.execute("SELECT COUNT(*) FROM requests").fetchone()[0], 0)

    def test_channel_filter(self):
        c = ctx(slack_channels=("C9",))
        self.assertEqual(handle_event(self.event(), c, FakePoster())["action"], "ignored")

    def test_low_confidence_is_stored_but_not_answered(self):
        c, p = ctx(), FakePoster()
        out = handle_event(self.event(text="hello everyone", ts="1773576001.000100"), c, p)
        self.assertEqual((out["action"], out["replied"]), ("stored", False))
        self.assertEqual(p.sent, [])

    def test_no_bot_token_does_not_pretend_to_reply(self):
        self.assertFalse(Poster("").post("C1", "1.0", "hi"))

    def test_url_verification(self):
        self.assertEqual(handle_event({"type": "url_verification", "challenge": "abc"}, ctx(), FakePoster()), {"challenge": "abc"})


class CommandTests(unittest.TestCase):
    def test_status_all_and_one(self):
        c = ctx()
        self.assertIn("spark: green", handle_command("status", c)["text"])
        self.assertTrue(handle_command("status flink", c)["text"].startswith("flink: green"))
        self.assertIn("Unknown service", handle_command("status nope", c)["text"])

    def test_ask_and_help(self):
        c = ctx()
        self.assertIn("flink-checkpoint-failures", handle_command("ask flink checkpoint keeps failing", c)["text"])
        self.assertIn("Commands", handle_command("", c)["text"])
        self.assertIn("Commands", handle_command("ask", c)["text"])


class AgentTests(unittest.TestCase):
    def test_toolbox_rejects_unknown_tool_and_bad_args(self):
        box = ToolBox(ctx())
        self.assertIn("error", box.run("drop_tables", {}))
        self.assertIn("error", box.run("search_runbooks", {"wrong": 1}))

    def test_llm_loop_executes_tools_and_returns_text(self):
        c = ctx(anthropic_api_key="k")
        calls = []

        def fake(cfg, messages):
            calls.append(len(messages))
            if len(calls) == 1:
                return {"stop_reason": "tool_use", "content": [
                    {"type": "tool_use", "id": "t1", "name": "search_runbooks", "input": {"query": "flink checkpoint"}}]}
            result = json.loads(messages[-1]["content"][0]["content"])
            return {"stop_reason": "end_turn", "content": [{"type": "text", "text": "use " + result["results"][0]["id"]}]}

        res = answer_question("checkpoint failing", c, call=fake)
        self.assertEqual((res.mode, res.answer), ("llm", "use flink-checkpoint-failures"))
        self.assertEqual(res.tool_calls[0]["tool"], "search_runbooks")

    def test_llm_failure_falls_back_to_local(self):
        def boom(cfg, messages):
            raise ConnectionError("no network")
        res = answer_question("spark executors OOMKilled", ctx(anthropic_api_key="k"), call=boom)
        self.assertEqual(res.mode, "local-fallback")
        self.assertIn("spark-executor-oom", res.answer)

    def test_runaway_tool_loop_is_stopped(self):
        def forever(cfg, messages):
            return {"stop_reason": "tool_use", "content": [{"type": "tool_use", "id": "x", "name": "get_service_health", "input": {}}]}
        res = answer_question("anything", ctx(anthropic_api_key="k"), call=forever)
        self.assertEqual(res.mode, "local-fallback")

    def test_local_answer_without_service_still_works(self):
        self.assertIn("No matching runbook", local_answer("zzz qqq", ctx()).answer)


class SlackHttpTests(unittest.TestCase):
    def test_endpoint_rejects_bad_signature_and_accepts_good(self):
        app, _ = make_app()
        client = app.test_client()
        body = json.dumps({"type": "url_verification", "challenge": "xyz"}).encode()
        ts = str(int(time.time()))
        bad = client.post("/slack/events", data=body, headers={"X-Slack-Request-Timestamp": ts, "X-Slack-Signature": "v0=bad"})
        self.assertEqual(bad.status_code, 401)
        good = client.post("/slack/events", data=body, content_type="application/json",
                           headers={"X-Slack-Request-Timestamp": ts, "X-Slack-Signature": sign(SECRET, ts, body)})
        self.assertEqual(good.get_json(), {"challenge": "xyz"})

    def test_slash_command_over_http(self):
        app, _ = make_app()
        body = b"command=%2Ftideline&text=status+spark"
        ts = str(int(time.time()))
        r = app.test_client().post("/slack/commands", data=body, content_type="application/x-www-form-urlencoded",
                                   headers={"X-Slack-Request-Timestamp": ts, "X-Slack-Signature": sign(SECRET, ts, body)})
        self.assertIn("spark: green", r.get_json()["text"])


if __name__ == "__main__":
    unittest.main()
