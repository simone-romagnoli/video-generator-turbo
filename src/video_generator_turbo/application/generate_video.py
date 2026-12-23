import math
import re
import shutil
import tempfile
from collections.abc import Callable
from pathlib import Path

from video_generator_turbo.application.ports import Animator, SpeechSynthesizer, VideoRenderer
from video_generator_turbo.domain.entities import Speech, VideoRequest
from video_generator_turbo.domain.errors import (
    AnimationError,
    InvalidRequestError,
    VideoGeneratorError,
)

MAX_SPEECH_RATE = 50
# Extra speed on every new attempt, because the voice does not follow the rate exactly.
SPEECH_RATE_MARGIN = 5


class GenerateVideo:
    def __init__(
        self,
        animator: Animator,
        speech_synthesizer: SpeechSynthesizer,
        renderer: VideoRenderer,
        runs_dir: Path,
        report: Callable[[str], None],
    ) -> None:
        self._animator = animator
        self._speech_synthesizer = speech_synthesizer
        self._renderer = renderer
        self._runs_dir = runs_dir
        self._report = report

    def execute(self, request: VideoRequest, destination: Path) -> None:
        destination = destination.resolve()
        if destination.suffix.lower() != ".mp4":
            raise InvalidRequestError("The output file must have the .mp4 extension.")
        if destination.exists():
            raise InvalidRequestError(f"The output file already exists: {destination}")
        destination.parent.mkdir(parents=True, exist_ok=True)
        self._runs_dir.mkdir(parents=True, exist_ok=True)
        # The folder name ends up in the commands Claude may run: keep it plain.
        prefix = re.sub(r"[^\w-]+", "-", destination.stem).strip("-")[:40] + "-"
        run_dir = Path(tempfile.mkdtemp(prefix=prefix, dir=self._runs_dir))
        self._report(f"Run folder: {run_dir}")

        # The run folder is kept even on failure: what is in it has been paid for.
        video = run_dir / "out" / "video.mp4"
        try:
            self._animator.animate(request, run_dir)
            self._check(video)
            final = video
            if request.needs_narration:
                final = self._add_narration(request, run_dir, video)
            self._publish(final, destination)
        except (VideoGeneratorError, OSError, KeyboardInterrupt) as error:
            error.add_note(f"What was generated is in {run_dir}")
            if video.is_file():
                error.add_note(f"The video without voice and subtitles is {video}")
            raise

    def _add_narration(self, request: VideoRequest, run_dir: Path, video: Path) -> Path:
        narration_file = run_dir / "narration.json"
        self._check(narration_file)
        narration = request.parse_narration(narration_file.read_text(encoding="utf-8"))
        if request.voiceover:
            self._report("Generating the voice-over...")
            speech = self._speak(narration, request, run_dir / "out" / "voice.mp3")
        else:
            speech = Speech.silent(narration, request.duration)
        self._report("Adding voice and subtitles...")
        final = run_dir / "out" / "final.mp4"
        self._renderer.render(
            video,
            speech.audio,
            # Never cuts the voice: a long one holds the last frame.
            max(request.duration, speech.duration),
            speech.subtitles() if request.subtitles else [],
            final,
        )
        self._check(final)
        return final

    def _speak(self, narration: str, request: VideoRequest, audio: Path) -> Speech:
        rate = 0
        while True:
            speech = self._speech_synthesizer.synthesize(narration, request.voice, rate, audio)
            if speech.duration <= request.duration or rate == MAX_SPEECH_RATE:
                return speech
            needed = math.ceil((100 + rate) * speech.duration / request.duration) - 100
            rate = min(MAX_SPEECH_RATE, needed + SPEECH_RATE_MARGIN)

    @staticmethod
    def _check(file: Path) -> None:
        if not file.is_file() or file.stat().st_size == 0:
            raise AnimationError(f"The run ended without producing {file.name}.")

    @staticmethod
    def _publish(video: Path, destination: Path) -> None:
        # Exclusive mode: a file created during the long run is not overwritten either.
        with video.open("rb") as source, destination.open("xb") as target:
            try:
                shutil.copyfileobj(source, target)
            except BaseException:
                destination.unlink()
                raise
