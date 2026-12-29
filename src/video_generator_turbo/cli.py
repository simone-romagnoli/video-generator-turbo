import argparse
import os
import re
import signal
import sys
from datetime import datetime
from pathlib import Path

from video_generator_turbo.application.generate_video import GenerateVideo
from video_generator_turbo.domain.entities import DEFAULT_DURATION, VideoRequest
from video_generator_turbo.domain.errors import (
    ConfigurationError,
    InvalidRequestError,
    VideoGeneratorError,
)
from video_generator_turbo.infrastructure.claude_producer import ClaudeProducer
from video_generator_turbo.infrastructure.ffprobe_inspector import FfprobeInspector
from video_generator_turbo.infrastructure.s3_storage import S3Storage
from video_generator_turbo.infrastructure.settings import PROJECT_ROOT, Settings
from video_generator_turbo.infrastructure.style_library import StyleLibrary

# Set by the Dockerfile.
CONTAINER_VARIABLE = "VIDEO_GENERATOR_CONTAINER"


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="video-generator", description="Generate a short animated video from a prompt."
    )
    parser.add_argument("prompt", help="what the video is about, in any language")
    parser.add_argument(
        "--duration", type=float, default=DEFAULT_DURATION,
        help="length in seconds (default: %(default)g)",
    )
    parser.add_argument(
        "--style", help="lemo-opuscar style, see the README (default: the director chooses)"
    )
    parser.add_argument("--no-voice", action="store_true", help="no narration")
    parser.add_argument("--no-subtitles", action="store_true", help="no subtitles")
    parser.add_argument("--no-music", action="store_true", help="no music")
    parser.add_argument(
        "--output", type=Path, help="mp4 file to create (default: a new file in output/)"
    )
    return parser.parse_args()


def _default_output(prompt: str) -> Path:
    # ASCII only, to keep file names and S3 keys plain whatever the prompt's language.
    slug = re.sub(r"[^a-z0-9]+", "-", prompt.lower())[:40].strip("-") or "video"
    return PROJECT_ROOT / "output" / f"{slug}-{datetime.now():%Y%m%d-%H%M%S}.mp4"


def _report(message: str) -> None:
    print(message, flush=True)


def _check_container() -> None:
    if os.environ.get(CONTAINER_VARIABLE) != "1":
        raise ConfigurationError(
            "The agents get an unrestricted shell, so they only run inside the container: "
            "use scripts/docker-build-and-run.sh."
        )
    if os.geteuid() == 0:
        raise ConfigurationError("Do not run the container as root.")


def _run(args: argparse.Namespace) -> None:
    _check_container()
    settings = Settings.load()
    request = VideoRequest(
        prompt=args.prompt,
        duration=args.duration,
        style=args.style,
        voice=not args.no_voice,
        subtitles=not args.no_subtitles,
        music=not args.no_music,
    )
    library = StyleLibrary(settings.library)
    if request.style is not None:
        library.validate(request.style)
    output_dir = PROJECT_ROOT / "output"
    output = args.output or _default_output(args.prompt)
    # The only writable folder, and the only one mounted locally: fail before paying for the film.
    if not output.resolve().is_relative_to(output_dir):
        raise InvalidRequestError(f"The output file must be inside {output_dir}.")
    storage = S3Storage(settings.s3_bucket, settings.s3_prefix) if settings.on_aws else None
    location = GenerateVideo(
        producer=ClaudeProducer(
            settings.claude_oauth_token, settings.library, library.available(), _report
        ),
        inspector=FfprobeInspector(),
        storage=storage,
        runs_dir=output_dir / "runs",
        report=_report,
    ).execute(request, output)
    print(f"Video saved to {location}")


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
