import json
import os
import sys
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import reddit_debate as rd


def make_thread(**overrides):
    values = {
        "subreddit": "r/test",
        "post_id": "p1",
        "title": "A title",
        "author": "op",
        "selftext": "Post body",
        "url": "https://reddit.com/r/test/comments/p1/x/",
    }
    values.update(overrides)
    return rd.Thread(**values)


class UrlTests(unittest.TestCase):
    def test_post_url(self):
        self.assertEqual(
            rd.parse_target("https://www.reddit.com/r/Python/comments/abc123/some_slug/"),
            ("abc123", None),
        )

    def test_comment_url(self):
        self.assertEqual(
            rd.parse_target(
                "https://old.reddit.com/r/Python/comments/abc123/some_slug/def456/?context=3"
            ),
            ("abc123", "def456"),
        )

    def test_url_without_subreddit(self):
        self.assertEqual(rd.parse_target("https://reddit.com/comments/abc123"), ("abc123", None))

    def test_not_reddit(self):
        with self.assertRaises(ValueError):
            rd.parse_target("https://example.com/r/foo/comments/abc123")


class CleanReplyTests(unittest.TestCase):
    def test_strips_thinking(self):
        self.assertEqual(rd.clean_reply("<think>hmm</think>Real reply."), "Real reply.")

    def test_strips_preface(self):
        self.assertEqual(rd.clean_reply("Here's a reply:\n\nReal reply."), "Real reply.")

    def test_strips_wrapping_quotes(self):
        self.assertEqual(rd.clean_reply('"Real reply."'), "Real reply.")


class PromptTests(unittest.TestCase):
    def test_comment_prompt_has_target_and_brief(self):
        thread = make_thread(
            comment_id="c1",
            comment_author="alice",
            comment_body="The study clearly shows X.",
            comment_score=12,
            comment_age="2h ago",
            ancestors=[{"author": "bob", "body": "Parent claim", "age": "3h ago"}],
            rules=[{"name": "No bots", "text": "No automated accounts."}],
        )
        messages = rd.build_messages(thread, rd.Config(username="bot"), "push back")
        user = messages[1]["content"]

        self.assertEqual(messages[0]["role"], "system")
        self.assertIn("u/bot", messages[0]["content"])
        self.assertIn("TARGET COMMENT by u/alice", user)
        self.assertIn("The study clearly shows X.", user)
        self.assertIn("Parent claim", user)
        self.assertIn("No bots", user)
        self.assertIn("push back", user)

    def test_post_prompt(self):
        messages = rd.build_messages(make_thread(), rd.Config(username="bot"), "")
        self.assertIn("TARGET: the post itself.", messages[1]["content"])
        self.assertIn("Debate the target's position", messages[1]["content"])

    def test_long_context_is_trimmed(self):
        thread = make_thread(
            comment_id="c1",
            comment_author="alice",
            comment_body="Target claim",
            comment_score=1,
            comment_age="1h ago",
            ancestors=[
                {"author": "bob", "body": "OLD" + "x" * 5000, "age": "1d ago"}
                for _ in range(10)
            ],
        )
        messages = rd.build_messages(thread, rd.Config(username="bot", max_chars=3000), "")
        user = messages[1]["content"]
        self.assertIn("Target claim", user)
        self.assertNotIn("OLD", user)


class DisclosureTests(unittest.TestCase):
    def test_off_by_default(self):
        self.assertEqual(rd.apply_disclosure("hi", rd.Config()), "hi")

    def test_on_appends_line(self):
        text = rd.apply_disclosure("hi", rd.Config(disclose_ai=True, model="test-model"))
        self.assertTrue(text.endswith(rd.DISCLOSURE.format(model="test-model")))


