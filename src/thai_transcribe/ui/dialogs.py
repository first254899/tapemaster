import os
from dataclasses import replace
from pathlib import Path

from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from ..config import LOG_DIR, Preferences
from ..core import exporter, model_manager
from ..core.types import Mode


def folder_field(value: str, tr, parent: QWidget) -> tuple[QWidget, QLineEdit]:
    row = QWidget(parent)
    layout = QHBoxLayout(row)
    layout.setContentsMargins(0, 0, 0, 0)
    field = QLineEdit(value)
    browse = QPushButton(tr("browse"))

    def select() -> None:
        if folder := QFileDialog.getExistingDirectory(parent, tr("browse"), field.text()):
            field.setText(folder)

    browse.clicked.connect(select)
    layout.addWidget(field, 1)
    layout.addWidget(browse)
    return row, field


def text_label(text: str, *, link: bool = False) -> QLabel:
    label = QLabel(text)
    label.setWordWrap(True)
    label.setTextFormat(Qt.TextFormat.RichText if link else Qt.TextFormat.PlainText)
    label.setOpenExternalLinks(link)
    return label


def buttons(dialog: QDialog, tr, *, save: str = "save") -> QDialogButtonBox:
    box = QDialogButtonBox()
    box.addButton(tr(save), QDialogButtonBox.ButtonRole.AcceptRole)
    box.addButton(tr("cancel"), QDialogButtonBox.ButtonRole.RejectRole)
    box.accepted.connect(dialog.accept)
    box.rejected.connect(dialog.reject)
    return box


class SettingsDialog(QDialog):
    def __init__(self, preferences: Preferences, tr, parent: QWidget) -> None:
        super().__init__(parent)
        self.preferences = preferences
        self.setWindowTitle(tr("settings"))
        self.setMinimumWidth(550)
        layout = QFormLayout(self)
        self.language = QComboBox()
        self.language.addItem("ไทย", "th")
        self.language.addItem("English", "en")
        self.language.setCurrentIndex(self.language.findData(preferences.language))
        layout.addRow(tr("language"), self.language)
        self.theme = QComboBox()
        for theme in ("light", "dark"):
            self.theme.addItem(tr(theme), theme)
        self.theme.setCurrentIndex(self.theme.findData(preferences.theme))
        layout.addRow(tr("theme"), self.theme)
        self.threads = self._number(layout, tr("threads"), preferences.threads, 1, os.cpu_count() or 1)
        self.chunk = self._number(layout, tr("chunk_size"), preferences.chunk_seconds, 5, 30)
        self.font_size = self._number(layout, tr("font_size"), preferences.font_size, 10, 32)
        self.keep = QCheckBox(tr("keep_wav"))
        self.keep.setChecked(preferences.keep_wav)
        layout.addRow(self.keep)
        row, self.model = folder_field(str(preferences.model_dir), tr, self)
        layout.addRow(tr("model_folder"), row)
        row, self.ffmpeg = folder_field(preferences.ffmpeg_dir, tr, self)
        layout.addRow(tr("ffmpeg_folder"), row)
        layout.addRow(text_label(tr("ffmpeg_guide")))
        layout.addRow(text_label(
            f'<a href="https://www.gyan.dev/ffmpeg/builds/ffmpeg-release-essentials.zip">'
            f'{tr("ffmpeg_link")}</a>', link=True))
        logs = QPushButton(tr("open_logs"))
        logs.clicked.connect(lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(str(LOG_DIR))))
        layout.addRow(logs)
        layout.addRow(buttons(self, tr))

    @staticmethod
    def _number(layout: QFormLayout, label: str, value: int, low: int, high: int) -> QSpinBox:
        field = QSpinBox()
        field.setRange(low, high)
        field.setValue(value)
        layout.addRow(label, field)
        return field

    def values(self) -> Preferences:
        return replace(
            self.preferences, language=self.language.currentData(), theme=self.theme.currentData(),
            threads=self.threads.value(), chunk_seconds=self.chunk.value(),
            font_size=self.font_size.value(), keep_wav=self.keep.isChecked(),
            model_dir=Path(self.model.text().strip() or self.preferences.model_dir),
            ffmpeg_dir=self.ffmpeg.text().strip(),
        )


