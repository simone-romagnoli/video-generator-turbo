import contextlib
import ctypes
import json
import os
import signal
import subprocess
import sys
import threading
from collections.abc import Callable
from pathlib import Path
from string import Template

from video_generator_turbo.domain.entities import VideoRequest
from video_generator_turbo.domain.errors import ConfigurationError, ProductionError
from video_generator_turbo.infrastructure.settings import PROJECT_ROOT

# The orchestrator only; each subagent sets its own model in .claude/agents.
MODEL = "claude-sonnet-5-6"
# A director, a producer writing and rendering code, and up to three reviews.
TIMEOUT_SECONDS = 2 * 60 * 60
MAX_BUDGET_USD = 30
AGENTS = {"director", "producer", "reviewer"}
PROMPT_TEMPLATE = Path(__file__).with_name("orchestrator_prompt.md")
# The only variables Claude and the agents' shell get, besides the token: no AWS credentials
# and no other secrets.
ENVIRONMENT = (
    "PATH", "LANG", "LC_ALL", "TZ", "TMPDIR",
    "HTTP_PROXY", "HTTPS_PROXY", "NO_PROXY",
    "LEMO_OPUSCAR_HOME", "LEMO_ANGLE", "LEMO_FETCH",
    "PLAYWRIGHT_BROWSERS_PATH", "HF_HOME", "HF_HUB_OFFLINE", "DISABLE_AUTOUPDATER",
)


