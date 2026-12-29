import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from video_generator_turbo.domain.entities import VideoRequest
from video_generator_turbo.domain.errors import ProductionError
from video_generator_turbo.infrastructure.claude_producer import MAX_BUDGET_USD, ClaudeProducer

# Stands in for `claude`: saves what it received, then prints the given events.
FAKE = """#!{python}
import json, os, sys, time
open({received!r}, "w").write(json.dumps(
    {{"argv": sys.argv, "env": dict(os.environ), "prompt": sys.stdin.read()}}))
for event in {events!r}:
    print(json.dumps(event), flush=True)
time.sleep({sleep})
"""
INIT = {
    "type": "system",
    "subtype": "init",
    "apiKeySource": "none",
    "agents": ["director", "producer", "reviewer"],
}
SUCCESS = {"type": "result", "subtype": "success", "is_error": False, "total_cost_usd": 1.5}


class ClaudeProducerTest(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.folder = Path(directory.name)

    def produce(self, events, request=VideoRequest("un cane $HOME"), sleep=0, timeout=30):
        fake = self.folder / "claude"
        received = str(self.folder / "received.json")
        fake.write_text(
            FAKE.format(python=sys.executable, received=received, events=events, sleep=sleep)
        )
        fake.chmod(0o755)
        messages = []
        ClaudeProducer(
            "test-token", Path("/lib"), ["one-line", "impasto"], messages.append, str(fake), timeout
        ).produce(request, self.folder)
        return messages

    def received(self):
        return json.loads((self.folder / "received.json").read_text())

    def test_only_the_token_and_harmless_variables_reach_claude(self):
        others = (
            "AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY", "AWS_SESSION_TOKEN",
            "AWS_CONTAINER_CREDENTIALS_RELATIVE_URI", "ANTHROPIC_API_KEY", "HF_TOKEN",
        )
        with mock.patch.dict(os.environ, dict.fromkeys(others, "secret") | {"HOME": "/nonexistent"}):
            messages = self.produce([INIT, SUCCESS])
        received = self.received()
        argv = received["argv"]
        self.assertEqual(received["env"]["CLAUDE_CODE_OAUTH_TOKEN"], "test-token")
        self.assertFalse(set(others) & set(received["env"]))
        self.assertEqual(received["env"]["HOME"], "/tmp")
        self.assertNotIn("test-token", " ".join(argv) + received["prompt"])
        self.assertEqual(argv[argv.index("--permission-mode") + 1], "dontAsk")
        self.assertIn("--allowedTools", argv)
        self.assertNotIn("--dangerously-skip-permissions", argv)
        self.assertEqual(argv[argv.index("--max-budget-usd") + 1], str(MAX_BUDGET_USD))
        self.assertIn("1.50 USD", messages[-1])

    def test_flags_and_style_reach_the_prompt(self):
        self.produce([INIT, SUCCESS])
        prompt = self.received()["prompt"]
        for expected in ("un cane $HOME", "exactly 12 seconds", "one-line, impasto",
                         "Kokoro", "an .srt file", "an original score"):
            self.assertIn(expected, prompt)

        self.produce(
            [INIT, SUCCESS],
            VideoRequest("x", 20, "impasto", voice=False, subtitles=False, music=False),
        )
        prompt = self.received()["prompt"]
        for expected in ("`impasto` (chosen by the user", "no narration", "no captions",
                         "no music at all"):
            self.assertIn(expected, prompt)

    @unittest.skipUnless(sys.platform == "linux" and os.geteuid(), "needs Linux, not as root")
    def test_children_cannot_read_the_parent_environment(self):
        self.produce([INIT, SUCCESS])
        child = subprocess.run(
            ["cat", f"/proc/{os.getpid()}/environ"], capture_output=True
        )
        self.assertNotEqual(child.returncode, 0)

    def test_failures(self):
        budget = {"type": "result", "subtype": "error_max_budget_usd", "is_error": True}
        cases = [
            ("error_max_budget_usd", [INIT, budget], 0, 30),
            ("unexpectedly", [INIT], 0, 30),
            ("did not finish", [INIT], 60, 1),
            ("API key", [INIT | {"apiKeySource": "ANTHROPIC_API_KEY"}, SUCCESS], 0, 30),
            ("producer", [INIT | {"agents": ["director", "reviewer"]}, SUCCESS], 0, 30),
        ]
        for message, events, sleep, timeout in cases:
            with self.subTest(message), self.assertRaisesRegex(ProductionError, message):
                self.produce(events, sleep=sleep, timeout=timeout)

    def test_timeout_kills_children_left_by_claude(self):
        # Claude exits at once, but its child keeps the output open and ignores SIGTERM.
        pid_file = self.folder / "child.pid"
        fake = self.folder / "claude"
        fake.write_text(
            f"#!{sys.executable}\nimport subprocess\n"
            "child = subprocess.Popen(\"trap '' TERM; exec sleep 60\", shell=True)\n"
            f"open({str(pid_file)!r}, 'w').write(str(child.pid))\n"
        )
        fake.chmod(0o755)
        producer = ClaudeProducer("t", Path("/lib"), [], lambda _: None, str(fake), timeout=2)
        started = time.monotonic()
        with self.assertRaisesRegex(ProductionError, "did not finish"):
            producer.produce(VideoRequest("x"), self.folder)
        self.assertLess(time.monotonic() - started, 30)
        time.sleep(0.5)
        # Gone, or a zombie that nothing has reaped yet.
        status = Path(f"/proc/{pid_file.read_text()}/status")
        self.assertTrue(not status.exists() or "State:\tZ" in status.read_text())


if __name__ == "__main__":
    unittest.main()
