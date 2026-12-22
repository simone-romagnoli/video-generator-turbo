from pathlib import Path
from typing import Protocol

from video_generator_turbo.domain.entities import Scene, Speech, TimedText, VideoRequest


class ScriptWriter(Protocol):
    def write(self, request: VideoRequest) -> list[Scene]:
        """Return exactly `request.scene_count` scenes."""
        ...


class SpeechSynthesizer(Protocol):
    def synthesize(self, text: str, voice: str, rate: int, destination: Path) -> Speech:
        """Speak `text`, `rate` percent faster than normal, into `destination`."""
        ...


class ClipGenerator(Protocol):
    def generate(self, prompt: str, duration: float, destination: Path) -> None:
        """Save a clip of about `duration` seconds.

        Raises QuotaExceededError when no generation quota is left.
        """
        ...


class VideoRenderer(Protocol):
    def render(
        self,
        clips: list[Path],
        voices: list[Path],
        scene_duration: float,
        subtitles: list[TimedText],
        destination: Path,
    ) -> None:
        """Join one clip and one voice track per scene, each lasting `scene_duration`."""
        ...
