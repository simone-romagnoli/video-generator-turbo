# video-generator-turbo

Command-line tool that turns a topic into a short vertical (9:16) video. Claude writes the script, edge-tts speaks it, LTX-2.5 generates the clips on a free Hugging Face Space, and ffmpeg assembles the video with subtitles.

## Setup

1. Install [uv](https://docs.astral.sh/uv/). ffmpeg is included in the dependencies.
2. Create the configuration file: `cp .env.example .env`
3. Fill in the two keys in `.env`:
   - `CLAUDE_API_KEY`: create it in the [Claude Console](https://platform.claude.com/settings/keys). The account needs API credits.
   - `HF_TOKEN`: create a read token in the [Hugging Face settings](https://huggingface.co/settings/tokens). A free account is enough.

Environment variables with the same names take precedence over `.env`.

## Usage

```bash
uv run video-generator "perché il cielo è blu"
uv run video-generator "why cats purr" --language en --voice en-US-AriaNeural --duration 5
```

| Option | Default | Description |
|---|---|---|
| `--duration` | `3` | Length in seconds, from 1 to 60 |
| `--language` | `it` | Narration language |
| `--voice` | `it-IT-IsabellaNeural` | edge-tts voice, required for languages other than `it` (list: `uv run edge-tts --list-voices`) |
| `--no-subtitles` | | Leave out the subtitles |
| `--output` | new file in `output/` | mp4 file to create; an existing file is never overwritten |

Each run keeps its clips and voice-over in a folder next to the video.

## Architecture

```
src/video_generator_turbo/
  domain/          entities and errors, no third-party imports
  application/     the GenerateVideo use case and the ports it needs
  infrastructure/  adapters: Claude, edge-tts, LTX-2.5 Space, ffmpeg, settings
  cli.py           argument parsing and wiring
```

Dependencies point inward only. To replace a service, write another adapter for its port and change `cli.py`. The Claude model is the `MODEL` constant in `infrastructure/claude_script_writer.py`.

## Known limits

- **Free GPU quota.** A free Hugging Face account has about 300 s of GPU a day. A 3 s clip reserves about 195 s and a 5 s clip about 270 s, so expect one clip a day. Videos over 5 s need several clips and more quota than that.
- **No fallback.** When the quota runs out the program stops with an error. Clips already generated stay on disk, but a new run does not reuse them.
- **edge-tts** relies on an unofficial Microsoft service that can change or stop working without notice.
- **Subtitles** use a system font (Arial or its substitute), so at least one font must be installed.
