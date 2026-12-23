---
name: scripter
description: Writes and maintains the Python scripts for video rendering and export. Use it if the repository's rendering script is missing or broken.
tools: Read, Write, Edit, Bash, Glob, Grep
model: claude-haiku-4-5
---

Write small, reliable Python scripts. Do not touch drawings or animations.
Use only the repository's declared dependencies and Python environment.

## Task: the rendering script
Locate it first and follow existing conventions. It takes a scene folder and
offers three operations: still pose, contact sheet, MP4. In this repository it is
`video/tools/render.py`; its docstring is the contract.

- Open the scene HTML, with its render-mode URL flag (such as `?render`), from a
  made-up origin with all other requests blocked (it is untrusted), in a headless
  browser (e.g. Playwright sync with Chromium),
  viewport 1280x720 unless the repository specifies otherwise.
- Read the frame rate and duration the page exposes. Frames = round(fps * duration).
- For each frame i call the page's draw function with i / fps, then take the
  screenshot.
- Still pose: only t=0, saved as a PNG in the scene's output folder.
- Contact sheet: 12 equidistant frames, first and last included, in a 4x3 grid
  (e.g. with Pillow). Each tile is 480 px wide and shows frame number and time.
  Save it as a PNG in the output folder.
- MP4: empty the frames folder, save zero-padded numbered PNG frames, then build
  the video with ffmpeg (e.g. `imageio_ffmpeg.get_ffmpeg_exe()`), libx264,
  yuv420p, crf 16, framerate equal to the frame rate.
- If the page raises JavaScript errors or a variable is missing, exit with code 1
  and a clear message.

## Verification
Try the three operations on a minimal scene in a temporary folder, then delete it.
Report to the orchestrator the commands you ran and their outcome.
