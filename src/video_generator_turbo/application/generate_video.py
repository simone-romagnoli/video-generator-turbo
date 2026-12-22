import math
import shutil
import tempfile
from collections.abc import Callable
from pathlib import Path

from video_generator_turbo.application.ports import (
    ClipGenerator,
    ScriptWriter,
    SpeechSynthesizer,
    VideoRenderer,
)
from video_generator_turbo.domain.entities import Scene, Speech, VideoRequest
from video_generator_turbo.domain.errors import (
    InvalidRequestError,
    SpeechError,
    VideoGeneratorError,
)

MAX_SPEECH_RATE = 50
# Extra speed on every new attempt, because the voice does not follow the rate exactly.
SPEECH_RATE_MARGIN = 5


class GenerateVideo:
    def __init__(
        self,
        script_writer: ScriptWriter,
        speech_synthesizer: SpeechSynthesizer,
        clip_generator: ClipGenerator,
        renderer: VideoRenderer,
        report: Callable[[str], None],
    ) -> None:
        self._script_writer = script_writer
        self._speech_synthesizer = speech_synthesizer
        self._clip_generator = clip_generator
        self._renderer = renderer
        self._report = report

    def execute(self, request: VideoRequest, destination: Path) -> None:
        destination = destination.resolve()
        work_dir = self._create_work_dir(destination)

        clips: list[Path] = []
        try:
            self._report("Writing the script...")
            scenes = self._script_writer.write(request)
            for scene in scenes:
                self._report(f"  {scene.narration}")

            # The voice comes before the clips: a failure here must not cost any GPU quota.
            self._report("Generating the voice-over...")
            speeches = [
                self._speak(scene, request, work_dir / f"voice-{number}.mp3")
                for number, scene in enumerate(scenes, start=1)
            ]

            for number, scene in enumerate(scenes, start=1):
                self._report(f"Generating clip {number}/{len(scenes)} (it can take minutes)...")
                clip = work_dir / f"clip-{number}.mp4"
                self._clip_generator.generate(scene.visual_prompt, request.scene_duration, clip)
                clips.append(clip)

            self._report("Rendering the video...")
            self._render(request, clips, speeches, work_dir, destination)
        except (VideoGeneratorError, OSError, KeyboardInterrupt) as error:
            if clips:
                error.add_note(f"The clips already generated are in {work_dir}")
            else:
                shutil.rmtree(work_dir, ignore_errors=True)
            raise
        self._report(f"Clips and voice-over kept in {work_dir}")

    @staticmethod
    def _create_work_dir(destination: Path) -> Path:
        if destination.suffix.lower() != ".mp4":
            raise InvalidRequestError("The output file must have the .mp4 extension.")
        if destination.exists():
            raise InvalidRequestError(f"The output file already exists: {destination}")
        destination.parent.mkdir(parents=True, exist_ok=True)
        return Path(tempfile.mkdtemp(prefix=f"{destination.stem}-", dir=destination.parent))

    def _speak(self, scene: Scene, request: VideoRequest, audio: Path) -> Speech:
        target = request.scene_duration
        rate = 0
        while True:
            speech = self._speech_synthesizer.synthesize(
                scene.narration, request.voice, rate, audio
            )
            if speech.duration <= target:
                return speech
            if rate == MAX_SPEECH_RATE:
                raise SpeechError(
                    f"The voice-over lasts {speech.duration:.1f}s even at +{rate}% speed, "
                    f"but the scene lasts {target:.1f}s. Try again or use a longer --duration."
                )
            needed = math.ceil((100 + rate) * speech.duration / target) - 100
            rate = min(MAX_SPEECH_RATE, needed + SPEECH_RATE_MARGIN)

    def _render(
        self,
        request: VideoRequest,
        clips: list[Path],
        speeches: list[Speech],
        work_dir: Path,
        destination: Path,
    ) -> None:
        subtitles = [
            subtitle
            for index, speech in enumerate(speeches)
            for subtitle in speech.subtitles(offset=index * request.scene_duration)
        ]
        # Rendered aside and then moved, so a failure never leaves a partial final video.
        rendered = work_dir / "video.mp4"
        self._renderer.render(
            clips,
            [speech.audio for speech in speeches],
            request.scene_duration,
            subtitles if request.subtitles else [],
            rendered,
        )
        shutil.move(rendered, destination)
