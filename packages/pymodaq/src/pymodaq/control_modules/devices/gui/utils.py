"""What the pieces of a device's GUI share: column widths, colours, captions, and which quantities get a row."""
from __future__ import annotations

import numpy as np
from qt_themes import get_theme
from qtpy import QtWidgets
from qtpy.QtGui import QColor, QFontMetrics

from pymodaq_data.data import DataDim

from pymodaq_gui.plotting.data_viewers.base import ViewersEnum

from pymodaq.control_modules.devices.capabilities import Access, Quantity, toolbar_widgets

__all__ = ['caption_width', 'rows_of', 'row_action_count']

INSTRUMENT_TOOLBAR = 'instrument'

DISPLAY_WIDTH = 150  # fixed columns: every row's actions start at the same position
VALUE_WIDTH = 130
SLIDER_WIDTH = 120
SLIDER_STEPS = 1000  # a slider maps its range onto this many steps
ACTION_WIDTH = 44  # room for one toolbar button
CAPTION_LETTER_SPACING = 1  # px, a row's name
SLOTS = ('display', 'value', 'slider')  # the fixed-width columns of a row, between its name and its actions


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


def rows_of(capabilities) -> tuple[list[Quantity], dict[str, list[Quantity]]]:
    """The quantities that get a row of their own, in declaration order (measurements first), and
    the controls merged into each row (``merge_into``). A readback is shown in its control's row and
    a merged control in its target's, so neither gets one."""
    quantities = capabilities.measurements + capabilities.controls
    merged_into: dict[str, list[Quantity]] = {}
    for control in capabilities.controls:
        if control.merge_into:
            merged_into.setdefault(control.merge_into, []).append(control)
    merged_names = {c.name for controls in merged_into.values() for c in controls}
    linked = {q.readback for q in capabilities.controls if q.readback} | merged_names
    return [q for q in quantities if q.name not in linked], merged_into


def _row_widgets(quantity: Quantity, quantities: dict[str, Quantity]) -> list[str]:
    """The toolbar widgets of *quantity*'s row: its own, plus its readback's when it has one."""
    widgets = toolbar_widgets(quantity)
    channel = quantity.readback or quantity.name
    if channel != quantity.name:
        widgets += [w for w in toolbar_widgets(quantities[channel]) if w not in widgets]
    return widgets


def _action_count(widgets: list[str]) -> int:
    """How many buttons a row adds for *widgets*: read and label share one slot."""
    count = 1 if ('read' in widgets or 'label' in widgets) else 0
    count += sum(1 for w in ('snap', 'grab', 'show_graph') if w in widgets)
    not_a_button = {'value', 'selector', 'slider', 'toggle', 'show_controls', 'label',
                    'read', 'snap', 'grab', 'show_graph', 'save', 'history'}
    count += sum(1 for w in widgets if w not in not_a_button)  # stop, or any other declared action
    return count


def row_action_count(quantity: Quantity, quantities: dict[str, Quantity], merged: list[Quantity]) -> int:
    """How many action buttons *quantity*'s row ends up with, to size its host: its own, its
    readback's, and one per control merged into it."""
    return _action_count(_row_widgets(quantity, quantities)) + len(merged)


def _access_color(quantity: Quantity) -> str:
    """Measurements are blue and controls magenta, so the two kinds can be told apart at a glance."""
    colors = _colors()
    color = colors.blue if quantity.access is Access.MEASUREMENT else colors.magenta
    return QColor(color).name()  # a hex string, which a style sheet accepts
