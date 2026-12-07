from collections.abc import Iterator
from pathlib import Path

import numpy as np
import soundfile as sf
from numpy.typing import NDArray

from .types import SAMPLE_RATE, AppError


def pause_cut(samples: NDArray[np.float32]) -> int:
    hop = SAMPLE_RATE // 100
    tail = samples[int(len(samples) * 0.6) :]
    frames = tail[: len(tail) // hop * hop].reshape(-1, hop)
    energy = np.einsum("ij,ij->i", frames, frames) / hop
    db = 10 * np.log10(energy + 1e-12)
    quiet = db < max(np.percentile(db, 10) + 8, np.percentile(db, 95) - 35)
    edges = np.flatnonzero(np.diff(quiet, prepend=False, append=False))
    starts, ends = edges[::2], edges[1::2]
    if len(starts) and (lengths := ends - starts).max() >= 25:
        i = lengths.argmax()
        center = (starts[i] + ends[i]) // 2
    else:
        center = np.convolve(db, np.ones(20) / 20, mode="valid").argmin() + 10
    return int(len(samples) * 0.6) + int(center) * hop


def chunks(audio: sf.SoundFile, seconds: int) -> Iterator[tuple[int, NDArray[np.float32]]]:
    if audio.samplerate != SAMPLE_RATE or audio.channels != 1 or audio.frames == 0:
        raise AppError("invalid_media")
    if not 5 <= seconds <= 30:
        raise ValueError("Chunk length must be between 5 and 30 seconds")
    limit = seconds * SAMPLE_RATE
    start = 0
    while start < audio.frames:
        samples = audio.read(limit, dtype="float32")
        if not len(samples):
            raise AppError("invalid_media")
        if start + len(samples) < audio.frames:
            samples = samples[:pause_cut(samples)]
            audio.seek(start + len(samples))
        yield start, samples
        start += len(samples)


def open_audio(path: Path) -> sf.SoundFile:
    try:
        return sf.SoundFile(str(path))
    except sf.SoundFileError as exc:
        raise AppError("invalid_media") from exc
