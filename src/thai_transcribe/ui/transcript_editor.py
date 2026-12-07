from dataclasses import replace

from PySide6.QtCore import Signal
from PySide6.QtGui import QFont, QTextCursor
from PySide6.QtWidgets import (
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QToolTip,
    QVBoxLayout,
    QWidget,
)

from ..core.job_queue import Job
from ..core.types import Segment
from .strings import clock


class TranscriptEditor(QWidget):
    edited = Signal(object)
    copy_requested = Signal()
    export_requested = Signal()

    def __init__(self) -> None:
        super().__init__()
        self.job: Job | None = None
        self.tr_text = None
        self.row = -1
        self.length = 0
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self.heading = QLabel()
        self.heading.setProperty("role", "section")
        layout.addWidget(self.heading)
        search_bar = QHBoxLayout()
        self.search = QLineEdit()
        self.find = QPushButton()
        self.count = QLabel()
        search_bar.addWidget(self.search, 1)
        search_bar.addWidget(self.find)
        search_bar.addWidget(self.count)
        layout.addLayout(search_bar)
        self.table = QTableWidget(0, 2)
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QTableWidget.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.setWordWrap(True)
        self.table.verticalHeader().hide()
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        layout.addWidget(self.table, 1)
        self.edit = QPlainTextEdit()
        self.edit.setMaximumHeight(128)
        self.edit.setTabChangesFocus(True)
        layout.addWidget(self.edit)
        footer = QHBoxLayout()
        self.timing = QLabel()
        self.timing.setWordWrap(True)
        self.copy = QPushButton()
        self.export = QPushButton()
        footer.addWidget(self.timing, 1)
        footer.addWidget(self.copy)
        footer.addWidget(self.export)
        layout.addLayout(footer)
        self.table.currentCellChanged.connect(self._choose)
        self.edit.textChanged.connect(self._edit)
        self.search.returnPressed.connect(self.find_next)
        self.find.clicked.connect(self.find_next)
        self.copy.clicked.connect(self.copy_requested)
        self.export.clicked.connect(self.export_requested)

    def translate(self, tr, font_size: int) -> None:
        self.tr_text = tr
        for widget, key in ((self.heading, "transcript"), (self.find, "find"),
                            (self.timing, "timing"), (self.copy, "copy"), (self.export, "export")):
            widget.setText(tr(key))
        self.search.setPlaceholderText(tr("search"))
        self.search.setAccessibleName(tr("search"))
        self.edit.setPlaceholderText(tr("select_segment"))
        self.edit.setAccessibleName(tr("transcript"))
        self.table.setHorizontalHeaderLabels([tr("segment_time"), tr("segment_text")])
        for widget in (self.table, self.edit):
            font = QFont(widget.font())
            font.setPointSize(font_size)
            widget.setFont(font)
        self.table.resizeRowsToContents()
        self._count()

    def display(self, job: Job | None) -> None:
        if self.job is job:
            return
        self.job = job
        self.row = -1
        self.length = 0
        self.table.setRowCount(0)
        self._choose(-1)
        if job is not None:
            for segment in job.segments:
                self.append(segment)
            if job.segments:
                self.table.setCurrentCell(0, 1)
        self._count()

    def append(self, segment: Segment) -> None:
        row = self.table.rowCount()
        self.table.insertRow(row)
        self.table.setItem(row, 0, QTableWidgetItem(clock(segment.start)))
        self.table.setItem(row, 1, QTableWidgetItem(segment.text))
        self.table.resizeRowToContents(row)
        self.length += len(segment.text)
        self._count()
        if row == 0:
            self.table.setCurrentCell(row, 1)
        if self.job is not None and self.job.status == "working":
            self.table.scrollToBottom()

    def _choose(self, row: int, *_args) -> None:
        self.row = row
        editable = self.job is not None and 0 <= row < len(self.job.segments)
        self.edit.blockSignals(True)
        self.edit.setPlainText(self.job.segments[row].text if editable else "")
        self.edit.setEnabled(editable)
        self.edit.blockSignals(False)

    def _edit(self) -> None:
        if self.job is None or self.row < 0:
            return
        previous = self.job.segments[self.row]
        text = self.edit.toPlainText()
        if previous.text == text:
            return
        self.job.segments[self.row] = replace(previous, text=text)
        self.length += len(text) - len(previous.text)
        self.table.item(self.row, 1).setText(text)
        self.table.resizeRowToContents(self.row)
        self._count()
        self.edited.emit(self.job)

    def _count(self) -> None:
        if self.tr_text is not None:
            self.count.setText(self.tr_text("characters", count=self.length))

    def find_next(self) -> None:
        query = self.search.text().strip()
        if not query or self.job is None or not self.job.segments:
            return
        if self.edit.find(query):
            self.edit.setFocus()
            return
        count = len(self.job.segments)
        for offset in range(1, count + 1):
            row = (self.row + offset) % count
            if query.casefold() in self.job.segments[row].text.casefold():
                self.table.setCurrentCell(row, 1)
                self.edit.moveCursor(QTextCursor.MoveOperation.Start)
                self.edit.find(query)
                self.edit.setFocus()
                return
        self.search.setToolTip(self.tr_text("no_match"))
        QToolTip.showText(self.search.mapToGlobal(self.search.rect().bottomLeft()),
                          self.tr_text("no_match"), self.search)
