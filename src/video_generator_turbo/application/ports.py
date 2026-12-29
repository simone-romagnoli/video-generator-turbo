from pathlib import Path
from typing import Protocol

from video_generator_turbo.domain.entities import VideoRequest


class Producer(Protocol):
    def produce(self, request: VideoRequest, run_dir: Path) -> None:
        """Create the finished film at `run_dir/film.mp4`."""
        ...


class Inspector(Protocol):
    def check(self, video: Path, request: VideoRequest) -> None:
        """Raise OutputError when `video` is not what was requested."""
        ...


class Storage(Protocol):
    def upload(self, video: Path) -> str:
        """Store `video` remotely and return where it is."""
        ...
