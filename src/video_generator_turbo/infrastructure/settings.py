import os
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import dotenv_values

from video_generator_turbo.domain.errors import ConfigurationError

PROJECT_ROOT = Path(__file__).resolve().parents[3]
ENV_FILE = PROJECT_ROOT / ".env"


@dataclass(frozen=True)
class Settings:
    claude_oauth_token: str = field(repr=False)

    @classmethod
    def load(cls) -> "Settings":
        file_values = dotenv_values(ENV_FILE, interpolate=False)
        return cls(
            claude_oauth_token=cls._read("CLAUDE_CODE_OAUTH_TOKEN", file_values),
        )

    @staticmethod
    def _read(name: str, file_values: dict[str, str | None]) -> str:
        value = (os.environ.get(name) or file_values.get(name) or "").strip()
        if not value:
            raise ConfigurationError(
                f"{name} is missing: create it with `claude setup-token` and set it in {ENV_FILE}"
            )
        # HTTP libraries quote an invalid header value, here the secret, in their errors.
        if not (value.isascii() and value.isprintable()):
            raise ConfigurationError(f"{name} contains invalid characters.")
        return value
