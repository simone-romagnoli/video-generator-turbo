import re
from pathlib import Path

import edge_tts

from video_generator_turbo.domain.entities import Speech, TimedText
from video_generator_turbo.domain.errors import InvalidRequestError, SpeechError

DEFAULT_VOICES = {"it": "it-IT-IsabellaNeural"}
# edge-tts reports times in units of 100 nanoseconds.
TICKS_PER_SECOND = 10_000_000


class EdgeSpeechSynthesizer:
    @staticmethod
    def resolve_voice(language: str, voice: str | None) -> str:
        voice = voice or DEFAULT_VOICES.get(language)
        if voice is None:
            raise InvalidRequestError(
                f"No default voice for language '{language}': choose one with --voice "
                "(list them with: uv run edge-tts --list-voices)."
            )
        if not re.fullmatch(r"[a-z]{2,}-[A-Z]{2,}-.+Neural", voice):
            raise InvalidRequestError(
                f"Invalid voice '{voice}': expected a name like it-IT-IsabellaNeural."
            )
        return voice

    def synthesize(self, text: str, voice: str, rate: int, destination: Path) -> Speech:
        audio = bytearray()
        words: list[TimedText] = []
        try:
            stream = edge_tts.Communicate(
                text, voice, rate=f"{rate:+d}%", boundary="WordBoundary"
            ).stream_sync()
            for chunk in stream:
                if chunk["type"] == "audio":
                    audio += chunk["data"]
                else:
                    start = chunk["offset"] / TICKS_PER_SECOND
                    end = start + chunk["duration"] / TICKS_PER_SECOND
                    words.append(TimedText(chunk["text"], start, end))
        # The service is unofficial and fails with edge-tts, aiohttp and socket errors.
        except Exception as error:
            raise SpeechError(
                f"The edge-tts voice service failed with voice '{voice}': {error}"
            ) from error
        if not words:
            raise SpeechError(f"edge-tts returned no speech timings for voice '{voice}'.")
        destination.write_bytes(audio)
        return Speech(audio=destination, words=words)
