import os
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import dotenv_values

from video_generator_turbo.domain.errors import ConfigurationError

ENV_FILE = Path(__file__).resolve().parents[3] / ".env"


@dataclass(frozen=True)
class Settings:
    claude_api_key: str = field(repr=False)
    hf_token: str = field(repr=False)

    @classmethod
    def load(cls) -> "Settings":
        file_values = dotenv_values(ENV_FILE, interpolate=False)
        return cls(
            claude_api_key=cls._read("CLAUDE_API_KEY", file_values),
            hf_token=cls._read("HF_TOKEN", file_values),
        )

    @staticmethod
    def _read(name: str, file_values: dict[str, str | None]) -> str:
        value = (os.environ.get(name) or file_values.get(name) or "").strip()
        if not value:
            raise ConfigurationError(f"{name} is missing: set it in {ENV_FILE}")
        # HTTP libraries quote an invalid header value, here the secret, in their errors.
        if not (value.isascii() and value.isprintable()):
            raise ConfigurationError(f"{name} contains invalid characters.")
        return value
