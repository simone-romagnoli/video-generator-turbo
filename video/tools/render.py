"""Render the scene in FOLDER/scena.html to FOLDER/out/.

    python render.py pose  FOLDER   # out/posa.png   (t = 0)
    python render.py sheet FOLDER   # out/foglio.png (12 frames, 4x3)
    python render.py video FOLDER   # out/video.mp4

The page must define window.FPS, window.DURATION (seconds) and window.draw(t).
It is opened with the ?render flag and cannot load anything: no network, no files.
"""

import argparse
import io
import math
import shutil
import subprocess
import sys
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

import imageio_ffmpeg
from PIL import Image, ImageDraw, ImageFont
from playwright.sync_api import Error as PlaywrightError
from playwright.sync_api import Page, sync_playwright

WIDTH, HEIGHT = 1280, 720
TILE_WIDTH, TILE_HEIGHT = 480, 270
COLUMNS, ROWS = 4, 3
MAX_FRAMES = 3600
# The scene is served from a made-up http origin, so that the page cannot reach file:// URLs.
SCENE_URL = "http://scene.invalid/?render"
CSP = "default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; img-src data:; font-src data:"


class SceneError(Exception):
    pass


@contextmanager
def open_scene(scene: Path) -> Iterator[tuple[Page, list[str], int, float]]:
    """Yield the loaded page, its JavaScript errors, the frame count and the fps."""
    html = scene.read_bytes()
    errors: list[str] = []
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(chromium_sandbox=True)
        context = browser.new_context(viewport={"width": WIDTH, "height": HEIGHT})

        def serve(route):
            if route.request.url == SCENE_URL:
                route.fulfill(
                    body=html,
                    content_type="text/html; charset=utf-8",
                    headers={"Content-Security-Policy": CSP},
                )
            else:
                route.abort()

        context.route("**/*", serve)
        page = context.new_page()
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.goto(SCENE_URL)
        check(errors)
        fps, duration, draw = page.evaluate("[window.FPS, window.DURATION, typeof window.draw]")
        for name, value in (("FPS", fps), ("DURATION", duration)):
            if not isinstance(value, (int, float)) or not 0 < value < math.inf:
                raise SceneError(f"window.{name} must be a positive number, got {value!r}")
        if draw != "function":
            raise SceneError("window.draw(t) is missing")
        frames = round(fps * duration)
        if not 1 <= frames <= MAX_FRAMES:
            raise SceneError(f"FPS * DURATION gives {frames} frames, allowed: 1-{MAX_FRAMES}")
        yield page, errors, frames, fps
        browser.close()


def check(errors: list[str]) -> None:
    if errors:
        raise SceneError("JavaScript error in the page: " + "; ".join(errors[:5]))


def shoot(page: Page, errors: list[str], t: float) -> bytes:
    page.evaluate("t => window.draw(t)", t)
    png = page.screenshot(animations="disabled")
    check(errors)
    return png


def render(mode: str, folder: Path) -> Path:
    out = folder / "out"
    with open_scene(folder / "scena.html") as (page, errors, frames, fps):
        out.mkdir(exist_ok=True)
        if mode == "pose":
            target = out / "posa.png"
            target.write_bytes(shoot(page, errors, 0))
        elif mode == "sheet":
            target = out / "foglio.png"
            sheet = Image.new("RGB", (TILE_WIDTH * COLUMNS, TILE_HEIGHT * ROWS), "white")
            font = ImageFont.load_default(20)
            for cell in range(COLUMNS * ROWS):
                frame = round(cell * (frames - 1) / (COLUMNS * ROWS - 1))
                tile = Image.open(io.BytesIO(shoot(page, errors, frame / fps))).convert("RGB")
                tile = tile.resize((TILE_WIDTH, TILE_HEIGHT))
                pen = ImageDraw.Draw(tile)
                label = f"#{frame}  {frame / fps:.2f}s"
                pen.rectangle(pen.textbbox((8, 6), label, font=font), fill="black")
                pen.text((8, 6), label, font=font, fill="white")
                left, top = cell % COLUMNS * TILE_WIDTH, cell // COLUMNS * TILE_HEIGHT
                sheet.paste(tile, (left, top))
            sheet.save(target)
        else:
            target = out / "video.mp4"
            frames_dir = out / "frames"
            shutil.rmtree(frames_dir, ignore_errors=True)
            frames_dir.mkdir()
            for frame in range(frames):
                (frames_dir / f"{frame:05d}.png").write_bytes(shoot(page, errors, frame / fps))
            # Encoded aside and then moved, so a failure never leaves a partial video.
            partial = out / "partial.mp4"
            command = [imageio_ffmpeg.get_ffmpeg_exe(), "-y", "-loglevel", "error"]
            command += ["-framerate", str(fps), "-i", str(frames_dir / "%05d.png")]
            command += ["-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "16", str(partial)]
            subprocess.run(command, check=True)
            partial.replace(target)
    return target


def main() -> int:
    parser = argparse.ArgumentParser(description="Render an SVG cartoon scene.")
    parser.add_argument("mode", choices=["pose", "sheet", "video"])
    parser.add_argument("folder", type=Path, help="folder containing scena.html")
    args = parser.parse_args()
    try:
        target = render(args.mode, args.folder.resolve())
    except (SceneError, PlaywrightError, OSError, subprocess.CalledProcessError) as error:
        print(f"Error: {error}", file=sys.stderr)
        return 1
    print(target)
    return 0


if __name__ == "__main__":
    sys.exit(main())
