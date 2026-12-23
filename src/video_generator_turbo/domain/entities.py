import json
from dataclasses import dataclass
from pathlib import Path

from video_generator_turbo.domain.errors import InvalidRequestError, NarrationError

MIN_DURATION = 1.0
MAX_DURATION = 60.0
WORDS_PER_SECOND = 2.3
# Very short videos still get room for a sentence.
MIN_WORD_LIMIT = 8
MAX_SUBTITLE_WORDS = 4
MAX_SUBTITLE_CHARS = 24


@dataclass(frozen=True)
class VideoRequest:
    prompt: str
    duration: float
    language: str
    voice: str
    voiceover: bool
    subtitles: bool
    style: str = "simple"

    def __post_init__(self) -> None:
        if not self.prompt.strip():
            raise InvalidRequestError("The prompt must not be empty.")
        # Written so that NaN is rejected too.
        if not MIN_DURATION <= self.duration <= MAX_DURATION:
            raise InvalidRequestError(
                f"The duration must be between {MIN_DURATION:g} and {MAX_DURATION:g} seconds."
            )

    @property
    def needs_narration(self) -> bool:
        return self.voiceover or self.subtitles

    @property
    def narration_words(self) -> int:
        return round(self.duration * WORDS_PER_SECOND)

    def parse_narration(self, content: str) -> str:
        """Validate the narration file written by Claude."""
        try:
            narration = json.loads(content)["narration"].strip()
        except (ValueError, KeyError, TypeError, AttributeError):
            raise NarrationError('The narration file must be {"narration": "..."}.') from None
        # Twice the requested length: a slightly long text is handled by the voice speed.
        limit = max(MIN_WORD_LIMIT, 2 * self.narration_words)
        if not 0 < len(narration.split()) <= limit:
            raise NarrationError(f"The narration must have from 1 to {limit} words.")
        return narration


@dataclass(frozen=True)
class TimedText:
    text: str
    start: float
    end: float


@dataclass(frozen=True)
class Speech:
    audio: Path | None
    words: list[TimedText]

    @classmethod
    def silent(cls, text: str, duration: float) -> "Speech":
        """Spread the words evenly, for subtitles without a voice."""
        words = text.split()
        step = duration / len(words)
        return cls(
            audio=None,
            words=[TimedText(word, i * step, (i + 1) * step) for i, word in enumerate(words)],
        )

    @property
    def duration(self) -> float:
        """End of the last spoken word, ignoring the silence that follows it."""
        return self.words[-1].end

    def subtitles(self) -> list[TimedText]:
        """Group the words into short captions."""
        groups: list[list[TimedText]] = []
        for word in self.words:
            if groups and self._fits(groups[-1], word):
                groups[-1].append(word)
            else:
                groups.append([word])
        return [
            TimedText(
                text=" ".join(word.text for word in group),
                start=group[0].start,
                end=group[-1].end,
            )
            for group in groups
        ]

    @staticmethod
    def _fits(group: list[TimedText], word: TimedText) -> bool:
        text = " ".join([*(item.text for item in group), word.text])
        return len(group) < MAX_SUBTITLE_WORDS and len(text) <= MAX_SUBTITLE_CHARS
