import errno
import logging
from collections.abc import Callable
from threading import Event

from PySide6.QtCore import QThread, Signal

from .core.types import AppError, Cancelled

log = logging.getLogger(__name__)


class Work(QThread):
    progress = Signal(object)
    partial = Signal(object)
    media = Signal(object)
    published = Signal(object)
    succeeded = Signal(object)
    failed = Signal(str)
    cancelled = Signal()

    def __init__(self, task: Callable[["Work"], object]) -> None:
        super().__init__()
        self.task = task
        self.cancel_event = Event()

    def run(self) -> None:
        try:
            result = self.task(self)
        except Cancelled:
            self.cancelled.emit()
        except AppError as exc:
            log.exception("operation_failed code=%s", exc.args[0])
            self.failed.emit(exc.args[0])
        except MemoryError:
            log.exception("operation_failed code=memory")
            self.failed.emit("memory")
        except OSError as exc:
            log.exception("operation_failed errno=%s", exc.errno)
            self.failed.emit("disk_space" if exc.errno == errno.ENOSPC
                             or getattr(exc, "winerror", None) == 112
                             else "file_access")
        except Exception:
            log.exception("operation_failed code=unexpected")
            self.failed.emit("unexpected")
        else:
            self.succeeded.emit(result)

    def cancel(self) -> None:
        self.cancel_event.set()
