"""What the pieces of a device's GUI share: column widths, colours, captions, and which quantities get a row."""
from __future__ import annotations

import numpy as np
from qtpy import QtWidgets
from qtpy.QtGui import QColor, QFontMetrics, QIcon

from pymodaq_data.data import DataDim

from pymodaq_gui.plotting.data_viewers.base import ViewersEnum
from pymodaq_gui.utils.status_palette import Status, StatusPalette
from pymodaq_gui.utils.styling import ThemeColor, create_color

from pymodaq.control_modules.devices.capabilities import Access, Quantity, toolbar_widgets
from pymodaq.control_modules.kind_icons import Kind, kind_icon

__all__ = ['caption_width']

INSTRUMENT_TOOLBAR = 'instrument'

DISPLAY_WIDTH = 150  # fixed columns: every row's actions start at the same position
VALUE_WIDTH = 130
SLIDER_WIDTH = 120
SLIDER_STEPS = 1000  # a slider maps its range onto this many steps
ACTION_WIDTH = 44  # room for one toolbar button
CAPTION_LETTER_SPACING = 1  # px, a row's name
SLOTS = ('display', 'value', 'slider')  # the fixed-width columns of a row, between its name and its actions


def _led_states() -> list[tuple[str, str]]:
    """The channel LED's five states, named for :meth:`QuantityRow.led_state`, in the colours of
    :class:`StatusPalette`, which follow the theme."""
    palette = dict(StatusPalette.as_states())
    return [
        ('closed', palette[Status.OFF].name()),
        ('rejected', palette[Status.CRITICAL].name()),
        ('pending', palette[Status.ERROR].name()),
        ('active', palette[Status.RUNNING].name()),
        ('idle', palette[Status.IDLE].name()),
    ]


def _caption(quantity: Quantity) -> str:
    """The text shown for a channel: its label (see :attr:`Quantity.label`), in capitals."""
    return quantity.label.upper()


def caption_width(captions) -> int:
    """The width of a row's name slot fitting every caption in *captions*, as the rows show them (bold)"""
    bold = QtWidgets.QLabel().font()
    bold.setBold(True)
    metrics = QFontMetrics(bold)
    # + CAPTION_LETTER_SPACING per character: the style sheet spaces the letters, the metrics do not know it
    return max((metrics.horizontalAdvance(text) + CAPTION_LETTER_SPACING * len(text) for text in captions),
               default=0) + 16


def _range_of(quantity: Quantity) -> tuple[float, float]:
    """The declared range, with 0 to 1 standing in for a missing limit."""
    lo = 0.0 if quantity.lo is None else quantity.lo
    hi = 1.0 if quantity.hi is None else quantity.hi
    return lo, hi


def _format(data) -> str:
    """A short text for a toolbar: the value of a scalar."""
    item = np.asarray(data).ravel()[0]
    return f'{item:.4g}' if np.issubdtype(np.asarray(data).dtype, np.number) else str(item)


def _shape_text(values: np.ndarray) -> str:
    """The shape of a reading, in words: a scalar, '512 pts', '256 × 512'"""
    if values.size == 1:
        return 'a scalar'
    return ' × '.join(str(n) for n in values.shape) + (' pts' if values.ndim == 1 else '')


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
    :meth:`DeviceWindow._fill_channel_toolbar`), so this fails at construction, before the device
    even opens, rather than later as an uncaught ``ViewerError`` deep inside a Qt paint callback.
    """
    if quantity.dim is DataDim.DataND:
        raise ValueError(
            f'{quantity.name!r}: shape has {len(quantity.shape)} dimensions, got {quantity.shape} - '
            f'only Viewer0D/Viewer1D/Viewer2D are wired up so far, so a plain scalar, a '
            f'1D array or a 2D image - nothing higher yet')
    return ViewersEnum[quantity.dim.name.replace('Data', 'Viewer')]


def _row_widgets(quantity: Quantity, quantities: dict[str, Quantity]) -> list[str]:
    """The toolbar widgets of *quantity*'s row: its own, plus its readback's when it has one."""
    widgets = toolbar_widgets(quantity)
    channel = quantity.readback or quantity.name
    if channel != quantity.name:
        widgets += [w for w in toolbar_widgets(quantities[channel]) if w not in widgets]
    return widgets


def _kind_icon(quantity: Quantity) -> QIcon:
    """The icon standing for *quantity*: whether it is read or set, and its own drawing when declared, else its
    kind's"""
    kind = Kind.STATE if quantity.values else Kind.from_dim(quantity.dim.name.replace('Data', '')[0])
    return kind_icon(kind, is_control=quantity.access is Access.CONTROL, icon=quantity.icon)


def _access_color(quantity: Quantity) -> str:
    """Measurements are blue and controls magenta, so the two kinds can be told apart at a glance."""
    color = create_color(ThemeColor.BLUE if quantity.access is Access.MEASUREMENT else ThemeColor.MAGENTA)
    return QColor(color).name()  # a hex string, which a style sheet accepts
