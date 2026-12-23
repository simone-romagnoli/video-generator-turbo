import subprocess
from pathlib import Path

import imageio_ffmpeg

from video_generator_turbo.domain.entities import TimedText
from video_generator_turbo.domain.errors import RenderError

SUBTITLES_FILE = "subtitles.ass"

ASS_HEADER = """\
[Script Info]
ScriptType: v4.00+
PlayResX: 1280
PlayResY: 720
WrapStyle: 0

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, \
Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, \
Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Default,Arial,48,&H00FFFFFF,&H00FFFFFF,&H00000000,&H00000000,\
-1,0,0,0,100,100,0,0,1,4,0,2,60,60,40,1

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
        video: Path,
        voice: Path | None,
        duration: float,
        subtitles: list[TimedText],
        destination: Path,
    ) -> None:
        work_dir = destination.parent
        if subtitles:
            (work_dir / SUBTITLES_FILE).write_text(self._to_ass(subtitles), encoding="utf-8")

        length = f"{duration:.3f}"
        # Repeats the last frame when the video is shorter than the voice.
        filters = f"[0:v]tpad=stop_mode=clone:stop_duration={length},trim=duration={length}"
        if subtitles:
            filters += f",subtitles={SUBTITLES_FILE}"
        filters += "[video]"
        audio: list[str] = []
        if voice:
            filters += f";[1:a]aresample=48000,apad=whole_dur={length},atrim=duration={length}[audio]"
            audio = ["-map", "[audio]", "-c:a", "aac", "-b:a", "192k"]

        result = subprocess.run(
            [
                self._ffmpeg, "-hide_banner", "-loglevel", "error", "-nostdin", "-y",
                "-i", str(video),
                *(["-i", str(voice)] if voice else []),
                "-filter_complex", filters,
                "-map", "[video]", *audio,
                "-c:v", "libx264", "-crf", "18", "-pix_fmt", "yuv420p",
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
