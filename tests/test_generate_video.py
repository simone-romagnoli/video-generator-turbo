import json
import subprocess
import tempfile
import unittest
from pathlib import Path

import imageio_ffmpeg

from video_generator_turbo.application.generate_video import GenerateVideo
from video_generator_turbo.domain.entities import Speech, TimedText, VideoRequest
from video_generator_turbo.domain.errors import (
    AnimationError,
    InvalidRequestError,
    NarrationError,
)
from video_generator_turbo.infrastructure.ffmpeg_renderer import FfmpegRenderer

FFMPEG = imageio_ffmpeg.get_ffmpeg_exe()


def ffmpeg(*arguments):
    return subprocess.run([FFMPEG, "-y", *arguments], capture_output=True, text=True, check=True)


class FakeAnimator:
    def __init__(self, video=True, narration="un cane starnutisce"):
        self.video = video
        self.narration = narration

    def animate(self, request, run_dir):
        (run_dir / "out").mkdir()
        if self.video:
            source = "color=c=orange:s=1280x720:r=12:d=1"
            ffmpeg("-f", "lavfi", "-i", source, "-pix_fmt", "yuv420p", str(run_dir / "out/video.mp4"))
        if self.narration:
            (run_dir / "narration.json").write_text(json.dumps({"narration": self.narration}))


class FakeSynthesizer:
    """A voice lasting 2 s whatever the rate: longer than the video."""

    def synthesize(self, text, voice, rate, destination):
        ffmpeg("-f", "lavfi", "-i", "sine=d=2", str(destination))
        return Speech(audio=destination, words=[TimedText(text, 0, 2)])


class GenerateVideoTest(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.folder = Path(directory.name)
        self.output = self.folder / "result.mp4"

    def run_case(self, animator, voiceover=True, subtitles=True):
        request = VideoRequest("un cane", 1, "it", "voice", voiceover, subtitles)
        GenerateVideo(
            animator, FakeSynthesizer(), FfmpegRenderer(), self.folder / "runs", lambda _: None
        ).execute(request, self.output)

    def probe(self):
        return ffmpeg("-i", str(self.output), "-f", "null", "-").stderr

    def test_long_voice_holds_the_last_frame(self):
        self.run_case(FakeAnimator())
        self.assertIn("Duration: 00:00:02.0", self.probe())
        self.assertIn("Audio:", self.probe())

    def test_subtitles_without_voice(self):
        self.run_case(FakeAnimator(), voiceover=False)
        self.assertIn("Duration: 00:00:01.00", self.probe())
        self.assertNotIn("Audio:", self.probe())
        self.assertTrue(list(self.folder.glob("runs/*/out/subtitles.ass")))

    def test_voice_without_subtitles(self):
        self.run_case(FakeAnimator(), subtitles=False)
        self.assertIn("Audio:", self.probe())
        self.assertFalse(list(self.folder.glob("runs/*/out/subtitles.ass")))

    def test_silent_video_is_published_as_is(self):
        self.run_case(FakeAnimator(narration=""), voiceover=False, subtitles=False)
        self.assertNotIn("Audio:", self.probe())

    def test_output_name_is_sanitized_for_the_run_folder(self):
        self.output = self.folder / "my video; $(x) (1).mp4"
        self.run_case(FakeAnimator(), voiceover=False, subtitles=False)
        (run_dir,) = self.folder.glob("runs/*")
        self.assertRegex(run_dir.name, r"^my-video-x-1-\w+$")

    def test_failure_after_the_animation_reports_the_silent_video(self):
        with self.assertRaises(NarrationError) as raised:
            self.run_case(FakeAnimator(narration="parola " * 20))
        self.assertIn("video.mp4", " ".join(raised.exception.__notes__))

    def test_short_video_word_limit_has_a_floor(self):
        request = VideoRequest("x", 1, "it", "v", True, True)
        narration = "uno " * 8
        self.assertEqual(request.parse_narration(json.dumps({"narration": narration})), narration.strip())

    def test_long_voice_is_retried_faster(self):
        rates = []

        class Synthesizer:
            def synthesize(self, text, voice, rate, destination):
                rates.append(rate)
                return Speech(audio=destination, words=[TimedText(text, 0, 6 if rate == 0 else 4)])

        request = VideoRequest("x", 5, "it", "v", True, True)
        use_case = GenerateVideo(None, Synthesizer(), None, self.folder, lambda _: None)
        speech = use_case._speak("testo", request, self.folder / "voice.mp3")
        self.assertEqual(speech.duration, 4)
        self.assertEqual(rates[0], 0)
        self.assertGreater(rates[1], rates[0])

    def test_missing_video(self):
        with self.assertRaises(AnimationError):
            self.run_case(FakeAnimator(video=False))
        self.assertFalse(self.output.exists())

    def test_narration_too_long(self):
        with self.assertRaises(NarrationError):
            self.run_case(FakeAnimator(narration="parola " * 20))
        self.assertFalse(self.output.exists())

    def test_existing_output_is_not_overwritten(self):
        self.output.write_bytes(b"keep")
        with self.assertRaises(InvalidRequestError):
            self.run_case(FakeAnimator())
        self.assertEqual(self.output.read_bytes(), b"keep")


if __name__ == "__main__":
    unittest.main()
