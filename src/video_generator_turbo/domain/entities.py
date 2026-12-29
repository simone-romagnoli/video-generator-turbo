from dataclasses import dataclass

from video_generator_turbo.domain.errors import InvalidRequestError

MIN_DURATION = 1.0
MAX_DURATION = 60.0
DEFAULT_DURATION = 12.0


@dataclass(frozen=True)
class VideoRequest:
    prompt: str
    duration: float = DEFAULT_DURATION
    # None: the director chooses.
    style: str | None = None
    voice: bool = True
    subtitles: bool = True
    music: bool = True

    def __post_init__(self) -> None:
        if not self.prompt.strip():
            raise InvalidRequestError("The prompt must not be empty.")
        # Written so that NaN is rejected too.
        if not MIN_DURATION <= self.duration <= MAX_DURATION:
            raise InvalidRequestError(
                f"The duration must be between {MIN_DURATION:g} and {MAX_DURATION:g} seconds."
            )
