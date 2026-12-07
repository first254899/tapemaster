import json
import os
from collections.abc import Callable, Iterable
from dataclasses import asdict
from pathlib import Path
from tempfile import NamedTemporaryFile
from threading import Event
from typing import BinaryIO

from .types import Segment, check_cancel

FORMATS = ("txt", "json", "srt", "vtt")


def _timestamp(seconds: float, decimal: str) -> str:
    minutes, ms = divmod(round(seconds * 1000), 60_000)
    hours, minutes = divmod(minutes, 60)
    seconds, ms = divmod(ms, 1000)
    return f"{hours:02}:{minutes:02}:{seconds:02}{decimal}{ms:03}"


def _lines(kind: str, segments: list[Segment], text: str) -> Iterable[str]:
    if kind == "txt":
        yield text + "\n"
        return
    if kind == "json":
        yield '{"timestamp_type":"segment_estimate","segments":[\n'
        for i, segment in enumerate(segments):
            yield (",\n" if i else "") + json.dumps(asdict(segment), ensure_ascii=False)
        yield "\n]}\n"
        return
    if kind == "vtt":
        yield "WEBVTT\n\nNOTE Segment-level estimates\n\n"
    separator = "," if kind == "srt" else "."
    index = 0
    for segment in segments:
        body = segment.text.strip()
        if not body or round(segment.start * 1000) >= round(segment.end * 1000):
            continue
        index += 1
        if kind == "vtt":
            body = body.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
        body = "\n".join(line for line in body.splitlines() if line.strip())
        yield (f"{index}\n{_timestamp(segment.start, separator)} --> "
               f"{_timestamp(segment.end, separator)}\n{body}\n\n")


def _publish(target: Path, write: Callable[[BinaryIO], None], cancel: Event) -> Path:
    # The completed file is published exclusively so concurrent jobs cannot clobber it.
    temp = None
    try:
        with NamedTemporaryFile(dir=target.parent, prefix=".thai-transcribe-", delete=False) as out:
            temp = Path(out.name)
            write(out)
        index = 1
        while True:
            check_cancel(cancel)
            candidate = target if index == 1 else target.with_stem(f"{target.stem} ({index})")
            try:
                if os.name == "nt":
                    temp.rename(candidate)
                else:
                    os.link(temp, candidate)
                return candidate
            except FileExistsError:
                index += 1
    finally:
        if temp is not None:
            temp.unlink(missing_ok=True)


def transcript(path: Path, kind: str, segments: list[Segment], text: str, cancel: Event) -> Path:
    if kind not in FORMATS:
        raise ValueError(kind)

    def write(out: BinaryIO) -> None:
        for line in _lines(kind, segments, text):
            check_cancel(cancel)
            out.write(line.encode("utf-8"))

    return _publish(path, write, cancel)


def converted_wav(path: Path, source: Path, cancel: Event,
                  progress: Callable[[int, int], None]) -> Path:
    size = source.stat().st_size

    def write(out: BinaryIO) -> None:
        count = 0
        with source.open("rb") as stream:
            while block := stream.read(1024 * 1024):
                check_cancel(cancel)
                count += out.write(block)
                progress(count, size)

    return _publish(path, write, cancel)
