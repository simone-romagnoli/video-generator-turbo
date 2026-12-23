from pathlib import Path
from typing import Protocol

from video_generator_turbo.domain.entities import Speech, TimedText, VideoRequest


class Animator(Protocol):
    def animate(self, request: VideoRequest, run_dir: Path) -> None:
        """Create `run_dir/out/video.mp4`, plus `run_dir/narration.json` when needed."""
        ...


class SpeechSynthesizer(Protocol):
    def synthesize(self, text: str, voice: str, rate: int, destination: Path) -> Speech:
        """Speak `text`, `rate` percent faster than normal, into `destination`."""
        ...


class VideoRenderer(Protocol):
    def render(
        self,
        video: Path,
        voice: Path | None,
        duration: float,
        subtitles: list[TimedText],
        destination: Path,
    ) -> None:
        """Add voice and subtitles to `video`, holding its last frame up to `duration`."""
        ...
