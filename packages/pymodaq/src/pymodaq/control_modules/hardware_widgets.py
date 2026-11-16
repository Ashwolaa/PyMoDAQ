"""The pieces a device's GUI is built from, each driven by its device's :class:`Controller` only.

:class:`~pymodaq.control_modules.hardware_module.HardwareModule` puts them together in one window;
a host such as the Dashboard can place the same pieces wherever it wants instead. None of them
touches the plugin or the hardware thread.

- :class:`QuantityViewer`: a standard data viewer subscribed to one quantity - passive, it shows
  whatever readings reach the :class:`Controller`, whoever triggered them.
"""
from __future__ import annotations

import numpy as np
from qt_themes import get_theme
from qtpy import QtWidgets
from qtpy.QtCore import QObject
from qtpy.QtGui import QColor

from pymodaq_data.data import DataDim, DataRaw, DataWithAxes

from pymodaq_gui.plotting.data_viewers.base import ViewerBase, ViewersEnum
from pymodaq_gui.plotting.data_viewers.viewer import viewer_factory

from pymodaq.control_modules.hardware.capabilities import Quantity
from pymodaq.control_modules.hardware.controller import Controller, Listener

__all__ = ['QuantityViewer']

DISPLAY_WIDTH = 150  # fixed columns: every row's actions start at the same position
VALUE_WIDTH = 130
SLIDER_WIDTH = 120
SLIDER_STEPS = 1000  # a slider maps its range onto this many steps
ACTION_WIDTH = 44  # room for one toolbar button


class _FallbackColors:
    """Used when no theme is applied to the application, e.g. in a bare script or a test."""

    red = QColor('#d32f2f')
    green = QColor('#388e3c')
    blue = QColor('#1976d2')
    magenta = QColor('#8e24aa')
    orange = QColor('#f57c00')


def _colors():
    """The current theme, so that the icon colours follow the application's theme."""
    theme = get_theme()
    return theme if theme is not None else _FallbackColors


def _led_states() -> list[tuple[str, str]]:
    """The channel LED's five states, named for :meth:`HardwareModule._led_state`, coloured from
    the current theme like everything else here."""
    colors = _colors()
    return [
        ('closed', '#9e9e9e'),
        ('rejected', QColor(colors.red).name()),
        ('pending', QColor(colors.orange).name()),
        ('active', QColor(colors.blue).name()),
        ('idle', QColor(colors.green).name()),
    ]


def _caption(quantity: Quantity) -> str:
    """The text shown for a channel: its label in capitals, or its name made readable."""
    text = quantity.label or quantity.name.replace('_', ' ').capitalize()
    return text.upper()


def _range_of(quantity: Quantity) -> tuple[float, float]:
    """The declared range, with 0 to 1 standing in for a missing limit."""
    lo = 0.0 if quantity.lo is None else quantity.lo
    hi = 1.0 if quantity.hi is None else quantity.hi
    return lo, hi


def _format(data) -> str:
    """A short text for a toolbar: the value of a scalar, a summary of an array."""
    values = np.asarray(data)
    if values.size == 1:
        item = values.ravel()[0]
        return f'{item:.4g}' if np.issubdtype(values.dtype, np.number) else str(item)
    if np.issubdtype(values.dtype, np.number):
        return f'{values.shape} max {np.nanmax(values):.3g}'
    return str(values.shape)


def _viewer_type(quantity: Quantity) -> ViewersEnum:
    """Which standard data viewer a quantity's trace should use, from its ``dim`` (its declared shape) -
    the same scalar/array split :func:`toolbar_widgets` already makes for ``read``/``snap``.

    This only picks the viewer to build before any reading has arrived - a reading that answers with
    its own ready-made ``DataWithAxes`` (see :func:`measurement`'s ``get`` docstring) can still carry
    more than one labeled curve; what matters here is only that it's a 1D shape, so the viewer is a
    ``Viewer1D`` either way.

    Raises for a shape with more than 2 dimensions: ``Quantity`` itself has no opinion on
    dimensionality at all (it's pure declaration, with no consumer in view), but only
    ``Viewer0D``/``Viewer1D``/``Viewer2D`` are wired up - nothing past a plain scalar, a 1D array or
    a 2D image, so far. Called eagerly, once per measurement, while building a row's toolbar (see
    :meth:`HardwareModule._fill_channel_toolbar`), so this fails at construction, before the device
    even opens, rather than later as an uncaught ``ViewerError`` deep inside a Qt paint callback.
    """
    if quantity.dim is DataDim.DataND:
        raise ValueError(
            f'{quantity.name!r}: shape has {len(quantity.shape)} dimensions, got {quantity.shape} - '
            f'only Viewer0D/Viewer1D/Viewer2D are wired up so far, so a plain scalar, a '
            f'1D array or a 2D image - nothing higher yet')
    return ViewersEnum[quantity.dim.name.replace('Data', 'Viewer')]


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
        self.quantity = quantity
        self.widget = QtWidgets.QWidget()
        self.viewer: ViewerBase = viewer_factory.get(_viewer_type(quantity).name, parent=self.widget,
                                                     title=quantity.name)
        self._listener: Listener | None = None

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