class ModelDialog(QDialog):
    def __init__(self, preferences: Preferences, tr, parent: QWidget) -> None:
        super().__init__(parent)
        self.preferences = preferences
        self.request: tuple[Mode, ...] = ()
        self.setWindowTitle(tr("model"))
        self.setMinimumWidth(560)
        layout = QVBoxLayout(self)
        title = QLabel("OpenThai 2.1 ASR Edge")
        font = title.font()
        font.setPointSize(16)
        font.setBold(True)
        title.setFont(font)
        layout.addWidget(title)
        layout.addWidget(text_label(tr("model_source")))
        layout.addWidget(text_label(tr("setup_text")))
        layout.addWidget(text_label(tr("license_summary")))
        layout.addWidget(text_label(f'<a href="{model_manager.LICENSE_URL}">{tr("license")}</a>', link=True))
        form = QFormLayout()
        row, self.field = folder_field(str(preferences.model_dir), tr, self)
        form.addRow(tr("model_folder"), row)
        self.state = QLabel()
        form.addRow(self.state)
        self.modes = QComboBox()
        for mode, size in (("tdt", 141), ("ctc", 117)):
            self.modes.addItem(f'{tr(mode)} (≈ {size} MB)', (mode,))
        self.modes.addItem(tr("both"), ("tdt", "ctc"))
        self.modes.setCurrentIndex(0 if preferences.mode == "tdt" else 1)
        form.addRow(tr("download_modes"), self.modes)
        layout.addLayout(form)
        bar = buttons(self, tr)
        download = bar.addButton(tr("download"), QDialogButtonBox.ButtonRole.ActionRole)
        download.setDefault(True)
        download.clicked.connect(self._download)
        layout.addWidget(bar)

        def availability() -> None:
            self.state.setText("   ·   ".join(
                f'{mode.upper()}  {tr("files_present" if model_manager.present(self.path(), mode) else "files_missing")}'
                for mode in ("tdt", "ctc")
            ))

        self.field.textChanged.connect(availability)
        availability()

    def path(self) -> Path:
        return Path(self.field.text().strip() or self.preferences.model_dir)

    def _download(self) -> None:
        self.request = self.modes.currentData()
        self.accept()


def output_destination(parent: QWidget, tr, recent: str, *, wav: bool = False,
                       batch: bool = False, selected: tuple[str, ...] = ("txt",)) -> tuple[Path, tuple[str, ...]] | None:
    dialog = QDialog(parent)
    dialog.setWindowTitle(tr("export"))
    layout = QVBoxLayout(dialog)
    layout.addWidget(text_label(tr("queued_output" if batch else "choose_formats")))
    formats = {}
    for kind in exporter.FORMATS:
        formats[kind] = QCheckBox(kind.upper())
        formats[kind].setChecked(kind in selected)
        layout.addWidget(formats[kind])
    if wav:
        layout.addWidget(text_label(tr("keep_wav")))
    layout.addWidget(text_label(tr("timing")))
    bar = buttons(dialog, tr, save="export")
    accept = next(button for button in bar.buttons()
                  if bar.buttonRole(button) == QDialogButtonBox.ButtonRole.AcceptRole)
    for box in formats.values():
        box.toggled.connect(lambda: accept.setEnabled(wav or any(
            field.isChecked() for field in formats.values())))
    layout.addWidget(bar)
    if dialog.exec() != QDialog.DialogCode.Accepted:
        return None
    target = QFileDialog.getExistingDirectory(parent, tr("export_folder"), recent)
    if target:
        return Path(target), tuple(kind for kind, box in formats.items() if box.isChecked())
    return None
