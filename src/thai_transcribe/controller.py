from collections.abc import Callable, Iterable
from pathlib import Path

from PySide6.QtCore import QObject, Signal, Slot

from .config import Preferences
from .core import audio_processor, exporter, model_manager
from .core.job_queue import Job, JobQueue
from .core.pipeline import Pipeline
from .core.types import MediaInfo, Mode, Progress, Segment
from .workers import Work


class Controller(QObject):
    activity = Signal(str)
    idle = Signal()
    progress = Signal(object)
    changed = Signal(object)
    partial = Signal(object, object)
    notice = Signal(str)
    exported = Signal(object, object)

    def __init__(self) -> None:
        super().__init__()
        self.queue = JobQueue()
        self.pipeline = Pipeline()
        self.worker: Work | None = None
        self.task = ""
        self.batch: tuple[Preferences, Path | None, tuple[str, ...]] | None = None
        self.preview_job: Job | None = None
        self.export_job: Job | None = None

    @property
    def busy(self) -> bool:
        return self.worker is not None

    def add(self, paths: Iterable[Path]) -> list[Job]:
        return [self.queue.add(path) for path in paths]

    def remove(self, job: Job) -> None:
        self.queue.remove(job)

    def _run(self, kind: str, action: Callable[[Work], object]) -> None:
        if self.worker is not None:
            raise RuntimeError("Worker already running")
        worker = self.worker = Work(action)
        self.task = kind
        worker.progress.connect(self.progress)
        worker.media.connect(self._media)
        worker.partial.connect(self._partial)
        worker.published.connect(self._published)
        worker.succeeded.connect(self._success)
        worker.failed.connect(self._failure)
        worker.cancelled.connect(self._cancelled)
        worker.finished.connect(self._finished)
        self.activity.emit(kind)
        worker.start()

    def preview(self, job: Job, preferences: Preferences) -> None:
        if self.busy or job.info is not None:
            return
        self.preview_job = job

        def action(work: Work) -> MediaInfo:
            _, ffprobe = audio_processor.tools(preferences.ffmpeg_dir)
            return audio_processor.probe(job.path, ffprobe, work.cancel_event)

        self._run("probing", action)

    def start(self, preferences: Preferences, destination: Path | None,
              formats: tuple[str, ...]) -> None:
        self.batch = preferences, destination, formats
        self._next()

    def _next(self) -> None:
        if self.batch is None:
            self.idle.emit()
            return
        job = self.queue.start_next()
        if job is None:
            self.batch = None
            self.idle.emit()
            return
        preferences, destination, formats = self.batch
        job.pending_formats = formats
        self.changed.emit(job)

        def action(work: Work) -> list[Path]:
            return self.pipeline.run(
                job.path, preferences.model_dir, preferences.mode, preferences.threads,
                preferences.chunk_seconds, preferences.ffmpeg_dir, destination, formats,
                preferences.keep_wav, work.cancel_event, work.progress.emit,
                work.media.emit, work.partial.emit, published=work.published.emit,
            )

        self._run("working", action)

    def download(self, path: Path, modes: tuple[Mode, ...]) -> None:
        self._run("checking_download", lambda work: model_manager.download(
            path, modes, work.cancel_event, work.progress.emit))

    def export(self, job: Job, destination: Path, formats: tuple[str, ...]) -> None:
        self.export_job = job
        job.pending_formats = formats
        segments = list(job.segments)

        def action(work: Work) -> list[Path]:
            text = "\n".join(segment.text for segment in segments)
            work.progress.emit(Progress("exporting", 0, len(formats)))
            outputs = []
            for index, kind in enumerate(formats, start=1):
                outputs.append(exporter.transcript(
                    destination / f"{job.path.stem}.{kind}", kind, segments, text, work.cancel_event))
                work.published.emit(outputs[-1])
                work.progress.emit(Progress("exporting", index, len(formats)))
            return outputs

        self._run("exporting", action)

    def cancel(self) -> None:
        self.batch = None
        if self.worker is not None:
            self.worker.cancel()

    @Slot(object)
    def _media(self, info: MediaInfo) -> None:
        if (job := self.queue.active) is not None:
            job.info = info
            self.changed.emit(job)

    @Slot(object)
    def _partial(self, segment: Segment) -> None:
        if (job := self.queue.active) is not None:
            job.segments.append(segment)
            self.partial.emit(job, segment)

    @Slot(object)
    def _published(self, path: Path) -> None:
        job = self.queue.active or self.export_job
        if job is not None:
            job.output.append(path)
            kind = path.suffix[1:]
            job.pending_formats = tuple(fmt for fmt in job.pending_formats if fmt != kind)
            self.exported.emit(job, [path])

    @Slot(object)
    def _success(self, result) -> None:
        if (job := self.queue.active) is not None:
            self.queue.finish("done")
            self.changed.emit(job)
        elif self.task == "probing" and self.preview_job is not None:
            self.preview_job.info = result
            self.changed.emit(self.preview_job)
        elif self.task == "checking_download":
            self.notice.emit("download_done")

    @Slot(str)
    def _failure(self, code: str) -> None:
        if (job := self.queue.active) is not None:
            self.queue.finish("failed", code)
            self.changed.emit(job)
            if code in {"model_invalid", "model_loading_failed", "ffmpeg_missing", "disk_space", "memory"}:
                self.batch = None
        elif self.task == "probing" and self.preview_job is not None:
            self.preview_job.error = code
            self.changed.emit(self.preview_job)
            return
        self.notice.emit(code)

    @Slot()
    def _cancelled(self) -> None:
        if (job := self.queue.active) is not None:
            self.queue.finish("cancelled")
            self.changed.emit(job)
        self.notice.emit("cancelled")

    @Slot()
    def _finished(self) -> None:
        if self.worker is not None:
            self.worker.deleteLater()
        self.worker = self.preview_job = self.export_job = None
        self.task = ""
        self._next()