class ConfigTests(unittest.TestCase):
    def test_file_and_env_precedence(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "config.toml"
            path.write_text(
                '[reddit]\nusername = "file-user"\n'
                '[llm]\nbase_url = "http://file"\nmodel = "file-model"\n',
                encoding="utf-8",
            )
            with mock.patch.dict(
                os.environ,
                {"AIGEL_BASE_URL": "http://env", "AIGEL_MODEL": "env-model"},
                clear=False,
            ):
                cfg = rd.load_config(path)
        self.assertEqual(cfg.username, "file-user")
        self.assertEqual(cfg.base_url, "http://env")
        self.assertEqual(cfg.model, "env-model")

    def test_defaults(self):
        with mock.patch.dict(os.environ, {}, clear=True):
            cfg = rd.load_config(Path("/nonexistent/reddit-debate.toml"))
        self.assertEqual(cfg.transport, "aigel")
        self.assertEqual(cfg.base_url, "http://localhost/v1")
        self.assertEqual(cfg.sudo_user, "puga")
        self.assertFalse(cfg.disclose_ai)
        self.assertEqual(cfg.max_words, 180)


class FakeLLM(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_json({"data": [{"id": "test-model"}]})

    def do_POST(self):
        self.rfile.read(int(self.headers.get("Content-Length", 0)))
        self.send_json({"choices": [{"message": {"content": "  Real reply. "}}]})

    def send_json(self, data):
        body = json.dumps(data).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


class LlmTests(unittest.TestCase):
    def setUp(self):
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), FakeLLM)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.cfg = rd.Config(
            transport="http",
            base_url=f"http://127.0.0.1:{self.server.server_port}/v1",
            api_key="test-key",
            model="test-model",
        )

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()

    def test_list_models(self):
        self.assertEqual(rd.list_models(self.cfg), ["test-model"])

    def test_generate_cleans_reply(self):
        reply = rd.generate(self.cfg, [{"role": "user", "content": "hi"}])
        self.assertEqual(reply, "Real reply.")


class AigelTests(unittest.TestCase):
    @staticmethod
    def proc(stdout=b'{"data": []}', returncode=0, stderr=b""):
        return mock.Mock(returncode=returncode, stdout=stdout, stderr=stderr)

    def test_get_uses_sudo_and_socket(self):
        with mock.patch.object(rd.subprocess, "run", return_value=self.proc()) as run:
            self.assertEqual(rd.aigel_json(rd.Config(), "/models", None, 5), {"data": []})
        command = run.call_args.args[0]
        script = command[5]
        self.assertEqual(command[:5], ["sudo", "-u", "puga", "bash", "-c"])
        self.assertIn("--unix-socket /run/aigel/aigel.sock", script)
        self.assertIn("http://localhost/v1/models", script)
        self.assertIn("/etc/aigel/llama.key", script)
        self.assertIn("curl -sS -f", script)
        self.assertNotIn("-d @-", script)
        self.assertIsNone(run.call_args.kwargs["input"])

    def test_post_pipes_payload(self):
        payload = {"model": "m", "messages": []}
        with mock.patch.object(rd.subprocess, "run", return_value=self.proc(b'{"ok": true}')) as run:
            self.assertEqual(
                rd.aigel_json(rd.Config(), "/chat/completions", payload, 5), {"ok": True}
            )
        script = run.call_args.args[0][5]
        self.assertIn("-d @-", script)
        self.assertEqual(json.loads(run.call_args.kwargs["input"]), payload)

    def test_sudo_password_error(self):
        with mock.patch.object(
            rd.subprocess,
            "run",
            return_value=self.proc(stderr=b"sudo: a password is required", returncode=1),
        ):
            with self.assertRaises(rd.LLMError):
                rd.aigel_json(rd.Config(), "/models", None, 5)


class HistoryTests(unittest.TestCase):
    def test_comment_key(self):
        self.assertEqual(rd.history_key(make_thread(comment_id="c1")), "t1_c1")

    def test_post_key(self):
        self.assertEqual(rd.history_key(make_thread()), "t3_p1")


if __name__ == "__main__":
    unittest.main()
