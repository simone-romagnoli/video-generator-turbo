import argparse
import re
import signal
import sys
from datetime import datetime
from pathlib import Path

from video_generator_turbo.application.generate_video import GenerateVideo
from video_generator_turbo.domain.entities import VideoRequest
from video_generator_turbo.domain.errors import VideoGeneratorError
from video_generator_turbo.infrastructure.claude_animator import STYLES, ClaudeAnimator
from video_generator_turbo.infrastructure.edge_speech_synthesizer import EdgeSpeechSynthesizer
from video_generator_turbo.infrastructure.ffmpeg_renderer import FfmpegRenderer
from video_generator_turbo.infrastructure.settings import PROJECT_ROOT, Settings


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="video-generator", description="Generate a short animated video from a prompt."
    )
    parser.add_argument("prompt", help="what happens in the video")
    parser.add_argument(
        "--duration", type=float, default=5.0, help="length in seconds (default: %(default)g)"
    )
    parser.add_argument(
        "--style", choices=list(STYLES), default="simple", help="drawing style (default: %(default)s)"
    )
    parser.add_argument(
        "--language", default="it", help="narration language (default: %(default)s)"
    )
    parser.add_argument(
        "--voice", help="edge-tts voice; required when the language is not Italian"
    )
    parser.add_argument("--no-voice", action="store_true", help="do not add a voice-over")
    parser.add_argument(
        "--no-subtitles", action="store_true", help="do not burn subtitles into the video"
    )
    parser.add_argument(
        "--output", type=Path, help="mp4 file to create (default: a new file in output/)"
    )
    return parser.parse_args()


def _default_output(prompt: str) -> Path:
    slug = re.sub(r"\W+", "-", prompt.lower())[:40].strip("-") or "video"
    return Path("output") / f"{slug}-{datetime.now():%Y%m%d-%H%M%S}.mp4"


def _report(message: str) -> None:
    print(message, flush=True)


def _run(args: argparse.Namespace) -> None:
    voiceover = not args.no_voice
    request = VideoRequest(
        prompt=args.prompt,
        duration=args.duration,
        language=args.language,
        voice=(
            EdgeSpeechSynthesizer.resolve_voice(args.language, args.voice) if voiceover else ""
        ),
        voiceover=voiceover,
        subtitles=not args.no_subtitles,
        style=args.style,
    )
    settings = Settings.load()
    output = args.output or _default_output(args.prompt)
    GenerateVideo(
        animator=ClaudeAnimator(settings.claude_oauth_token, _report),
        speech_synthesizer=EdgeSpeechSynthesizer(),
        renderer=FfmpegRenderer(),
        runs_dir=PROJECT_ROOT / "video",
        report=_report,
    ).execute(request, output)
    print(f"Video saved to {output.resolve()}")


def _print_failure(message: str, error: BaseException) -> None:
    print(message, file=sys.stderr)
    for note in getattr(error, "__notes__", []):
        print(note, file=sys.stderr)


def main() -> int:
    args = _parse_args()
    # Claude runs in its own process group: these must reach the code that stops it.
    for signum in (signal.SIGTERM, signal.SIGHUP):
        # An ignored signal stays ignored, as with nohup.
        if signal.getsignal(signum) != signal.SIG_IGN:
            signal.signal(signum, signal.default_int_handler)
    try:
        _run(args)
    except (VideoGeneratorError, OSError) as error:
        _print_failure(f"Error: {error}", error)
        return 1
    except KeyboardInterrupt as error:
        _print_failure("Interrupted", error)
        return 130
    return 0
