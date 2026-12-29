import json
import subprocess
from pathlib import Path

from video_generator_turbo.domain.entities import VideoRequest
from video_generator_turbo.domain.errors import OutputError


class FfprobeInspector:
    def check(self, video: Path, request: VideoRequest) -> None:
        if not video.is_file() or video.stat().st_size == 0:
            raise OutputError(f"The run ended without producing {video.name}.")
        probe = subprocess.run(
            [
                "ffprobe", "-v", "error", "-of", "json",
                "-show_entries", "format=duration:stream=codec_type", str(video),
            ],
            capture_output=True,
            text=True,
            timeout=60,
        )
        try:
            data = json.loads(probe.stdout)
            duration = float(data["format"]["duration"])
            kinds = {stream["codec_type"] for stream in data["streams"]}
        except (ValueError, KeyError, TypeError):
            raise OutputError(f"{video.name} is not a readable video.") from None
        if "video" not in kinds:
            raise OutputError(f"{video.name} has no video stream.")
        if abs(duration - request.duration) > max(1.0, 0.1 * request.duration):
            raise OutputError(
                f"{video.name} lasts {duration:.1f} s instead of {request.duration:g} s."
            )
        # Without voice and music there may still be sound effects, or nothing at all.
        if (request.voice or request.music) and "audio" not in kinds:
            raise OutputError(f"{video.name} has no audio.")
