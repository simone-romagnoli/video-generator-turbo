import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import imageio_ffmpeg
from PIL import Image

RENDER = Path(__file__).resolve().parents[1] / "video" / "tools" / "render.py"

SCENE = """<!DOCTYPE html>
<body style="margin:0"><svg width="1280" height="720"><rect id="box" width="100" height="100"/></svg>
<script>
window.FPS = 12;
window.DURATION = 1;
window.draw = (t) => document.getElementById("box").setAttribute("x", t * 1000);
EXTRA
</script></body>
"""


class RenderTest(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.folder = Path(directory.name)

    def render(self, mode, extra=""):
        (self.folder / "scena.html").write_text(SCENE.replace("EXTRA", extra), encoding="utf-8")
        return subprocess.run(
            [sys.executable, str(RENDER), mode, str(self.folder)], capture_output=True, text=True
        )

    def test_pose_sheet_and_video(self):
        for mode in ("pose", "sheet", "video"):
            result = self.render(mode)
            self.assertEqual(result.returncode, 0, result.stderr)
        out = self.folder / "out"
        self.assertEqual(Image.open(out / "posa.png").size, (1280, 720))
        self.assertEqual(Image.open(out / "foglio.png").size, (1920, 810))
        probe = subprocess.run(
            [imageio_ffmpeg.get_ffmpeg_exe(), "-i", str(out / "video.mp4"), "-f", "null", "-"],
            capture_output=True,
            text=True,
        ).stderr
        self.assertIn("1280x720", probe)
        self.assertIn("12 fps", probe)
        self.assertIn("frame=   12", probe)

    def test_page_cannot_load_anything(self):
        (self.folder / "secret.txt").write_text("secret")
        secret = (self.folder / "secret.txt").as_uri()
        # Fails the render only if one of the requests succeeds.
        extra = f"""
        for (const url of ["https://example.com/", "{secret}"]) {{
          fetch(url).then(() => setTimeout(() => {{ throw new Error("loaded " + url) }}), () => {{}});
        }}
        window.draw = () => new Promise((done) => setTimeout(done, 300));
        """
        result = self.render("pose", extra)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_javascript_error_and_missing_global(self):
        for extra, message in (("boom();", "boom"), ("delete window.draw;", "window.draw")):
            result = self.render("pose", extra)
            self.assertEqual(result.returncode, 1)
            self.assertIn(message, result.stderr)


if __name__ == "__main__":
    unittest.main()
