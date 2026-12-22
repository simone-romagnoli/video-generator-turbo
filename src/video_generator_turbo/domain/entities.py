import math
from dataclasses import dataclass
from pathlib import Path

from video_generator_turbo.domain.errors import InvalidRequestError

MIN_DURATION = 1.0
MAX_DURATION = 60.0
MAX_SCENE_DURATION = 5.0
WORDS_PER_SECOND = 2.3
MAX_SUBTITLE_WORDS = 4
MAX_SUBTITLE_CHARS = 24


@dataclass(frozen=True)
class VideoRequest:
    topic: str
    duration: float
    language: str
    voice: str
    subtitles: bool

    def __post_init__(self) -> None:
        if not self.topic.strip():
            raise InvalidRequestError("The topic must not be empty.")
        # Written so that NaN is rejected too.
        if not MIN_DURATION <= self.duration <= MAX_DURATION:
            raise InvalidRequestError(
                f"The duration must be between {MIN_DURATION:g} and {MAX_DURATION:g} seconds."
            )

    @property
    def scene_count(self) -> int:
        return math.ceil(self.duration / MAX_SCENE_DURATION)

    @property
    def scene_duration(self) -> float:
        return self.duration / self.scene_count

    @property
    def words_per_scene(self) -> int:
        return round(self.scene_duration * WORDS_PER_SECOND)


@dataclass(frozen=True)
class Scene:
    narration: str
    visual_prompt: str


@dataclass(frozen=True)
class TimedText:
    text: str
    start: float
    end: float


@dataclass(frozen=True)
class Speech:
    audio: Path
    words: list[TimedText]

    @property
    def duration(self) -> float:
        """End of the last spoken word, ignoring the silence that follows it."""
        return self.words[-1].end

    def subtitles(self, offset: float) -> list[TimedText]:
        """Group the words into short captions, shifted by `offset` seconds."""
        groups: list[list[TimedText]] = []
        for word in self.words:
            if groups and self._fits(groups[-1], word):
                groups[-1].append(word)
            else:
                groups.append([word])
        return [
            TimedText(
                text=" ".join(word.text for word in group),
                start=offset + group[0].start,
                end=offset + group[-1].end,
            )
            for group in groups
        ]

    @staticmethod
    def _fits(group: list[TimedText], word: TimedText) -> bool:
        text = " ".join([*(item.text for item in group), word.text])
        return len(group) < MAX_SUBTITLE_WORDS and len(text) <= MAX_SUBTITLE_CHARS
