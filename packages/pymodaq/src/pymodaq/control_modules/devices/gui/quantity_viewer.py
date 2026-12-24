"""A standard data viewer subscribed to one quantity: passive, it shows whatever readings reach the
:class:`Controller`, whoever triggered them."""
from __future__ import annotations

import numpy as np
from qtpy import QtWidgets
from qtpy.QtCore import QObject

from pymodaq_data.data import DataRaw, DataWithAxes

from pymodaq_gui.plotting.data_viewers.base import ViewerBase
from pymodaq_gui.plotting.data_viewers.viewer import viewer_factory

from pymodaq.control_modules.devices.capabilities import Quantity
from pymodaq.control_modules.devices.controller import Controller, Listener
from pymodaq.control_modules.devices.gui.utils import _viewer_type

__all__ = ['QuantityViewer']

class QuantityViewer(QObject):
    """A standard data viewer (``Viewer0D``/``1D``/``2D``, from the quantity's declared shape)
    subscribed to one quantity.

    Passive: between :meth:`start` and :meth:`stop` it holds a :class:`Controller` listener
    (``policy='latest'``, a display skips readings it cannot keep up with) and shows every reading of
    the quantity reaching the :class:`Controller` - a poll, a one-shot read, a step read, a settle
    watch's readback read - whoever triggered it. It never triggers one itself. Its :attr:`widget`
    is the host's to place.
    """

    def __init__(self, controller: Controller, quantity: Quantity, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._controller = controller
        self._name = quantity.name
        self.widget = QtWidgets.QWidget()
        self.viewer: ViewerBase = viewer_factory.get(_viewer_type(quantity).name, parent=self.widget,
                                                     title=quantity.name)
        self._listener: Listener | None = None

    @property
    def quantity(self) -> Quantity:
        """Its quantity as it is now: its controller owns it (one following its setting is replaced)"""
        return self._controller.quantity(self._name)

    @property
    def listening(self) -> bool:
        return self._listener is not None

    def start(self) -> None:
        """Subscribe: every reading from now on is shown."""
        if self._listener is None:
            self._listener = self._controller.listen(self.quantity.name, self._on_reading, policy='latest')

    def stop(self) -> None:
        """Unsubscribe: nothing more is shown, the last reading stays."""
        if self._listener is not None:
            self._listener.close()
            self._listener = None

    def _on_reading(self, data: object, _read_time: float) -> None:
        self.show_reading(data)

    def show_reading(self, data: object) -> None:
        """Show one reading of the quantity, as it would arrive from the :class:`Controller`."""
        if isinstance(data, DataWithAxes):
            # The plugin's own get=/read() already built the full answer - how many arrays, their
            # labels, real axes if any - exactly the way read()'s DataToExport already could; see
            # measurement()'s get= docstring. Nothing declared here needs to know this shape in
            # advance, so there is nothing to check against: whatever it carries is shown as-is.
            self.viewer.show_data(data)
            return
        # atleast_1d, not asarray: a plain Python/numpy scalar (e.g. a control's own get=STORED
        # answering straight from plugin.<name>, or any get= returning a plain float) asarray()s
        # to a 0-d array, which DataWithAxes._check_data_type rejects
        # outright ("non-empty list of non-empty numpy arrays").
        values = np.atleast_1d(data)
        if not np.issubdtype(values.dtype, np.number):
            return  # a label such as a discrete state has no trace
        # Shape kept as-is otherwise (no further .ravel()): Viewer0D keeps its own scrolling
        # history for a scalar, Viewer1D/Viewer2D show the array as declared.
        self.viewer.show_data(DataRaw(self.quantity.name, data=[values], units=self.quantity.units,
                                      labels=[self.quantity.name]))
