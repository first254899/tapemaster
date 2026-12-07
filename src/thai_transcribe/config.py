import os
from dataclasses import dataclass
from pathlib import Path
from typing import cast

from PySide6.QtCore import QSettings

from .core.types import Mode

DATA_DIR = Path(os.environ.get("LOCALAPPDATA", Path.home() / ".local" / "share")) / "ThaiTranscribe"
LOG_DIR = DATA_DIR / "logs"


@dataclass(frozen=True)
class Preferences:
    language: str = "th"
    theme: str = "light"
    mode: Mode = "tdt"
    threads: int = min(4, max(1, (os.cpu_count() or 2) - 1))
    chunk_seconds: int = 30
    font_size: int = 14
    keep_wav: bool = False
    model_dir: Path = DATA_DIR / "models"
    ffmpeg_dir: str = ""

    @classmethod
    def load(cls, settings: QSettings) -> "Preferences":
        default = cls()

        def number(key: str, minimum: int, maximum: int) -> int:
            try:
                return min(maximum, max(minimum, int(settings.value(key, getattr(default, key)))))
            except (ValueError, TypeError):
                return getattr(default, key)

        def choice(key: str, options: tuple[str, ...]) -> str:
            value = settings.value(key, getattr(default, key), type=str)
            return value if value in options else getattr(default, key)

        return cls(
            language=choice("language", ("th", "en")),
            theme=choice("theme", ("light", "dark")),
            mode=cast(Mode, choice("mode", ("tdt", "ctc"))),
            threads=number("threads", 1, max(1, os.cpu_count() or 1)),
            chunk_seconds=number("chunk_seconds", 5, 30),
            font_size=number("font_size", 10, 32),
            keep_wav=settings.value("keep_wav", False, type=bool),
            model_dir=Path(settings.value("model_dir", str(default.model_dir), type=str)
                           or default.model_dir),
            ffmpeg_dir=settings.value("ffmpeg_dir", "", type=str),
        )

    def save(self, settings: QSettings) -> None:
        for key, value in vars(self).items():
            settings.setValue(key, str(value) if isinstance(value, Path) else value)
        settings.sync()
