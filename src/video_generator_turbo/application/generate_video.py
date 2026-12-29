import os
import re
import shutil
import tempfile
from collections.abc import Callable
from pathlib import Path

from video_generator_turbo.application.ports import Inspector, Producer, Storage
from video_generator_turbo.domain.entities import VideoRequest
from video_generator_turbo.domain.errors import InvalidRequestError, VideoGeneratorError


class GenerateVideo:
    def __init__(
        self,
        producer: Producer,
        inspector: Inspector,
        storage: Storage | None,
        runs_dir: Path,
        report: Callable[[str], None],
    ) -> None:
        self._producer = producer
        self._inspector = inspector
        self._storage = storage
        self._runs_dir = runs_dir
        self._report = report

    def execute(self, request: VideoRequest, destination: Path) -> str:
        """Make the video and return where it ended up."""
        destination = destination.resolve()
        if destination.suffix.lower() != ".mp4":
            raise InvalidRequestError("The output file must have the .mp4 extension.")
        if destination.exists():
            raise InvalidRequestError(f"The output file already exists: {destination}")
        destination.parent.mkdir(parents=True, exist_ok=True)
        self._runs_dir.mkdir(parents=True, exist_ok=True)
        # The folder name ends up in shell commands and page URLs: keep it plain.
        prefix = re.sub(r"[^\w-]+", "-", destination.stem).strip("-")[:40] + "-"
        run_dir = Path(tempfile.mkdtemp(prefix=prefix, dir=self._runs_dir))
        self._report(f"Run folder: {run_dir}")

        # The run folder is kept even on failure: what is in it has been paid for.
        video = run_dir / "film.mp4"
        try:
            self._producer.produce(request, run_dir)
            self._inspector.check(video, request)
            self._publish(video, destination)
            return self._storage.upload(destination) if self._storage else str(destination)
        except (VideoGeneratorError, OSError, KeyboardInterrupt) as error:
            error.add_note(f"What was generated is in {run_dir}")
            raise

    @staticmethod
    def _publish(video: Path, destination: Path) -> None:
        # Exclusive mode: a file created during the long run is not overwritten either.
        # No symlinks: the agents wrote this path and must not point it at another file.
        opener = lambda path, flags: os.open(path, flags | os.O_NOFOLLOW)
        with open(video, "rb", opener=opener) as source, destination.open("xb") as target:
            try:
                shutil.copyfileobj(source, target)
            except BaseException:
                destination.unlink()
                raise
