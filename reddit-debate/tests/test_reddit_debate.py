import json
import os
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import reddit_debate as rd


def http_error(test, request, code):
    with test.assertRaises(urllib.error.HTTPError) as caught:
        request()
    test.assertEqual(caught.exception.code, code)
    caught.exception.close()


def make_thread(**overrides):
    values = {
        "subreddit": "r/test",
        "post_id": "p1",
        "title": "A title",
        "author": "op",
        "selftext": "Post body",
        "url": "https://www.reddit.com/r/test/comments/p1/t/c1/",
    }
    values.update(overrides)
    return rd.Thread(**values)


def payload(**overrides):
    data = {
        "url": "https://www.reddit.com/r/test/comments/p1/t/c1/",
        "subreddit": "r/test",
        "post": {"id": "p1", "title": "A title", "author": "op", "body": "Post body"},
        "target": {
            "id": "c1",
            "author": "alice",
            "body": "The study clearly shows X.",
            "score": 12,
            "age": "2h ago",
        },
        "parents": [{"author": "bob", "body": "Parent claim", "age": "3h ago"}],
    }
    data.update(overrides)
    return data


class PayloadTests(unittest.TestCase):
    def test_maps_fields(self):
        thread = rd.thread_from_payload(payload())
        self.assertEqual(thread.subreddit, "r/test")
        self.assertEqual(thread.post_id, "p1")
        self.assertEqual(thread.comment_id, "c1")
        self.assertEqual(thread.comment_author, "alice")
        self.assertEqual(thread.comment_score, 12)
        self.assertEqual(len(thread.ancestors), 1)
        self.assertEqual(thread.ancestors[0]["author"], "bob")

    def test_post_only(self):
        thread = rd.thread_from_payload(payload(target=None, parents=[]))
        self.assertEqual(thread.comment_body, "")
        self.assertEqual(thread.ancestors, [])

    def test_parents_are_capped(self):
        parents = [{"author": f"u{i}", "body": f"body {i}", "age": ""} for i in range(10)]
        thread = rd.thread_from_payload(payload(parents=parents))
        self.assertEqual(len(thread.ancestors), rd.MAX_PARENTS)
        self.assertEqual(thread.ancestors[-1]["author"], "u9")

    def test_long_bodies_are_clipped(self):
        thread = rd.thread_from_payload(
            payload(post={"id": "p1", "title": "t", "author": "op", "body": "x" * 10000})
        )
        self.assertLessEqual(len(thread.selftext), 4001)

    def test_empty_payload_raises(self):
        with self.assertRaises(ValueError):
            rd.thread_from_payload({"post": {}})

    def test_bad_score_is_ignored(self):
        thread = rd.thread_from_payload(payload(target={"id": "c", "body": "x", "score": "hidden"}))
        self.assertIsNone(thread.comment_score)


class PromptTests(unittest.TestCase):
    def test_target_and_context(self):
        thread = make_thread(
            comment_id="c1",
            comment_author="alice",
            comment_body="Target claim",
            comment_score=5,
            comment_age="2h ago",
            ancestors=[{"author": "bob", "body": "Parent", "age": "3h ago"}],
        )
        messages = rd.build_messages(thread, rd.Config(max_words=50))
        system, user = messages
        self.assertEqual(system["role"], "system")
        self.assertIn("under 50 words", system["content"])
        self.assertIn("TARGET COMMENT by u/alice (5 points, 2h ago)", user["content"])
        self.assertIn("Target claim", user["content"])
        self.assertIn("Parent", user["content"])

    def test_post_only_prompt(self):
        messages = rd.build_messages(make_thread(), rd.Config())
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
        messages = rd.build_messages(thread, rd.Config(max_chars=3000))
        self.assertIn("Target claim", messages[1]["content"])
        self.assertNotIn("OLD", messages[1]["content"])

    def test_feedback_and_previous_draft(self):
        thread = make_thread(comment_id="c1", comment_author="alice", comment_body="Target")
        previous = "First draft.\n\n" + rd.DISCLOSURE.format(model="m")
        messages = rd.build_messages(thread, rd.Config(model="m"), "shorter", previous)
        self.assertEqual(len(messages), 4)
        self.assertEqual(messages[2]["role"], "assistant")
        self.assertEqual(messages[2]["content"], "First draft.")
        self.assertIn("shorter", messages[3]["content"])


class CleanTests(unittest.TestCase):
    def test_thinking(self):
        self.assertEqual(rd.clean_reply("<thinking>hmm</thinking>Real reply."), "Real reply.")

    def test_preface(self):
        self.assertEqual(rd.clean_reply("Here's a reply:\n\nReal reply."), "Real reply.")

    def test_quotes(self):
        self.assertEqual(rd.clean_reply('"Real reply."'), "Real reply.")


class DraftTests(unittest.TestCase):
    def test_disclosure_and_counts(self):
        cfg = rd.Config(model="test-model", disclose_ai=True, max_words=10)
        thread = make_thread(comment_id="c1", comment_body="Target")
        with mock.patch.object(rd, "generate", return_value="Hello there."):
            result = rd.draft_thread(cfg, thread)
        self.assertEqual(result["words"], 2)
        self.assertFalse(result["over_limit"])
        self.assertTrue(result["draft"].endswith(rd.DISCLOSURE.format(model="test-model")))

    def test_off_by_default(self):
        self.assertEqual(rd.apply_disclosure("hi", rd.Config()), "hi")


