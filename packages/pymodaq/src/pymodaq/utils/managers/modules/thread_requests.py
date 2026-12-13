"""Requests to a ModulesManager made from another thread: an extension's runner loop (optimizers, PID) runs in its
own thread, the ModulesManager and its requests' timers live in the GUI thread"""
from __future__ import annotations

from typing import Callable

from qtpy import QtCore

from pymodaq_data import DataToExport


class _Answered(QtCore.QObject):
    answered = QtCore.Signal()


class ChannelRequests(QtCore.QObject):
    """Make it in the GUI thread (where the ModulesManager lives); a runner in another thread then calls :meth:`send`
    or :meth:`wait`, the request being made in the GUI thread"""
    requested = QtCore.Signal(object)

    def __init__(self) -> None:
        super().__init__()
        self.requested.connect(self._run)

    @QtCore.Slot(object)
    def _run(self, request: Callable[[], object]) -> None:
        request()

    def send(self, request: Callable[[], object]) -> None:
        """Have *request()* called in the GUI thread, without waiting for it"""
        self.requested.emit(request)

    def wait(self, request: Callable[[Callable[[DataToExport, dict], None]], object]) -> tuple[DataToExport, dict]:
        """Have *request(on_done)* - a ModulesManager write or read - made in the GUI thread, and wait for its
        *on_done(data, failed)* in a local event loop of the calling thread, whose queued commands (pause, stop...)
        are still delivered meanwhile. Returns what on_done got"""
        answer: dict = {}
        loop = QtCore.QEventLoop()
        answered = _Answered()
        answered.answered.connect(loop.quit, QtCore.Qt.ConnectionType.QueuedConnection)

        def done(data: DataToExport, failed: dict) -> None:  # in the GUI thread
            answer.update(data=data, failed=failed)
            answered.answered.emit()
        self.send(lambda: request(done))
        loop.exec()  # a quit queued before it starts ends it at once
        return answer['data'], answer['failed']
