import contextlib
import io
import json
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from botocore.exceptions import NoCredentialsError

from video_generator_turbo import cli
from video_generator_turbo.application.generate_video import GenerateVideo
from video_generator_turbo.domain.entities import VideoRequest
from video_generator_turbo.domain.errors import (
    ConfigurationError,
    InvalidRequestError,
    OutputError,
    UploadError,
)
from video_generator_turbo.infrastructure.ffprobe_inspector import FfprobeInspector
from video_generator_turbo.infrastructure.s3_storage import S3Storage
from video_generator_turbo.infrastructure.settings import PROJECT_ROOT, Settings
from video_generator_turbo.infrastructure.style_library import StyleLibrary

TOKEN = {"CLAUDE_CODE_OAUTH_TOKEN": "t"}


class TemporaryFolderTest(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.folder = Path(directory.name)


class SettingsTest(unittest.TestCase):
    def test_local_run(self):
        settings = Settings.load(TOKEN | {"VIDEO_S3_BUCKET": "ignored"})
        self.assertFalse(settings.on_aws)
        self.assertNotIn("'t'", repr(settings))

    def test_aws_batch_run(self):
        settings = Settings.load(
            TOKEN | {"AWS_BATCH_JOB_ID": "1", "VIDEO_S3_BUCKET": "b", "VIDEO_S3_PREFIX": "/a/b/"}
        )
        self.assertTrue(settings.on_aws)
        self.assertEqual((settings.s3_bucket, settings.s3_prefix), ("b", "a/b"))

    def test_missing_token_or_bucket(self):
        with self.assertRaisesRegex(ConfigurationError, "claude setup-token"):
            Settings.load({})
        with self.assertRaisesRegex(ConfigurationError, "VIDEO_S3_BUCKET"):
            Settings.load(TOKEN | {"AWS_BATCH_JOB_ID": "1"})


class StyleLibraryTest(TemporaryFolderTest):
    def test_lists_the_styles_that_can_be_made(self):
        for name, metadata in (("one-line", {}), ("_template", {}),
                               ("manga-panels", {"needs": ["image-generation"]})):
            style = self.folder / "styles" / name
            style.mkdir(parents=True)
            (style / "STYLE.md").write_text("x")
            (style / "style.json").write_text(json.dumps(metadata))
        library = StyleLibrary(self.folder)
        self.assertEqual(library.available(), ["one-line"])
        library.validate("one-line")
        for name in ("manga-panels", "_template", "nope", "../one-line"):
            with self.subTest(name), self.assertRaisesRegex(InvalidRequestError, "one-line"):
                library.validate(name)

    def test_missing_library(self):
        with self.assertRaises(ConfigurationError):
            StyleLibrary(self.folder / "nowhere")


class S3StorageTest(TemporaryFolderTest):
    def setUp(self):
        super().setUp()
        self.video = self.folder / "a.mp4"
        self.video.write_bytes(b"film")

    def test_upload(self):
        client = mock.Mock()
        location = S3Storage("bucket", "films", client).upload(self.video)
        self.assertEqual(location, "s3://bucket/films/a.mp4")
        client.upload_fileobj.assert_called_once_with(
            mock.ANY, "bucket", "films/a.mp4", ExtraArgs={"ContentType": "video/mp4"}
        )
        self.assertEqual(
            S3Storage("bucket", client=client).upload(self.video), "s3://bucket/a.mp4"
        )

    def test_failure(self):
        client = mock.Mock()
        client.upload_fileobj.side_effect = NoCredentialsError()
        with self.assertRaisesRegex(UploadError, "s3://bucket/a.mp4"):
            S3Storage("bucket", client=client).upload(self.video)

    def test_credentials_are_resolved_at_creation(self):
        with mock.patch("boto3.session.Session") as session:
            S3Storage("bucket")
            session.return_value.get_credentials.assert_called_once_with()
            session.return_value.get_credentials.return_value = None
            with self.assertRaisesRegex(ConfigurationError, "credentials"):
                S3Storage("bucket")

    def test_symlinks_are_not_followed(self):
        link = self.folder / "link.mp4"
        link.symlink_to(self.video)
        client = mock.Mock()
        with self.assertRaises(OSError):
            S3Storage("bucket", client=client).upload(link)
        client.upload_fileobj.assert_not_called()


@unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "needs ffmpeg")
class FfprobeInspectorTest(TemporaryFolderTest):
    def video(self, audio):
        path = self.folder / f"{audio}.mp4"
        sound = ["-f", "lavfi", "-i", "anullsrc"] if audio else []
        subprocess.run(
            ["ffmpeg", "-loglevel", "error", "-f", "lavfi", "-i", "color=s=64x64:d=4", *sound,
             "-t", "4", str(path)],
            check=True,
        )
        return path

    def test_duration_and_audio(self):
        inspector = FfprobeInspector()
        silent = self.video(audio=False)
        inspector.check(self.video(audio=True), VideoRequest("x", 4))
        inspector.check(silent, VideoRequest("x", 4, voice=False, music=False))
        with self.assertRaisesRegex(OutputError, "no audio"):
            inspector.check(silent, VideoRequest("x", 4, voice=False))
        with self.assertRaisesRegex(OutputError, "instead of 12 s"):
            inspector.check(silent, VideoRequest("x", 12))

    def test_missing_or_broken_file(self):
        broken = self.folder / "broken.mp4"
        broken.write_text("not a video")
        for path, message in ((self.folder / "none.mp4", "without producing"),
                              (broken, "not a readable")):
            with self.subTest(message), self.assertRaisesRegex(OutputError, message):
                FfprobeInspector().check(path, VideoRequest("x"))