class ConfigTests(unittest.TestCase):
    def test_file_and_env_precedence(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "config.toml"
            path.write_text(
                '[llm]\nmodel = "file-model"\n[server]\nport = 9999\n',
                encoding="utf-8",
            )
            with mock.patch.dict(os.environ, {"AIGEL_MODEL": "env-model"}, clear=False):
                cfg = rd.load_config(path)
        self.assertEqual(cfg.model, "env-model")
        self.assertEqual(cfg.port, 9999)

    def test_defaults(self):
        with mock.patch.dict(os.environ, {}, clear=True):
            cfg = rd.load_config(Path("/nonexistent/reddit-debate.toml"))
        self.assertEqual(cfg.transport, "aigel")
        self.assertEqual(cfg.host, "127.0.0.1")
        self.assertEqual(cfg.port, 8787)
        self.assertEqual(cfg.max_words, 180)
        self.assertFalse(cfg.disclose_ai)


class AigelTests(unittest.TestCase):
    @staticmethod
    def proc(stdout=b'{"data": []}', returncode=0, stderr=b""):
        return mock.Mock(returncode=returncode, stdout=stdout, stderr=stderr)

    def test_sudo_command(self):
        with mock.patch.object(rd.subprocess, "run", return_value=self.proc()) as run:
            self.assertEqual(rd.aigel_json(rd.Config(), "/models", None, 5), {"data": []})
        command = run.call_args.args[0]
        self.assertEqual(command[:5], ["sudo", "-u", "puga", "bash", "-c"])
        script = command[5]
        self.assertIn("--unix-socket /run/aigel/aigel.sock", script)
        self.assertIn("http://localhost/v1/models", script)
        self.assertIn("/etc/aigel/llama.key", script)
        self.assertNotIn("-d @-", script)
        self.assertIsNone(run.call_args.kwargs["input"])

    def test_unix_command_has_no_sudo(self):
        with mock.patch.object(rd.subprocess, "run", return_value=self.proc()) as run:
            rd.aigel_json(rd.Config(transport="unix"), "/models", None, 5)
        command = run.call_args.args[0]
        self.assertEqual(command[:2], ["bash", "-c"])
        self.assertEqual(len(command), 3)

    def test_post_pipes_payload(self):
        body = {"model": "m", "messages": []}
        with mock.patch.object(
            rd.subprocess, "run", return_value=self.proc(b'{"ok": true}')
        ) as run:
            self.assertEqual(rd.aigel_json(rd.Config(), "/chat/completions", body, 5), {"ok": True})
        self.assertIn("-d @-", run.call_args.args[0][5])
        self.assertEqual(json.loads(run.call_args.kwargs["input"]), body)

    def test_password_error(self):
        with mock.patch.object(
            rd.subprocess,
            "run",
            return_value=self.proc(stderr=b"sudo: a password is required", returncode=1),
        ):
            with self.assertRaisesRegex(rd.LLMError, "aigel-clients"):
                rd.aigel_json(rd.Config(), "/models", None, 5)

    def test_permission_error(self):
        stderr = b"cat: /etc/aigel/llama.key: Permission denied"
        with mock.patch.object(rd.subprocess, "run",
                               return_value=self.proc(stderr=stderr, returncode=1)):
            with self.assertRaisesRegex(rd.LLMError, "aigel-clients"):
                rd.aigel_json(rd.Config(transport="unix"), "/models", None, 5)


class ServerTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.script = Path(self.tmp.name) / "reddit-debate.user.js"
        self.script.write_text("const E = '__ENDPOINT__'; const T = '__TOKEN__';", encoding="utf-8")
        self.cfg = rd.Config(
            transport="http", base_url="http://127.0.0.1:9/v1", api_key="k", model="m"
        )
        handler = rd.make_handler(self.cfg, "secret", self.script)
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.base = f"http://127.0.0.1:{self.server.server_port}"

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.tmp.cleanup()

    def post(self, data, token="secret"):
        request = urllib.request.Request(
            self.base + "/draft",
            data=json.dumps(data).encode(),
            headers={"Content-Type": "application/json", "X-Draft-Token": token},
            method="POST",
        )
        return urllib.request.urlopen(request, timeout=5)

    def test_draft(self):
        result = {"draft": "hi", "words": 1, "max_words": 180, "over_limit": False}
        with mock.patch.object(rd, "draft_thread", return_value=dict(result)) as draft:
            with mock.patch("builtins.print"):
                data = json.load(self.post(payload()))
        self.assertEqual(data["draft"], "hi")
        self.assertEqual(data["target"], "c1")
        self.assertFalse(data["seen_before"])
        self.assertEqual(draft.call_args.args[1].comment_body, "The study clearly shows X.")

    def test_duplicate_is_flagged(self):
        with mock.patch.object(rd, "draft_thread", return_value={"draft": "hi"}):
            with mock.patch("builtins.print"):
                self.post(payload())
                data = json.load(self.post(payload()))
        self.assertTrue(data["seen_before"])

    def test_bad_token(self):
        http_error(self, lambda: self.post(payload(), token="wrong"), 401)

    def test_bad_payload(self):
        http_error(self, lambda: self.post({"post": {}}), 400)

    def test_too_large(self):
        http_error(self, lambda: self.post({"post": {"title": "x" * (rd.MAX_BODY + 100)}}), 413)

    def test_health(self):
        with urllib.request.urlopen(self.base + "/health", timeout=5) as response:
            self.assertEqual(json.load(response)["model"], "m")

    def test_userscript_gets_token_and_endpoint(self):
        with urllib.request.urlopen(self.base + "/reddit-debate.user.js", timeout=5) as response:
            source = response.read().decode()
        self.assertIn("secret", source)
        self.assertIn(self.base, source)
        self.assertNotIn("__TOKEN__", source)


if __name__ == "__main__":
    unittest.main()
