import json
import math
import os
import shutil
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path
from tempfile import TemporaryDirectory, TemporaryFile
from threading import Event

from .types import MEDIA_EXTENSIONS, SAMPLE_RATE, AppError, MediaInfo, Progress, check_cancel


def tools(configured: str = "") -> tuple[str, str]:
    names = ("ffmpeg.exe", "ffprobe.exe") if os.name == "nt" else ("ffmpeg", "ffprobe")
    root = Path(getattr(sys, "_MEIPASS", Path(sys.executable).parent))
    for folder in ([Path(configured)] if configured else [root / "ffmpeg"]):
        paths = tuple(str((folder / name).resolve()) for name in names)
        if all(Path(path).is_file() for path in paths):
            return paths
    if not configured:
        ffmpeg, ffprobe = (shutil.which(name) for name in names)
        if ffmpeg and ffprobe:
            return ffmpeg, ffprobe
    raise AppError("ffmpeg_missing")


def _spawn(args: list[str], **kwargs) -> subprocess.Popen:
    return subprocess.Popen(
        args,
        stdin=subprocess.DEVNULL,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        **kwargs,
    )


def probe(path: Path, ffprobe: str, cancel: Event) -> MediaInfo:
    check_cancel(cancel)
    if path.suffix.lower()[1:] not in MEDIA_EXTENSIONS:
        raise AppError("unsupported")
    if not path.is_file():
        raise AppError("missing_media")
    with _spawn(
        [ffprobe, "-v", "error", "-select_streams", "a:0", "-show_entries",
         "stream=codec_name,sample_rate,channels,duration:format=duration",
         "-of", "json", "-protocol_whitelist", "file,crypto,data", str(path.resolve())],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    ) as process:
        try:
            while True:
                check_cancel(cancel)
                try:
                    output, error = process.communicate(timeout=0.15)
                    break
                except subprocess.TimeoutExpired:
                    continue
        finally:
            if process.poll() is None:
                process.kill()
                process.communicate()
    if process.returncode:
        raise AppError("invalid_media", error.decode("utf-8", "replace"))
    info = json.loads(output)
    streams = info.get("streams", [])
    if not streams:
        raise AppError("no_audio")
    audio = streams[0]
    seconds = None
    for value in (audio.get("duration"), info.get("format", {}).get("duration")):
        try:
            candidate = float(value)
        except (TypeError, ValueError):
            continue
        if candidate > 0 and math.isfinite(candidate):
            seconds = candidate
            break
    return MediaInfo(path, seconds, path.stat().st_size, audio.get("codec_name", "?"),
                     int(audio.get("sample_rate") or 0), int(audio.get("channels") or 0))


def convert(info: MediaInfo, target: Path, ffmpeg: str, cancel: Event,
            progress: Callable[[Progress], None]) -> None:
    check_cancel(cancel)
    duration = info.seconds
    if duration and shutil.disk_usage(target.parent).free < duration * SAMPLE_RATE * 2:
        raise AppError("disk_space")
    progress(Progress("converting", total=duration, audio=duration))
    check_cancel(cancel)
    with TemporaryDirectory(prefix="ffmpeg-progress-", dir=target.parent) as temporary:
        _convert(info, target, ffmpeg, Path(temporary) / "progress.txt", cancel, progress)


def _convert(info: MediaInfo, target: Path, ffmpeg: str, progress_path: Path, cancel: Event,
             progress: Callable[[Progress], None]) -> None:
    duration = info.seconds
    converted = 0.0
    with TemporaryFile() as diagnostic, progress_path.open("wb") as updates, _spawn(
        [ffmpeg, "-nostdin", "-y", "-v", "error", "-xerror", "-progress", "pipe:1",
         "-protocol_whitelist", "file,crypto,data", "-i", str(info.path.resolve()),
         "-map", "0:a:0", "-vn", "-ac", "1", "-ar", str(SAMPLE_RATE),
         "-c:a", "pcm_s16le", "-rf64", "auto", "-f", "wav", str(target.resolve())],
        stdout=updates, stderr=diagnostic,
    ) as process:
        try:
            with progress_path.open("rb") as records:
                while True:
                    check_cancel(cancel)
                    finished = process.poll() is not None
                    offset = records.tell()
                    for line in records:
                        if not line.endswith(b"\n"):
                            records.seek(offset)
                            break
                        offset += len(line)
                        if line.startswith(b"out_time_us=") and (value := line[12:].strip()).isdigit():
                            converted = int(value) / 1e6
                            progress(Progress("converting", converted, duration, duration))
                    if finished:
                        break
                    cancel.wait(0.1)
        finally:
            if process.poll() is None:
                process.kill()
                process.wait()
        if process.returncode:
            diagnostic.seek(0, os.SEEK_END)
            diagnostic.seek(max(0, diagnostic.tell() - 8192))
            error = diagnostic.read().decode("utf-8", "replace")
            raise AppError("disk_space" if "no space" in error.lower() else "invalid_media", error)
    check_cancel(cancel)
    progress(Progress("converting", converted, converted or None, converted or duration))
