from dataclasses import replace
from pathlib import Path
from time import monotonic

from PySide6.QtCore import QSettings, Qt, QTimer
from PySide6.QtGui import QAction, QKeySequence
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QDialog,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QMainWindow,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QSizePolicy,
    QSplitter,
    QToolBar,
    QVBoxLayout,
    QWidget,
)

from .. import __version__
from ..config import Preferences
from ..controller import Controller
from ..core import audio_processor, exporter, model_manager
from ..core.job_queue import Job
from ..core.types import MEDIA_EXTENSIONS, AppError, Progress, Segment
from .dialogs import ModelDialog, SettingsDialog, output_destination
from .strings import clock, label
from .theme import apply_theme
from .transcript_editor import TranscriptEditor


class MainWindow(QMainWindow):
    def __init__(self, settings: QSettings, controller: Controller | None = None) -> None:
        super().__init__()
        self.settings = settings
        self.preferences = Preferences.load(settings)
        self.controller = controller or Controller()
        self.selected: Job | None = None
        self.dirty: set[Job] = set()
        self.closing = False
        self.cancelling = False
        self.started = self.stage_started = 0.0
        self.current_progress = Progress("ready")
        self.setWindowTitle("Thai Transcribe")
        self.setMinimumSize(800, 600)
        self.resize(1100, 760)
        self.setAcceptDrops(True)

        self.toolbar = QToolBar()
        self.toolbar.setMovable(False)
        self.addToolBar(self.toolbar)
        self.actions = {}
        for key, callback in (("add", self.pick_files), ("model", self.model_dialog),
                              ("settings", self.settings_dialog), ("about", self.about)):
            action = QAction(self)
            action.triggered.connect(callback)
            self.toolbar.addAction(action)
            self.actions[key] = action
        self.actions["add"].setShortcut(QKeySequence.StandardKey.Open)

        central = QWidget()
        layout = QVBoxLayout(central)
        layout.setContentsMargins(20, 14, 20, 16)
        layout.setSpacing(10)
        self.setCentralWidget(central)
        self.drop = QPushButton()
        self.drop.setObjectName("drop")
        self.drop.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.drop.clicked.connect(self.pick_files)
        layout.addWidget(self.drop)
        self.media_info = QLabel()
        self.media_info.setWordWrap(True)
        self.media_info.setTextFormat(Qt.TextFormat.PlainText)
        self.media_info.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        layout.addWidget(self.media_info)

        controls = QHBoxLayout()
        self.mode = QComboBox()
        self.mode.addItem("", "tdt")
        self.mode.addItem("", "ctc")
        self.mode.setCurrentIndex(self.mode.findData(self.preferences.mode))
        self.mode.currentIndexChanged.connect(self.mode_changed)
        self.start = QPushButton()
        self.start.setObjectName("primary")
        self.start.clicked.connect(self.start_queue)
        self.cancel = QPushButton()
        self.cancel.clicked.connect(self.cancel_work)
        controls.addWidget(self.mode)
        controls.addStretch()
        controls.addWidget(self.start)
        controls.addWidget(self.cancel)
        layout.addLayout(controls)
        self.progress = QProgressBar()
        self.progress.setTextVisible(False)
        layout.addWidget(self.progress)
        self.metrics = QLabel()
        self.metrics.setWordWrap(True)
        self.metrics.setTextFormat(Qt.TextFormat.PlainText)
        layout.addWidget(self.metrics)

        splitter = QSplitter(Qt.Orientation.Horizontal)
        splitter.setChildrenCollapsible(False)
        queue_panel = QFrame()
        queue_panel.setMinimumWidth(180)
        queue_layout = QVBoxLayout(queue_panel)
        queue_layout.setContentsMargins(0, 0, 12, 0)
        self.queue_label = QLabel()
        self.queue_label.setProperty("role", "section")
        self.queue_list = QListWidget()
        self.queue_list.setUniformItemSizes(True)
        self.queue_list.setWordWrap(True)
        self.queue_list.currentRowChanged.connect(self.selection_changed)
        self.remove = QPushButton()
        self.remove.clicked.connect(self.remove_selected)
        queue_layout.addWidget(self.queue_label)
        queue_layout.addWidget(self.queue_list, 1)
        queue_layout.addWidget(self.remove)
        self.editor = TranscriptEditor()
        self.editor.copy_requested.connect(self.copy)
        self.editor.export_requested.connect(self.export)
        self.editor.edited.connect(self.transcript_edited)
        splitter.addWidget(queue_panel)
        splitter.addWidget(self.editor)
        splitter.setSizes([240, 800])
        splitter.setStretchFactor(1, 1)
        layout.addWidget(splitter, 1)
        self.statusBar().setSizeGripEnabled(True)

        self.controller.activity.connect(self.activity)
        self.controller.progress.connect(self.progress_changed)
        self.controller.idle.connect(self.idle)
        self.controller.changed.connect(self.job_changed)
        self.controller.partial.connect(self.partial)
        self.controller.notice.connect(self.notice)
        self.controller.exported.connect(self.exported)
        self.timer = QTimer(self)
        self.timer.setInterval(300)
        self.timer.timeout.connect(self.refresh_metrics)
        self.translate()

    def tr_text(self, key: str, **values) -> str:
        return label(self.preferences.language, key, **values)

    def translate(self) -> None:
        tr = self.tr_text
        for key, action in self.actions.items():
            action.setText(tr(key))
        for widget, key in ((self.drop, "drop"), (self.queue_label, "queue"),
                            (self.remove, "remove"), (self.start, "start"), (self.cancel, "cancel")):
            widget.setText(tr(key))
        self.mode.setItemText(0, tr("tdt"))
        self.mode.setItemText(1, tr("ctc"))
        self.mode.setAccessibleName(tr("download_modes"))
        self.queue_list.setAccessibleName(tr("queue"))
        self.editor.translate(tr, self.preferences.font_size)
        for job in self.controller.queue.jobs:
            self.job_changed(job)
        self.refresh_selected()
        self.refresh_metrics()

    def first_launch(self) -> None:
        if not model_manager.present(self.preferences.model_dir, self.preferences.mode):
            self.model_dialog()

    def pick_files(self) -> None:
        extensions = " ".join(f"*.{ext}" for ext in sorted(MEDIA_EXTENSIONS))
        paths, _ = QFileDialog.getOpenFileNames(
            self, self.tr_text("add"), self.settings.value("last_media", "", type=str),
            f"Audio / Video ({extensions})",
        )
        if paths:
            self.settings.setValue("last_media", str(Path(paths[0]).parent))
            self.add_files([Path(path) for path in paths])

    def dragEnterEvent(self, event) -> None:
        if self.controller.batch is None and event.mimeData().hasUrls() and any(
            url.isLocalFile() for url in event.mimeData().urls()
        ):
            event.acceptProposedAction()

    def dropEvent(self, event) -> None:
        self.add_files([Path(url.toLocalFile()) for url in event.mimeData().urls() if url.isLocalFile()])
        event.acceptProposedAction()

    def add_files(self, paths: list[Path]) -> None:
        if self.controller.batch is not None:
            return
        accepted = [path for path in paths if path.suffix.lower()[1:] in MEDIA_EXTENSIONS]
        if not accepted:
            self.notice("unsupported")
            return
        new = self.controller.add(accepted)
        for job in new:
            self.queue_list.addItem("")
            self.job_changed(job)
        self.queue_list.setCurrentRow(self.controller.queue.jobs.index(new[0]))
        if len(accepted) != len(paths):
            self.notice("unsupported")

    def selection_changed(self, row: int) -> None:
        self.selected = self.controller.queue.jobs[row] if 0 <= row < len(
            self.controller.queue.jobs) else None
        self.editor.display(self.selected)
        self.refresh_selected()
        self.maybe_preview()

    def maybe_preview(self) -> None:
        if (job := self.selected) is not None and job.status == "queued" and not job.error:
            self.controller.preview(job, self.preferences)

    def refresh_selected(self) -> None:
        job = self.selected
        if job is None:
            self.media_info.setText(self.tr_text("none"))
        elif (info := job.info) is not None:
            self.media_info.setText(self.tr_text(
                "status_info", name=info.path.name, duration=clock(info.seconds),
                size=info.size / 1e6, codec=info.codec.upper(), rate=info.rate, channels=info.channels))
        else:
            self.media_info.setText(
                f"{job.path.name}  ·  {self.tr_text(job.error)}" if job.error else job.path.name)
        self.refresh_controls()

    def refresh_controls(self) -> None:
        busy = self.controller.busy
        job = self.selected
        available = job is not None and bool(job.segments)
        self.start.setEnabled(not busy and any(
            entry.status == "queued" for entry in self.controller.queue.jobs))
        self.cancel.setEnabled(busy and not self.cancelling)
        self.cancel.setToolTip(self.tr_text("stop_queue") if self.controller.batch else self.tr_text("cancel"))
        self.mode.setEnabled(not busy)
        self.actions["add"].setEnabled(self.controller.batch is None)
        self.drop.setEnabled(self.controller.batch is None)
        self.actions["model"].setEnabled(not busy)
        self.actions["settings"].setEnabled(not busy)
        self.remove.setEnabled(job is not None and job is not self.controller.queue.active)
        self.editor.copy.setEnabled(available)
        self.editor.export.setEnabled(available and not busy)
        self.editor.edit.setReadOnly(busy)

    def job_changed(self, job: Job) -> None:
        try:
            row = self.controller.queue.jobs.index(job)
        except ValueError:
            return
        if item := self.queue_list.item(row):
            item.setText(f'{job.path.name}  ·  {self.tr_text(job.status)}')
            tooltip = [str(job.path), *(str(path) for path in job.output)]
            if job.error:
                tooltip.append(self.tr_text(job.error))
            if job.pending_formats and job.status != "working":
                tooltip.append(self.tr_text("remaining_formats", formats=", ".join(job.pending_formats)))
            item.setToolTip("\n".join(tooltip))
        if job is self.selected:
            self.refresh_selected()

    def transcript_edited(self, job: Job) -> None:
        job.pending_formats = ()
        self.dirty.add(job)

    def partial(self, job: Job, segment: Segment) -> None:
        self.dirty.add(job)
        if job is self.selected:
            self.editor.append(segment)
            self.refresh_controls()

    def remove_selected(self) -> None:
        if (job := self.selected) is None or job is self.controller.queue.active:
            return
        if job in self.dirty and not self.confirm_discard("remove_unsaved"):
            return
        row = self.queue_list.currentRow()
        self.controller.remove(job)
        self.dirty.discard(job)
        self.queue_list.takeItem(row)
        self.selection_changed(self.queue_list.currentRow())

    def mode_changed(self) -> None:
        self.preferences = replace(self.preferences, mode=self.mode.currentData())
        self.preferences.save(self.settings)

    def settings_dialog(self) -> None:
        dialog = SettingsDialog(self.preferences, self.tr_text, self)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            previous = self.preferences
            self.preferences = dialog.values()
            self.preferences.save(self.settings)
            apply_theme(QApplication.instance(), self.preferences.theme)
            self.translate()
            if previous.ffmpeg_dir != self.preferences.ffmpeg_dir and self.selected is not None:
                self.selected.error = ""
                self.maybe_preview()

    def model_dialog(self) -> None:
        if self.controller.busy:
            return
        dialog = ModelDialog(self.preferences, self.tr_text, self)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        self.preferences = replace(self.preferences, model_dir=dialog.path())
        self.preferences.save(self.settings)
        if dialog.request:
            self.controller.download(dialog.path(), dialog.request)

    def about(self) -> None:
        QMessageBox.about(self, self.tr_text("about"),
                          f"Thai Transcribe {__version__}\n\n{self.tr_text('offline_about')}")

    def choose_output(self, **options) -> tuple[Path, tuple[str, ...]] | None:
        result = output_destination(self, self.tr_text,
                                    self.settings.value("last_output", "", type=str), **options)
        if result:
            self.settings.setValue("last_output", str(result[0]))
        return result

    def start_queue(self) -> None:
        if self.controller.busy:
            return
        try:
            audio_processor.tools(self.preferences.ffmpeg_dir)
        except AppError:
            self.notice("ffmpeg_missing")
            self.settings_dialog()
            return
        if not model_manager.present(self.preferences.model_dir, self.preferences.mode):
            self.model_dialog()
            return
        queued = sum(job.status == "queued" for job in self.controller.queue.jobs)
        destination, formats = None, ()
        if queued > 1 or self.preferences.keep_wav:
            result = self.choose_output(batch=queued > 1, wav=self.preferences.keep_wav)
            if not result:
                return
            destination, formats = result
        self.controller.start(self.preferences, destination, formats)

    def cancel_work(self) -> None:
        self.cancelling = True
        self.controller.cancel()
        self.refresh_controls()
        self.refresh_metrics()

    def copy(self) -> None:
        if self.selected is not None:
            QApplication.clipboard().setText("\n".join(s.text for s in self.selected.segments))
            self.notice("copied")

    def export(self) -> None:
        if self.selected is None or self.controller.busy:
            return
        if result := self.choose_output(selected=self.selected.pending_formats or ("txt",)):
            self.controller.export(self.selected, *result)

    def exported(self, job: Job, paths: list[Path]) -> None:
        if any(path.suffix[1:] in exporter.FORMATS for path in paths):
            self.dirty.discard(job)
        self.job_changed(job)
        self.statusBar().showMessage(", ".join(str(path) for path in paths), 10000)

    def activity(self, kind: str) -> None:
        self.started = self.stage_started = monotonic()
        self.current_progress = Progress(kind)
        self.timer.start()
        self.refresh_controls()
        self.refresh_metrics()

    def progress_changed(self, update: Progress) -> None:
        if update.stage != self.current_progress.stage:
            self.stage_started = monotonic()
        self.current_progress = update
        self.refresh_metrics()

    def refresh_metrics(self) -> None:
        value = self.current_progress
        busy = self.controller.busy
        state = self.tr_text("wait_cancel" if self.cancelling else value.stage)
        if not busy:
            self.progress.setRange(0, 1000)
            self.progress.setValue(0)
            self.metrics.setText(self.tr_text("ready"))
            return
        pieces = [state, self.tr_text("elapsed", time=clock(monotonic() - self.started))]
        if self.controller.queue.active is not None:
            pieces.insert(0, self.controller.queue.active.path.name)
        if value.audio is not None:
            pieces.append(self.tr_text("audio", time=clock(value.audio)))
        if value.total:
            self.progress.setRange(0, 1000)
            self.progress.setValue(min(1000, round(1000 * value.done / value.total)))
            if value.stage in {"downloading", "saving_wav"}:
                pieces.append(f"{value.done / 1e6:.1f} / {value.total / 1e6:.1f} MB")
            elif value.stage in {"exporting", "verifying"}:
                pieces.append(f"{int(value.done)} / {int(value.total)}")
            if value.stage in {"converting", "transcribing"} and 0 < value.done < value.total:
                speed = value.done / max(monotonic() - self.stage_started, 0.001)
                pieces.append(self.tr_text("eta", time=clock((value.total - value.done) / speed)))
        else:
            self.progress.setRange(0, 0)
            if value.stage == "downloading" and value.done:
                pieces.append(f"{value.done / 1e6:.1f} MB")
        if value.inference > 0 and value.done:
            pieces.append(f"RTF {value.inference / value.done:.3f}  ·  {value.done / value.inference:.1f}×")
        self.metrics.setText("   ·   ".join(pieces))

    def notice(self, key: str) -> None:
        self.statusBar().showMessage(self.tr_text(key), 10000)

    def idle(self) -> None:
        self.timer.stop()
        cancelled = self.cancelling
        self.cancelling = False
        self.current_progress = Progress("ready")
        self.refresh_controls()
        self.refresh_metrics()
        if self.closing:
            QTimer.singleShot(0, self.close)
        elif not cancelled:
            QTimer.singleShot(0, self.maybe_preview)

    def confirm_discard(self, key: str) -> bool:
        answer = QMessageBox.question(
            self, "Thai Transcribe", self.tr_text(key),
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        return answer == QMessageBox.StandardButton.Yes

    def closeEvent(self, event) -> None:
        if self.dirty and not self.closing and not self.confirm_discard("unsaved"):
            event.ignore()
            return
        self.closing = True
        if self.controller.busy:
            self.cancel_work()
            event.ignore()
        else:
            event.accept()
