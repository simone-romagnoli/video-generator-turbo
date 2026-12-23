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
from video_generator_turbo.domain.errors import AnimationError, ConfigurationError
from video_generator_turbo.infrastructure import settings
from video_generator_turbo.infrastructure.claude_animator import STYLES, ClaudeAnimator

# Stands in for `claude`: saves what it received, then prints the given events.
FAKE = """#!{python}
import json, os, sys, time
open("received.json", "w").write(json.dumps(
    {{"argv": sys.argv, "env": dict(os.environ), "prompt": sys.stdin.read()}}))
for event in {events!r}:
    print(json.dumps(event), flush=True)
time.sleep({sleep})
"""
INIT = {
    "type": "system",
    "subtype": "init",
    "apiKeySource": "none",
    "agents": ["designer", "animator"],
}
SUCCESS = {"type": "result", "subtype": "success", "is_error": False, "total_cost_usd": 1.5}


class ClaudeAnimatorTest(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.folder = Path(directory.name)

    def animate(self, events, sleep=0, timeout=30, voiceover=True, style="simple"):
        fake = self.folder / "claude"
        fake.write_text(FAKE.format(python=sys.executable, events=events, sleep=sleep))
        fake.chmod(0o755)
        messages = []
        animator = ClaudeAnimator("test-token", messages.append, str(fake), timeout)
        request = VideoRequest("un cane $HOME", 5, "it", "v", voiceover, False, style)
        animator.animate(request, self.folder)
        return messages

    def test_call_uses_the_token_and_narrow_permissions(self):
        others = ("HF_TOKEN", "CLAUDE_API_KEY", "ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN")
        with mock.patch.dict(os.environ, dict.fromkeys(others, "other")):
            messages = self.animate([INIT, SUCCESS])
        received = json.loads((self.folder / "received.json").read_text())
        self.assertEqual(received["env"]["CLAUDE_CODE_OAUTH_TOKEN"], "test-token")
        self.assertFalse(set(others) & set(received["env"]))
        self.assertNotIn("test-token", " ".join(received["argv"]))
        self.assertNotIn("Bash", received["argv"])
        settings_json = json.loads(received["argv"][received["argv"].index("--settings") + 1])
        hook = settings_json["hooks"]["PreToolUse"][0]["hooks"][0]["command"]
        for command, code in ((f"Bash({sys.executable} -I ", 0), ("echo $CLAUDE_CODE_OAUTH_TOKEN", 2)):
            if code == 0:
                rule = next(arg for arg in received["argv"] if arg.startswith(command))
                command = rule.removeprefix("Bash(").removesuffix(")")
            call = json.dumps({"tool_input": {"command": command}})
            result = subprocess.run(hook, shell=True, input=call, capture_output=True, text=True)
            self.assertEqual(result.returncode, code, command)
        broken = subprocess.run(hook, shell=True, input="not json", capture_output=True, text=True)
        self.assertEqual(broken.returncode, 2)
        self.assertIn("un cane $HOME", received["prompt"])
        self.assertIn("narration.json", received["prompt"])
        self.assertIn("1.50 USD", messages[-1])

    def test_no_narration_is_asked_for_a_silent_video(self):
        self.animate([INIT, SUCCESS], voiceover=False)
        received = json.loads((self.folder / "received.json").read_text())
        self.assertNotIn("narration.json", received["prompt"])

    def test_style_sets_the_prompt_and_the_budget(self):
        for name, style in STYLES.items():
            with self.subTest(name):
                self.animate([INIT, SUCCESS], style=name)
                received = json.loads((self.folder / "received.json").read_text())
                argv = received["argv"]
                self.assertIn(f"<stile>\n{style.prompt}\n", received["prompt"])
                budget = argv[argv.index("--max-budget-usd") + 1]
                self.assertEqual(budget, str(style.max_budget_usd))
        self.assertEqual(VideoRequest("x", 5, "it", "v", True, True).style, "simple")

    def test_readme_lists_every_style(self):
        readme = (settings.PROJECT_ROOT / "README.md").read_text(encoding="utf-8")
        for name, style in STYLES.items():
            self.assertRegex(readme, rf"\| `{name}` \|.*\| {style.max_budget_usd} \|")

    def test_failures(self):
        budget = {"type": "result", "subtype": "error_max_budget_usd", "is_error": True}
        cases = [
            ("error_max_budget_usd", [INIT, budget], 0, 30),
            ("unexpectedly", [INIT], 0, 30),
            ("did not finish", [INIT], 60, 1),
            ("API key", [INIT | {"apiKeySource": "ANTHROPIC_API_KEY"}, SUCCESS], 0, 30),
            ("animator", [INIT | {"agents": ["designer"]}, SUCCESS], 0, 30),
        ]
        for message, events, sleep, timeout in cases:
            with self.subTest(message), self.assertRaisesRegex(AnimationError, message):
                self.animate(events, sleep, timeout)

    def test_timeout_kills_children_left_by_claude(self):
        # Claude exits at once, but its child keeps the output open.
        # The child also ignores SIGTERM.
        leave_child = (
            "import subprocess; "
            "child = subprocess.Popen(\"trap '' TERM; exec sleep 60\", shell=True); "
            "open('child.pid', 'w').write(str(child.pid))"
        )
        fake = self.folder / "claude"
        fake.write_text(f"#!{sys.executable}\n{leave_child}\n")
        fake.chmod(0o755)
        animator = ClaudeAnimator("key", lambda _: None, str(fake), timeout=2)
        started = time.monotonic()
        with self.assertRaisesRegex(AnimationError, "did not finish"):
            animator.animate(VideoRequest("x", 5, "it", "v", False, False), self.folder)
        self.assertLess(time.monotonic() - started, 30)
        time.sleep(0.5)
        # Gone, or a zombie that nothing has reaped yet.
        status = Path(f"/proc/{(self.folder / 'child.pid').read_text()}/status")
        self.assertTrue(not status.exists() or "State:\tZ" in status.read_text())

    def test_missing_token(self):
        with mock.patch.object(settings, "ENV_FILE", self.folder / ".env"):
            with mock.patch.dict(os.environ, clear=True):
                with self.assertRaisesRegex(ConfigurationError, "claude setup-token"):
                    settings.Settings.load()


if __name__ == "__main__":
    unittest.main()
