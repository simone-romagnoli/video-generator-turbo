import json
from pathlib import Path

from video_generator_turbo.domain.errors import ConfigurationError, InvalidRequestError


class StyleLibrary:
    """The styles of the lemo-opuscar library installed at `root`."""

    def __init__(self, root: Path) -> None:
        self._styles = root / "styles"
        if not self._styles.is_dir():
            raise ConfigurationError(f"The lemo-opuscar library was not found at {root}.")

    def available(self) -> list[str]:
        return sorted(
            style.parent.name
            for style in self._styles.glob("*/STYLE.md")
            if not style.parent.name.startswith("_") and not self._needs_images(style.parent)
        )

    def validate(self, style: str) -> None:
        if style not in self.available():
            raise InvalidRequestError(
                f"Unknown or unsupported style '{style}'. "
                f"Choose one of: {', '.join(self.available())}."
            )

    @staticmethod
    def _needs_images(folder: Path) -> bool:
        metadata = folder / "style.json"
        if not metadata.is_file():
            return False
        return "image-generation" in json.loads(metadata.read_text("utf-8")).get("needs", [])
