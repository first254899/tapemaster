import importlib.util
import os
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

HAS_QT = importlib.util.find_spec("PySide6") is not None

if HAS_QT:
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtCore import QEventLoop, QSettings, QTimer
    from PySide6.QtWidgets import QApplication

    from thai_transcribe.config import Preferences
    from thai_transcribe.controller import Controller
    from thai_transcribe.core.types import Segment
    from thai_transcribe.ui.main_window import MainWindow


@unittest.skipUnless(HAS_QT, "PySide6 is required")
class QtTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.settings = QSettings(str(Path(temporary.name) / "settings.ini"), QSettings.Format.IniFormat)

    def test_settings_round_trip(self):
        prefs = replace(Preferences(), theme="dark", language="en", mode="ctc",
                        chunk_seconds=15, font_size=17, keep_wav=True,
                        model_dir=Path(self.settings.fileName()).parent / "โมเดล")
        prefs.save(self.settings)
        fresh = QSettings(self.settings.fileName(), QSettings.Format.IniFormat)
        self.assertEqual(Preferences.load(fresh), prefs)

    def test_gui_transcript_and_timer_continue_during_worker(self):
        controller = Controller()
        window = MainWindow(self.settings, controller)
        window.show()
        self.addCleanup(window.close)
        self.addCleanup(window.dirty.clear)
        job = controller.queue.add(Path("เสียง.wav"))
        window.queue_list.addItem("")
        with patch.object(controller, "preview"):
            window.queue_list.setCurrentRow(0)
        loop = QEventLoop()
        ticks = []
        timer = QTimer()
        timer.setInterval(10)
        timer.timeout.connect(lambda: ticks.append(window.isVisible()))
        controller.idle.connect(loop.quit)

        def fake_pipeline(*args, published):
            cancel, _, _, partial = args[-4:]
            cancel.wait(0.15)
            partial(Segment(0, 1, "สวัสดี"))
            return []

        with patch.object(controller.pipeline, "run", side_effect=fake_pipeline):
            timer.start()
            controller.start(Preferences(), None, ())
            QTimer.singleShot(2500, loop.quit)
            loop.exec()
            timer.stop()
        self.assertFalse(controller.busy)
        self.assertGreaterEqual(len(ticks), 2)
        self.assertEqual(job.status, "done")
        self.assertEqual(window.editor.edit.toPlainText(), "สวัสดี")
        self.assertIn(job, window.dirty)
        with patch.object(window, "confirm_discard", return_value=False) as discard:
            self.assertFalse(window.close())
            window.remove_selected()
            self.assertEqual([call.args[0] for call in discard.call_args_list],
                             ["unsaved", "remove_unsaved"])
        self.assertIn(job, controller.queue.jobs)
        window.editor.edit.setPlainText("สวัสดีครับ")
        self.assertEqual(job.segments[0], Segment(0, 1, "สวัสดีครับ"))
        window.dirty.clear()

    def test_interrupted_export_tracks_saved_files(self):
        controller = Controller()
        window = MainWindow(self.settings, controller)
        job = controller.queue.add(Path("speech.wav"))
        segment = Segment(0, 1, "speech")
        job.segments.append(segment)
        window.partial(job, segment)
        controller.export_job = job
        controller._published(Path("speech.wav"))
        self.assertIn(job, window.dirty)
        loop = QEventLoop()
        controller.idle.connect(loop.quit)
        destination = Path(self.settings.fileName()).parent
        from thai_transcribe.core import exporter
        from thai_transcribe.core.types import Cancelled
        publish = exporter.transcript

        def interrupt(path, kind, *args):
            if kind == "srt":
                raise Cancelled()
            return publish(path, kind, *args)

        with patch.object(exporter, "transcript", side_effect=interrupt):
            controller.export(job, destination, ("txt", "srt"))
            QTimer.singleShot(2500, loop.quit)
            loop.exec()
        self.assertFalse(controller.busy)
        self.assertEqual(job.output[-1], destination / "speech.txt")
        self.assertTrue(job.output[-1].exists())
        self.assertEqual(job.pending_formats, ("srt",))
        self.assertNotIn(job, window.dirty)
        window.close()
