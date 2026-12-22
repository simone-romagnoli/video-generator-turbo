import subprocess
from pathlib import Path

import imageio_ffmpeg

from video_generator_turbo.domain.entities import TimedText
from video_generator_turbo.domain.errors import RenderError

FPS = 24
SUBTITLES_FILE = "subtitles.ass"

# MarginV keeps the text above the buttons and captions of the short-video apps.
ASS_HEADER = """\
[Script Info]
ScriptType: v4.00+
PlayResX: 832
PlayResY: 1472
WrapStyle: 0

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, \
Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, \
Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Default,Arial,76,&H00FFFFFF,&H00FFFFFF,&H00000000,&H00000000,\
-1,0,0,0,100,100,0,0,1,6,0,2,60,60,340,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
# Braces and backslashes start formatting commands in ASS.
ASS_ESCAPES = str.maketrans({"{": "(", "}": ")", "\\": "/", "\n": " "})


class FfmpegRenderer:
    def __init__(self) -> None:
        try:
            self._ffmpeg = imageio_ffmpeg.get_ffmpeg_exe()
        except RuntimeError as error:
            raise RenderError(f"ffmpeg is not available: {error}") from error

    def render(
        self,
        clips: list[Path],
        voices: list[Path],
        scene_duration: float,
        subtitles: list[TimedText],
        destination: Path,
    ) -> None:
        work_dir = destination.parent
        if subtitles:
            (work_dir / SUBTITLES_FILE).write_text(self._to_ass(subtitles), encoding="utf-8")

        inputs = [argument for path in [*clips, *voices] for argument in ("-i", str(path))]
        result = subprocess.run(
            [
                self._ffmpeg, "-hide_banner", "-loglevel", "error", "-nostdin", "-y",
                *inputs,
                "-filter_complex", self._filters(len(clips), scene_duration, bool(subtitles)),
                "-map", "[video]", "-map", "[audio]",
                "-t", f"{scene_duration * len(clips):.3f}",
                "-c:v", "libx264", "-crf", "18", "-pix_fmt", "yuv420p",
                "-c:a", "aac", "-b:a", "192k",
                "-movflags", "+faststart",
                str(destination),
            ],
            # The subtitles filter gets a bare file name, so no path needs escaping.
            cwd=work_dir,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        if result.returncode != 0:
            details = result.stderr.strip().splitlines()[-3:]
            raise RenderError("ffmpeg failed: " + " | ".join(details))

    @staticmethod
    def _filters(scene_count: int, scene_duration: float, has_subtitles: bool) -> str:
        length = f"{scene_duration:.3f}"
        # Repeats the last frame when a clip is shorter than its scene.
        hold = "tpad=stop_mode=clone:stop_duration=1"
        chains: list[str] = []
        for index in range(scene_count):
            chains.append(
                f"[{index}:v]fps={FPS},{hold},trim=duration={length},setpts=PTS-STARTPTS[v{index}]"
            )
            chains.append(
                f"[{scene_count + index}:a]aresample=48000,apad=whole_dur={length},"
                f"atrim=duration={length},asetpts=PTS-STARTPTS[a{index}]"
            )
        pairs = "".join(f"[v{index}][a{index}]" for index in range(scene_count))
        chains.append(f"{pairs}concat=n={scene_count}:v=1:a=1[joined][audio]")
        burn = f",subtitles={SUBTITLES_FILE}" if has_subtitles else ""
        chains.append(f"[joined]{hold}{burn}[video]")
        return ";".join(chains)

    @classmethod
    def _to_ass(cls, subtitles: list[TimedText]) -> str:
        return ASS_HEADER + "".join(
            f"Dialogue: 0,{cls._timestamp(subtitle.start)},{cls._timestamp(subtitle.end)},"
            f"Default,,0,0,0,,{subtitle.text.translate(ASS_ESCAPES)}\n"
            for subtitle in subtitles
        )

    @staticmethod
    def _timestamp(seconds: float) -> str:
        centiseconds = round(seconds * 100)
        minutes, centiseconds = divmod(centiseconds, 6000)
        return f"{minutes // 60}:{minutes % 60:02d}:{centiseconds / 100:05.2f}"
