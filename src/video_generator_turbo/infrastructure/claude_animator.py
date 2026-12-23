import contextlib
import json
import os
import shlex
import signal
import subprocess
import sys
import threading
from collections.abc import Callable
from pathlib import Path
from string import Template

from video_generator_turbo.domain.entities import VideoRequest
from video_generator_turbo.domain.errors import AnimationError, ConfigurationError
from video_generator_turbo.infrastructure.settings import ENV_FILE, PROJECT_ROOT

# The orchestrator only; each subagent sets its own model in .claude/agents.
MODEL = "claude-sonnet-5-6"
MAX_BUDGET_USD = 5
TIMEOUT_SECONDS = 45 * 60
RENDER_SCRIPT = PROJECT_ROOT / "video" / "tools" / "render.py"
BASH_GUARD = Path(__file__).with_name("bash_guard.py")
PROMPT_TEMPLATE = Path(__file__).with_name("orchestrator_prompt.md")
NARRATION_STEP = """\
Come prima cosa scrivi $run_dir/narration.json, nel formato {"narration": "..."}: il testo
della voce narrante, in lingua "$language", al massimo $words parole, solo testo parlato
(niente emoji, markup o didascalie, numeri scritti a parole). Deve raccontare l'azione
nell'ordine in cui avviene. Le scritte le aggiunge un altro programma: il disegno resta
senza testo. Lascia libera la fascia in basso da elementi importanti (sottotitoli).
"""


class ClaudeAnimator:
    """Runs Claude Code headless, which drives the agents in .claude/agents."""

    def __init__(
        self,
        oauth_token: str,
        report: Callable[[str], None],
        executable: str = "claude",
        timeout: float = TIMEOUT_SECONDS,
    ) -> None:
        self._oauth_token = oauth_token
        self._report = report
        self._executable = executable
        self._timeout = timeout

    def animate(self, request: VideoRequest, run_dir: Path) -> None:
        commands = {
            mode: shlex.join([sys.executable, "-I", str(RENDER_SCRIPT), mode, str(run_dir)])
            for mode in ("pose", "sheet", "video")
        }
        self._report("Claude is drawing and animating (it takes several minutes)...")
        try:
            process = subprocess.Popen(
                self._arguments(run_dir, list(commands.values())),
                # Inside the repository, so that .claude/agents is found.
                cwd=run_dir,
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
                process.stdin.write(self._prompt(request, run_dir, commands))
            result = self._follow(process, run_dir / "claude.log")
            process.wait()
        finally:
            timer.cancel()
            self._stop(process)
            process.stdout.close()

        if timed_out.is_set():
            raise AnimationError(f"Claude did not finish within {self._timeout / 60:g} minutes.")
        if result is None:
            raise AnimationError(f"Claude stopped unexpectedly: see {run_dir / 'claude.log'}")
        if result.get("is_error") or process.returncode != 0:
            details = result.get("result") or "; ".join(result.get("errors") or [])
            # An API error comes with the "success" subtype, a limit with no result text.
            reason = "" if result.get("subtype") == "success" else f" ({result.get('subtype')})"
            raise AnimationError(f"Claude failed{reason}: {details}")
        self._report(
            f"Claude finished in {result.get('duration_ms', 0) / 60000:.1f} minutes, "
            f"estimated cost at API list price {result.get('total_cost_usd', 0):.2f} USD."
        )

    def _arguments(self, run_dir: Path, commands: list[str]) -> list[str]:
        # "//path" is an absolute path in a permission rule.
        allowed = ["Agent", f"Read(/{run_dir}/**)", f"Edit(/{run_dir}/**)"]
        allowed += [f"Bash({command})" for command in commands]
        guard = shlex.join([sys.executable, "-I", str(BASH_GUARD), *commands])
        hook = {"matcher": "Bash", "hooks": [{"type": "command", "command": guard}]}
        return [
            self._executable, "--print",
            "--model", MODEL,
            "--output-format", "stream-json", "--verbose",
            "--setting-sources", "project",
            "--settings", json.dumps({"hooks": {"PreToolUse": [hook]}}),
            "--strict-mcp-config",
            "--disable-slash-commands",
            "--no-session-persistence",
            # Anything not allowed below is denied instead of asked.
            "--permission-mode", "dontAsk",
            "--permission-prompts", "none",
            "--max-budget-usd", str(MAX_BUDGET_USD),
            "--tools", "Read,Write,Edit,Glob,Grep,Bash,Agent",
            "--allowedTools", *allowed,
            "--disallowedTools", f"Read(/{ENV_FILE})", "Read(//proc/**)",
        ]

    def _environment(self) -> dict[str, str]:
        # HF_TOKEN is not Claude's business. The others would be used instead of the token.
        hidden = {
            "HF_TOKEN", "CLAUDE_API_KEY", "ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN",
            "CLAUDE_CODE_USE_BEDROCK", "CLAUDE_CODE_USE_VERTEX", "CLAUDE_CODE_USE_FOUNDRY",
        }
        environment = {name: value for name, value in os.environ.items() if name not in hidden}
        return environment | {
            # The agents' shell inherits it: bash_guard.py and the permission rules protect it.
            # CLAUDE_CODE_SUBPROCESS_ENV_SCRUB would remove it, but it forces a bubblewrap
            # sandbox in which the render commands fail.
            "CLAUDE_CODE_OAUTH_TOKEN": self._oauth_token,
            # Agents run one at a time, in the foreground.
            "CLAUDE_CODE_DISABLE_BACKGROUND_TASKS": "1",
            "CLAUDE_CODE_DISABLE_AUTO_MEMORY": "1",
            # A render can take longer than the default two minutes.
            "BASH_DEFAULT_TIMEOUT_MS": "600000",
        }

    @staticmethod
    def _prompt(request: VideoRequest, run_dir: Path, commands: dict[str, str]) -> str:
        values = {
            "run_dir": str(run_dir),
            "language": request.language,
            "words": request.narration_words,
        }
        step = Template(NARRATION_STEP).substitute(values) if request.needs_narration else ""
        return Template(PROMPT_TEMPLATE.read_text(encoding="utf-8")).substitute(
            values,
            request=request.prompt,
            duration=f"{request.duration:g}",
            narration_step=step,
            **{f"{mode}_command": command for mode, command in commands.items()},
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
            raise AnimationError("Claude Code is using an API key, not the token: run stopped.")
        missing = {"designer", "animator"} - set(event.get("agents") or [])
        if missing:
            raise AnimationError(f"Agents not found in .claude/agents: {', '.join(missing)}")

    def _show(self, event: dict) -> None:
        indent = "    " if event.get("parent_tool_use_id") else "  "
        for block in event.get("message", {}).get("content", []):
            if block.get("type") == "tool_use":
                details = block.get("input", {})
                if block.get("name") in ("Agent", "Task"):
                    message = f"-> {details.get('subagent_type')}: {details.get('description')}"
                else:
                    target = details.get("command") or details.get("file_path") or ""
                    words = target.split()
                    # A render command ends with "mode folder": the mode says what it does.
                    short = words[-2] if details.get("command") and len(words) > 1 else Path(target).name
                    message = f"{block.get('name')} {short}"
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
