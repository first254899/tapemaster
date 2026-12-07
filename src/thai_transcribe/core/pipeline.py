import logging
from collections.abc import Callable
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
from time import perf_counter

from . import audio_processor, exporter, model_manager, segmentation
from .asr_engine import EdgeEngine
from .types import SAMPLE_RATE, AppError, MediaInfo, Mode, Progress, Segment, check_cancel

log = logging.getLogger(__name__)


class Pipeline:
    def __init__(self) -> None:
        self.engine: EdgeEngine | None = None
        self.key: tuple | None = None

    def run(self, path: Path, root: Path, mode: Mode, threads: int, chunk_seconds: int,
            ffmpeg_folder: str, destination: Path | None, formats: tuple[str, ...],
            keep_wav: bool, cancel: Event, progress: Callable[[Progress], None],
            media: Callable[[MediaInfo], None], partial: Callable[[Segment], None],
            *, published: Callable[[Path], None] = lambda path: None) -> list[Path]:
        progress(Progress("probing"))
        ffmpeg, ffprobe = audio_processor.tools(ffmpeg_folder)
        info = audio_processor.probe(path, ffprobe, cancel)
        media(info)
        folder = model_manager.model_folder(root)
        try:
            signature = tuple(
                ((file := folder / name).stat().st_mtime_ns, file.stat().st_size)
                for name in model_manager.files(mode)
            )
        except OSError as exc:
            raise AppError("model_invalid") from exc
        key = (folder.resolve(), mode, threads, signature)
        if self.key != key:
            self.engine = self.key = None
            model_manager.verify(root, mode, cancel, progress)
            progress(Progress("loading", audio=info.seconds))
            try:
                self.engine = EdgeEngine(folder, mode, threads, cancel)
            except (ValueError, RuntimeError, OSError) as exc:
                raise AppError("model_loading_failed") from exc
            self.key = key
        with TemporaryDirectory(prefix="thai-transcribe-") as temporary:
            audio = Path(temporary) / "audio.wav"
            audio_processor.convert(info, audio, ffmpeg, cancel, progress)
            results = []
            inference = 0.0
            with segmentation.open_audio(audio) as reader:
                total = reader.frames / SAMPLE_RATE
                progress(Progress("transcribing", 0, total, total))
                for start, samples in segmentation.chunks(reader, chunk_seconds):
                    check_cancel(cancel)
                    begin = perf_counter()
                    text = self.engine.transcribe(samples, cancel).strip()
                    inference += perf_counter() - begin
                    check_cancel(cancel)
                    end = (start + len(samples)) / SAMPLE_RATE
                    segment = Segment(start / SAMPLE_RATE, end, text)
                    results.append(segment)
                    partial(segment)
                    progress(Progress("transcribing", end, total, total, inference))
            log.info("transcription_completed mode=%s threads=%s audio_s=%.3f inference_s=%.3f",
                     mode, threads, total, inference)
            outputs = []
            if destination is not None:
                if formats:
                    progress(Progress("exporting", 0, len(formats)))
                    text = "\n".join(segment.text for segment in results)
                    for index, kind in enumerate(formats, start=1):
                        outputs.append(exporter.transcript(
                            destination / f"{path.stem}.{kind}", kind, results, text, cancel))
                        published(outputs[-1])
                        progress(Progress("exporting", index, len(formats)))
                if keep_wav:
                    progress(Progress("saving_wav", 0, audio.stat().st_size))
                    outputs.append(exporter.converted_wav(
                        destination / f"{path.stem}.wav", audio, cancel,
                        lambda done, size: progress(Progress("saving_wav", done, size))))
                    published(outputs[-1])
            return outputs
