import os
import subprocess
import tempfile
import unittest
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"


class DockerScriptsTest(unittest.TestCase):
    def call(self, script, image_exists=True):
        with tempfile.TemporaryDirectory() as folder:
            # Stands in for `docker`: logs the subcommand.
            fake = Path(folder) / "docker"
            fake.write_text(
                f'#!/bin/sh\necho "$1" >> {folder}/log\n'
                f'[ "$1" != image ] || exit {0 if image_exists else 1}\n'
            )
            fake.chmod(0o755)
            result = subprocess.run(
                [SCRIPTS / script, "a prompt"],
                # With a token set, the scripts do not read .env.
                env={"PATH": f"{folder}:{os.environ['PATH']}", "CLAUDE_CODE_OAUTH_TOKEN": "t"},
                capture_output=True,
                text=True,
            )
            return result, (Path(folder) / "log").read_text().split()

    def test_each_script_does_its_part(self):
        for script, commands in (
            ("docker-build.sh", ["build"]),
            ("docker-run.sh", ["image", "run"]),
            ("docker-build-and-run.sh", ["build", "image", "run"]),
        ):
            with self.subTest(script):
                result, log = self.call(script)
                self.assertEqual((result.returncode, log), (0, commands))

    def test_run_without_an_image(self):
        result, log = self.call("docker-run.sh", image_exists=False)
        self.assertEqual((result.returncode, log), (1, ["image"]))
        self.assertIn("scripts/docker-build.sh", result.stderr)


if __name__ == "__main__":
    unittest.main()
