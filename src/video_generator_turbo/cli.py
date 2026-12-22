import argparse
import os
import re
import sys
from datetime import datetime
from pathlib import Path

from video_generator_turbo.application.generate_video import GenerateVideo
from video_generator_turbo.domain.entities import VideoRequest
from video_generator_turbo.domain.errors import VideoGeneratorError
from video_generator_turbo.infrastructure.claude_script_writer import ClaudeScriptWriter
from video_generator_turbo.infrastructure.edge_speech_synthesizer import EdgeSpeechSynthesizer
from video_generator_turbo.infrastructure.ffmpeg_renderer import FfmpegRenderer
from video_generator_turbo.infrastructure.ltx_clip_generator import LtxClipGenerator
from video_generator_turbo.infrastructure.settings import Settings


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="video-generator", description="Generate a short vertical video from a topic."
    )
    parser.add_argument("topic", help="what the video is about")
    parser.add_argument(
        "--duration", type=float, default=3.0, help="length in seconds (default: %(default)g)"
    )
    parser.add_argument(
        "--language", default="it", help="narration language (default: %(default)s)"
    )
    parser.add_argument(
        "--voice", help="edge-tts voice; required when the language is not Italian"
    )
    parser.add_argument(
        "--no-subtitles", action="store_true", help="do not burn subtitles into the video"
    )
    parser.add_argument(
        "--output", type=Path, help="mp4 file to create (default: a new file in output/)"
    )
    return parser.parse_args()


def _default_output(topic: str) -> Path:
    slug = re.sub(r"\W+", "-", topic.lower())[:40].strip("-") or "video"
    return Path("output") / f"{slug}-{datetime.now():%Y%m%d-%H%M%S}.mp4"


def _run(args: argparse.Namespace) -> None:
    request = VideoRequest(
        topic=args.topic,
        duration=args.duration,
        language=args.language,
        voice=EdgeSpeechSynthesizer.resolve_voice(args.language, args.voice),
        subtitles=not args.no_subtitles,
    )
    settings = Settings.load()
    output = args.output or _default_output(args.topic)
    GenerateVideo(
        script_writer=ClaudeScriptWriter(settings.claude_api_key),
        speech_synthesizer=EdgeSpeechSynthesizer(),
        clip_generator=LtxClipGenerator(settings.hf_token),
        renderer=FfmpegRenderer(),
        report=lambda message: print(message, flush=True),
    ).execute(request, output)
    print(f"Video saved to {output}")


def _print_failure(message: str, error: BaseException) -> None:
    print(message, file=sys.stderr)
    for note in getattr(error, "__notes__", []):
        print(note, file=sys.stderr)


def main() -> int:
    args = _parse_args()
    try:
        _run(args)
    except (VideoGeneratorError, OSError) as error:
        _print_failure(f"Error: {error}", error)
        return 1
    except KeyboardInterrupt as error:
        _print_failure("Interrupted", error)
        sys.stdout.flush()
        sys.stderr.flush()
        # A normal exit would wait for gradio_client's threads until the remote job ends.
        os._exit(130)
    return 0
