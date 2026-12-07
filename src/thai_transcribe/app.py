import logging
import os
import sys
from logging.handlers import RotatingFileHandler
from pathlib import Path

from PySide6.QtCore import QSettings, QTimer
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QApplication, QMessageBox

from .config import LOG_DIR, Preferences
from .ui.strings import label
from .ui.theme import apply_theme

RESOURCE_DIR = Path(__file__).with_name("resources")


def main() -> int:
    os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
    from .ui.main_window import MainWindow

    smoke = "--smoke-test" in sys.argv
    app = QApplication(sys.argv)
    app.setOrganizationName("Thai Transcribe")
    app.setApplicationName("Thai Transcribe")
    app.setWindowIcon(QIcon(str(RESOURCE_DIR / "thai-transcribe.ico")))
    settings = QSettings()
    preferences = Preferences.load(settings)
    if smoke and not native_dependencies_available():
        return 2
    if not smoke:
        try:
            LOG_DIR.mkdir(parents=True, exist_ok=True)
            handler = RotatingFileHandler(
                LOG_DIR / "thai-transcribe.log", maxBytes=1_000_000, backupCount=3, encoding="utf-8",
            )
            logging.basicConfig(level=logging.INFO, handlers=[handler],
                                format="%(asctime)s %(levelname)s %(name)s %(message)s")
            logging.getLogger("httpx").setLevel(logging.WARNING)
            logging.getLogger("httpx2").setLevel(logging.WARNING)
        except OSError:
            QMessageBox.warning(None, "Thai Transcribe", label(preferences.language, "file_access"))
    apply_theme(app, preferences.theme)
    window = MainWindow(settings)
    window.show()
    if smoke:
        QTimer.singleShot(150, app.quit)
    else:
        QTimer.singleShot(0, window.first_launch)
    return app.exec()


def native_dependencies_available() -> bool:
    from io import BytesIO

    import numpy as np
    import onnxruntime
    import sentencepiece
    import soundfile
    from huggingface_hub import get_hf_file_metadata, hf_hub_url

    if "CPUExecutionProvider" not in onnxruntime.get_available_providers():
        return False
    sentencepiece.SentencePieceProcessor()
    if not callable(get_hf_file_metadata) or not hf_hub_url("iapp/OpenThai", "meta.json"):
        return False
    buffer = BytesIO()
    soundfile.write(buffer, np.zeros(160, dtype=np.float32), 16_000, format="WAV")
    buffer.seek(0)
    return soundfile.info(buffer).frames == 160