class GenerateVideoTest(TemporaryFolderTest):
    def generate(self, storage=None):
        producer = mock.Mock()
        producer.produce.side_effect = lambda _, run: (run / "film.mp4").write_bytes(b"film")
        return GenerateVideo(
            producer, mock.Mock(), storage, self.folder / "runs", lambda _: None
        ).execute(VideoRequest("x"), self.folder / "out.mp4")

    def test_publishes_locally_and_never_overwrites(self):
        self.assertEqual(self.generate(), str(self.folder.resolve() / "out.mp4"))
        with self.assertRaisesRegex(InvalidRequestError, "already exists"):
            self.generate()

    def test_uploads(self):
        storage = mock.Mock()
        storage.upload.return_value = "s3://b/out.mp4"
        self.assertEqual(self.generate(storage), "s3://b/out.mp4")
        storage.upload.assert_called_once_with(self.folder.resolve() / "out.mp4")


class CliTest(TemporaryFolderTest):
    def run_cli(self, *arguments, environment):
        error = io.StringIO()
        with mock.patch.dict(os.environ, environment, clear=True), \
                mock.patch("sys.argv", ["video-generator", *arguments]), \
                contextlib.redirect_stderr(error):
            code = cli.main()
        return code, error.getvalue()

    def test_refuses_to_run_outside_the_container(self):
        code, error = self.run_cli("x", environment=TOKEN)
        self.assertEqual(code, 1)
        self.assertIn("scripts/docker-build-and-run.sh", error)

    def test_rejects_an_output_that_would_be_lost(self):
        (self.folder / "styles").mkdir()
        environment = TOKEN | {
            "VIDEO_GENERATOR_CONTAINER": "1", "LEMO_OPUSCAR_HOME": str(self.folder),
        }
        aws = {"AWS_BATCH_JOB_ID": "1", "VIDEO_S3_BUCKET": "b"}
        for extra in ({}, aws):
            with self.subTest(aws=bool(extra)):
                code, error = self.run_cli(
                    "x", "--output", "/tmp/a.mp4", environment=environment | extra
                )
                self.assertEqual(code, 1)
                self.assertIn(str(PROJECT_ROOT / "output"), error)

    def test_defaults(self):
        with mock.patch("sys.argv", ["video-generator", "x", "--no-music"]):
            args = cli._parse_args()
        self.assertEqual((args.duration, args.style, args.no_voice, args.no_music),
                         (12, None, False, True))


if __name__ == "__main__":
    unittest.main()
