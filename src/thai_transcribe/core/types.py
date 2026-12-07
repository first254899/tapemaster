from dataclasses import dataclass
from pathlib import Path
from threading import Event
from typing import Literal

Mode = Literal["tdt", "ctc"]
SAMPLE_RATE = 16_000
MEDIA_EXTENSIONS = frozenset("mp4 mkv mov avi webm mp3 wav flac m4a aac ogg".split())


class AppError(Exception):
    """A message safe to display, with diagnostic details for the log."""


class Cancelled(Exception):
    """The requested operation stopped at a safe boundary."""


def check_cancel(cancel: Event) -> None:
    if cancel.is_set():
        raise Cancelled


@dataclass(frozen=True)
class MediaInfo:
    path: Path
    seconds: float | None
    size: int
    codec: str
    rate: int
    channels: int


@dataclass(frozen=True)
class Segment:
    start: float
    end: float
    text: str


@dataclass(frozen=True)
class Progress:
    stage: str
    done: float = 0
    total: float | None = None
    audio: float | None = None
    inference: float = 0