class ClaudeProducer:
    """Runs Claude Code headless, which drives the agents in .claude/agents."""

    def __init__(
        self,
        oauth_token: str,
        library: Path,
        styles: list[str],
        report: Callable[[str], None],
        executable: str = "claude",
        timeout: float = TIMEOUT_SECONDS,
    ) -> None:
        self._oauth_token = oauth_token
        self._library = library
        self._styles = styles
        self._report = report
        self._executable = executable
        self._timeout = timeout

    def produce(self, request: VideoRequest, run_dir: Path) -> None:
        _hide_own_environment()
        self._report("Claude is directing and producing the film (this can take over an hour)...")
        try:
            process = subprocess.Popen(
                self._arguments(),
                # The repository root, so that .claude/agents is found.
                cwd=PROJECT_ROOT,
                env=self._environment(),
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                encoding="utf-8",
                errors="replace",
                start_new_session=True,
            )
        except FileNotFoundError:
            raise ConfigurationError("Claude Code is not installed: `claude` not found.") from None

        timed_out = threading.Event()

        def expire() -> None:
            timed_out.set()
            self._stop(process)

        timer = threading.Timer(self._timeout, expire)
        timer.start()
        try:
            # If Claude exits at once, its output says why: keep going and read it.
            with contextlib.suppress(BrokenPipeError), process.stdin:
                process.stdin.write(self._prompt(request, run_dir))
            result = self._follow(process, run_dir / "claude.log")
            process.wait()
        finally:
            timer.cancel()
            self._stop(process)
            process.stdout.close()

        if timed_out.is_set():
            raise ProductionError(f"Claude did not finish within {self._timeout / 60:g} minutes.")
        if result is None:
            raise ProductionError(f"Claude stopped unexpectedly: see {run_dir / 'claude.log'}")
        if result.get("is_error") or process.returncode != 0:
            details = result.get("result") or "; ".join(result.get("errors") or [])
            # An API error comes with the "success" subtype, a limit with no result text.
            reason = "" if result.get("subtype") == "success" else f" ({result.get('subtype')})"
            raise ProductionError(f"Claude failed{reason}: {details}")
        self._report(
            f"Claude finished in {result.get('duration_ms', 0) / 60000:.1f} minutes, "
            f"estimated cost at API list price {result.get('total_cost_usd', 0):.2f} USD."
        )

    def _arguments(self) -> list[str]:
        # The container is the security boundary: the agents need a real shell to build a film.
        tools = ["Agent", "Bash", "Read", "Write", "Edit", "Glob", "Grep"]
        return [
            self._executable, "--print",
            "--model", MODEL,
            "--output-format", "stream-json", "--verbose",
            "--setting-sources", "project",
            "--strict-mcp-config",
            "--disable-slash-commands",
            "--no-session-persistence",
            # Anything not allowed below is denied instead of asked.
            "--permission-mode", "dontAsk",
            "--permission-prompts", "none",
            "--max-budget-usd", str(MAX_BUDGET_USD),
            "--add-dir", str(self._library),
            "--tools", ",".join(tools),
            "--allowedTools", *tools,
        ]

    def _environment(self) -> dict[str, str]:
        environment = {name: os.environ[name] for name in ENVIRONMENT if name in os.environ}
        return environment | {
            "CLAUDE_CODE_OAUTH_TOKEN": self._oauth_token,
            # Never this process's HOME: agents must not write configuration that boto3 reads.
            "HOME": "/tmp",
            "LEMO_OPUSCAR_HOME": str(self._library),
            # Agents run one at a time, in the foreground.
            "CLAUDE_CODE_DISABLE_BACKGROUND_TASKS": "1",
            "CLAUDE_CODE_DISABLE_AUTO_MEMORY": "1",
            # A full render on software WebGL takes far longer than the default two minutes.
            "BASH_DEFAULT_TIMEOUT_MS": "1800000",
            "BASH_MAX_TIMEOUT_MS": "3600000",
        }

    def _prompt(self, request: VideoRequest, run_dir: Path) -> str:
        style = (
            f"`{request.style}` (chosen by the user: use this one)"
            if request.style
            else f"not chosen: the director picks the best one among: {', '.join(self._styles)}"
        )
        return Template(PROMPT_TEMPLATE.read_text(encoding="utf-8")).substitute(
            run_dir=run_dir,
            library=self._library,
            request=request.prompt,
            duration=f"{request.duration:g}",
            style=style,
            voice="English narration with the library's offline Kokoro voice (core/tts/tts.py)"
            if request.voice else "none: no narration and no spoken words",
            subtitles="English, burned into the picture, plus an .srt file"
            if request.subtitles else "none: no captions and no .srt file",
            music="an original score"
            if request.music else "none: no music at all (ambience and sound effects are fine)",
        )

    def _follow(self, process: subprocess.Popen, log: Path) -> dict | None:
        """Log Claude's output, report its progress and return its final result."""
        result = None
        with log.open("w", encoding="utf-8") as file:
            for line in process.stdout:
                file.write(line)
                file.flush()
                try:
                    event = json.loads(line)
                except ValueError:
                    continue
                if event.get("type") == "result":
                    result = event
                elif event.get("subtype") == "init":
                    self._check_setup(event)
                elif event.get("type") == "assistant":
                    self._show(event)
        return result

    @staticmethod
    def _check_setup(event: dict) -> None:
        # Raising stops the process before it spends anything.
        if event.get("apiKeySource") != "none":
            raise ProductionError("Claude Code is using an API key, not the token: run stopped.")
        missing = AGENTS - set(event.get("agents") or [])
        if missing:
            raise ProductionError(f"Agents not found in .claude/agents: {', '.join(missing)}")

    def _show(self, event: dict) -> None:
        indent = "    " if event.get("parent_tool_use_id") else "  "
        for block in event.get("message", {}).get("content", []):
            if block.get("type") == "tool_use":
                details = block.get("input", {})
                if block.get("name") in ("Agent", "Task"):
                    message = f"-> {details.get('subagent_type')}: {details.get('description')}"
                else:
                    target = details.get("command") or details.get("file_path") or ""
                    short = target[:100] if details.get("command") else Path(target).name
                    message = f"{block.get('name')} {' '.join(short.split())}"
            elif block.get("type") == "text" and not event.get("parent_tool_use_id"):
                message = " ".join(block.get("text", "").split())[:150]
            else:
                continue
            # Model text must not send control sequences to the terminal.
            self._report(indent + "".join(char for char in message if char.isprintable()))

    @staticmethod
    def _stop(process: subprocess.Popen) -> None:
        # The whole group, even when Claude has exited: its children may still be running.
        try:
            os.killpg(process.pid, signal.SIGTERM)
            with contextlib.suppress(subprocess.TimeoutExpired):
                process.wait(timeout=10)
            # Also when Claude is gone: a child may have ignored SIGTERM.
            os.killpg(process.pid, signal.SIGKILL)
            process.wait()
        except ProcessLookupError:
            pass


def _hide_own_environment() -> None:
    """Keep the agents from reading this process's variables (AWS credentials) in /proc."""
    if sys.platform == "linux":
        ctypes.CDLL(None).prctl(4, 0, 0, 0, 0)  # PR_SET_DUMPABLE = 0
