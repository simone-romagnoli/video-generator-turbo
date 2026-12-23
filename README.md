# video-generator-turbo

Command-line tool that turns a short prompt into an animated video (16:9, 1280x720, 12 fps). Claude Code runs headless and coordinates subagents that draw an SVG scene, animate it and export it; then edge-tts adds the voice-over and ffmpeg burns the subtitles.

## Setup

1. Install [uv](https://docs.astral.sh/uv/) and [Claude Code](https://code.claude.com/docs). ffmpeg is included in the dependencies.
2. Download the browser used for rendering: `uv run playwright install chromium`
3. Create the configuration file: `cp .env.example .env`
4. Create a token for your Claude subscription (Pro, Max, Ultra, Team or Enterprise): run `claude setup-token`, approve the access in the browser, then copy the token it prints (it is not saved anywhere) into `.env` as `CLAUDE_CODE_OAUTH_TOKEN=...`. It lasts one year.

The environment variable `CLAUDE_CODE_OAUTH_TOKEN` takes precedence over `.env`. Runs use this token only: not your `claude` login, and not an `ANTHROPIC_API_KEY` found in the environment.

## Usage

```bash
uv run video-generator "golden retriever in un prato, una farfalla gli si posa sul naso, starnutisce"
uv run video-generator "a cat chases a balloon" --language en --voice en-US-AriaNeural --no-subtitles
```

Nothing is asked while it runs: it ends with the video, or with an error and a non-zero exit code.

| Option | Default | Description |
|---|---|---|
| `--duration` | `5` | Length in seconds, from 1 to 60 |
| `--language` | `it` | Narration language |
| `--voice` | `it-IT-IsabellaNeural` | edge-tts voice, required for languages other than `it` (list: `uv run edge-tts --list-voices`) |
| `--no-voice` | | Leave out the voice-over |
| `--no-subtitles` | | Leave out the subtitles |
| `--output` | new file in `output/` | mp4 file to create; an existing file is never overwritten |

Each run keeps its scene, contact sheet, narration and Claude log (`claude.log`) in its own folder under `video/`.

## Architecture

```
src/video_generator_turbo/
  domain/          entities and errors, no third-party imports
  application/     the GenerateVideo use case and the ports it needs
  infrastructure/  adapters: Claude Code, orchestration prompt, edge-tts, ffmpeg, settings
  cli.py           argument parsing and wiring
.claude/agents/    the designer, animator and scripter subagents
video/tools/       render.py: pose, contact sheet and MP4 of a scene
```

The main Claude session follows `infrastructure/orchestrator_prompt.md`: it writes the narration, asks `designer` for the pose, `animator` for the movement, `designer` for up to 3 reviews, and `animator` for the export. Agents do not talk to each other: the session relays between them. `scripter` is only for maintaining `render.py` by hand.

The session is allowed to read and write inside its run folder and to run three commands: `render.py` in pose, sheet and video mode on that folder. A hook (`infrastructure/bash_guard.py`) blocks any other shell command. The page it draws is loaded with no access to the network or to local files.

Tests: `uv run python -m unittest discover tests`

## Known limits

- **Usage and time.** A run takes several minutes and counts against your subscription's usage limits. It stops at an estimated 5 USD or after 45 minutes (`MAX_BUDGET_USD` and `TIMEOUT_SECONDS` in `infrastructure/claude_animator.py`). The estimate is computed by Claude Code from token counts at API list price: it is not what a subscriber is billed, and it is not a limit on plan usage. The call in progress can go slightly over.
- **No resume.** A failed run leaves its files in `video/`, but a new run starts from zero.
- **Narration length.** A long voice-over is sped up to at most +50%, then the last frame is held until it ends.
- **edge-tts** relies on an unofficial Microsoft service that can change or stop working without notice.
- **Subtitles** use a system font (Arial or its substitute), so at least one font must be installed. Without voice, the words are spread evenly over the video.
- **Playwright** is held at 1.58: newer releases have no Chromium for Ubuntu 20.04.
- **Chromium sandbox.** It stays on, so the browser does not launch where unprivileged user namespaces are restricted (Ubuntu 23.10+ with AppArmor) or when running as root (e.g. in Docker).
- **Linux and macOS only**: stopping Claude relies on process groups.
