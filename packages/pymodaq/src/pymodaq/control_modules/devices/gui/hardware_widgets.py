"""The pieces a device's GUI is built from, each driven by its device's :class:`Controller` only.

:class:`~pymodaq.control_modules.devices.gui.hardware_module.HardwareModule` puts them together in one window;
a host such as the Dashboard can place the same pieces wherever it wants instead. None of them
touches the plugin or the hardware thread.

- :class:`InstrumentBar`: the device's name, Ini., Settings and status line, and its settings tree.
- :class:`QuantityRow`: one row of a device - a control with its readback and the controls merged
  into it, or a measurement - as a toolbar with its own actions, status LED and state.
- :class:`QuantityViewer`: a standard data viewer subscribed to one quantity - passive, it shows
  whatever readings reach the :class:`Controller`, whoever triggered them.
"""
from __future__ import annotations

from weakref import ref

import numpy as np
from pyqtgraph.parametertree import ParameterTree
from qt_themes import get_theme
from qtpy import QtWidgets
from qtpy.QtCore import QMetaObject, QObject, QSignalBlocker, Qt, Signal
from qtpy.QtGui import QColor, QFontMetrics

from pymodaq_data.data import DataDim, DataRaw, DataWithAxes

from pymodaq_gui.managers.action_manager import ActionManager
from pymodaq_gui.parameter.utils import get_param_from_name
from pymodaq_gui.plotting.data_viewers.base import ViewerBase, ViewersEnum
from pymodaq_gui.plotting.data_viewers.viewer import viewer_factory
from pymodaq_gui.utils.widget_sync import SyncMode, ValueSync, make_property_getter, make_property_setter
from pymodaq_gui.utils.widgets.multistate_led import MultistateLED

from pymodaq.control_modules.enums import ActionIconNames
from pymodaq.control_modules.devices.capabilities import Access, Quantity, toolbar_widgets
from pymodaq.control_modules.devices.controller import Controller, Listener, OwnershipError
from pymodaq.control_modules.devices.gui.representations import RepresentationFactory, RepresentationRule, representation_of

__all__ = ['InstrumentBar', 'QuantityRow', 'QuantityViewer', 'caption_width', 'rows_of']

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


class InstrumentBar(QObject, ActionManager):
    """A device's instrument part: its name, **Ini.** (open/close the device), **Settings**, its
    status line - as a toolbar (:attr:`toolbar`) - and its settings tree (:attr:`settings_tree`),
    both the host's to place.

    Driven by *controller* only: **Ini.** queues ``ini_hardware``/``close_hardware`` on its hardware
    thread, and the status line follows ``device_status``/``device_error``; :meth:`show_message`
    lets the host (its rows) write to it too. :attr:`about_to_close` fires before the device is
    closed from here, :attr:`settings_toggled` when **Settings** is clicked - showing the tree is
    the host's job, :meth:`set_settings_checked` keeps the button in step when the host hides it.

    The settings tree is the :class:`Controller`'s own GUI-side copy; its edits are relayed once, by
    the :class:`Controller` itself (``_relay_settings_change``), however many hosts show it.
    """

    settings_toggled = Signal(bool)
    about_to_close = Signal()

    def __init__(self, controller: Controller, title: str, parent: QObject | None = None) -> None:
        QObject.__init__(self, parent)
        bar = QtWidgets.QToolBar('Instrument')
        ActionManager.__init__(self, toolbar=bar)
        self.reference_toolbar(INSTRUMENT_TOOLBAR, bar)
        self.controller = controller
        self.title = title
        self.status_label = QtWidgets.QLabel('not open')
        theme = _colors()

        title_label = QtWidgets.QLabel(title)
        title_label.setStyleSheet('font-weight: bold; font-size: 11pt;')
        self.add_widget('title', title_label, toolbar=INSTRUMENT_TOOLBAR)
        bar.addSeparator()
        self.add_action('ini', 'Ini.', ActionIconNames.INI, 'Open the device (uncheck to close it)',
                        checkable=True, icon_color=theme.red, icon_checked_color=theme.green,
                        toolbar=INSTRUMENT_TOOLBAR)
        self.connect_action('ini', lambda *_: self._set_device_open(self.get_action('ini').isChecked()))
        self.add_action('show_settings', 'Settings', 'settings', 'Show or hide the device settings',
                        checkable=True, icon_checked_color=theme.green, toolbar=INSTRUMENT_TOOLBAR)
        self.connect_action('show_settings', lambda *_: self.settings_toggled.emit(
            self.get_action('show_settings').isChecked()))
        bar.addSeparator()
        spacer = QtWidgets.QWidget()  # pushes the status to the right end of the toolbar
        spacer.setSizePolicy(QtWidgets.QSizePolicy.Policy.Expanding, QtWidgets.QSizePolicy.Policy.Preferred)
        self.add_widget('spacer', spacer, toolbar=INSTRUMENT_TOOLBAR)
        self.add_widget('status', self.status_label, toolbar=INSTRUMENT_TOOLBAR)

        self.settings_tree = ParameterTree(showHeader=False)
        self.settings_tree.setParameters(controller.settings, showTop=False)

        controller.device_status.connect(self._on_status)
        controller.device_error.connect(self._on_error)
        if controller.connected:  # made after the device opened (a dock or a row shown later): no status comes
            self._show_open(True)
            self.status_label.setText('open')

    def initialize(self) -> None:
        """Open the device on its hardware thread. The status line reports the result."""
        QMetaObject.invokeMethod(self.controller.thread, 'ini_hardware', Qt.ConnectionType.QueuedConnection)

    def close_device(self) -> None:
        """Close the device on its hardware thread, after :attr:`about_to_close`."""
        self.about_to_close.emit()
        QMetaObject.invokeMethod(self.controller.thread, 'close_hardware', Qt.ConnectionType.QueuedConnection)

    def _set_device_open(self, opened: bool) -> None:
        if opened:
            self.initialize()
        else:
            self.close_device()

    def show_message(self, text: str) -> None:
        self.status_label.setText(text)

    def set_settings_checked(self, checked: bool) -> None:
        """The host showed or hid the settings itself: the button follows (``setChecked`` fires no click)."""
        self.get_action('show_settings').setChecked(checked)

    def _on_status(self, connected: bool, info: str) -> None:
        self.status_label.setText(f"{'open' if connected else 'closed'}: {info}")
        self._show_open(connected)

    def _show_open(self, connected: bool) -> None:
        """Ini. checked and green while the device is open, without opening or closing it."""
        ini = self.get_action('ini')
        ini.blockSignals(True)
        ini.setChecked(connected)
        ini.blockSignals(False)
        ini.set_icon(ActionIconNames.INI, _colors().green if connected else _colors().red)

    def _on_error(self, message: str) -> None:
        self.status_label.setText(f'error: {message}')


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


class QuantityRow(QObject, ActionManager):
    """One row of a device, as a toolbar (:attr:`toolbar`) the host places wherever it wants.

    A row is a measurement, or a control together with its readback (shown in the same row: its
    display and its read/grab actions read the readback) and the binary controls merged into it
    (``merge_into``, each a checkable action). Its channels are :attr:`channels`. Name, status LED,
    display, value widget, slider, actions and Show Graph sit in fixed-width slots, so the actions of
    every row of a host line up when *name_width* is the same for all (see :func:`caption_width`). *caption*
    replaces the name slot's text: a host showing the rows of several devices together names the device too.

    It talks to its device through *controller* only and reacts to the controller's signals for its
    own channels only, so any number of rows - of any number of devices - can live in one host. Its
    actions are its own (``get_action(f'{channel}_read')`` …), so two devices declaring the same
    quantity name never collide. What is the host's to decide goes out as signals: :attr:`message`, a
    status-line text (an error, a refusal), and :attr:`show_graph_toggled`, a Show Graph click - the
    host places the view (see :class:`QuantityViewer`) and calls :meth:`set_graph_checked` if the
    view is closed some other way.
    """

    message = Signal(str)                   # a status line for the host: 'error: ...'
    show_graph_toggled = Signal(str, bool)  # (channel, shown): the host shows or hides that view

    def __init__(self, controller: Controller, quantity: Quantity, quantities: dict[str, Quantity],
                 merged: list[Quantity] | None = None, name_width: int = 0, grab_period_ms: float = 200.0,
                 parent: QObject | None = None, caption: str | None = None) -> None:
        QObject.__init__(self, parent)
        bar = QtWidgets.QToolBar(quantity.name)
        ActionManager.__init__(self, toolbar=bar)  # the row's toolbar is ActionManager's own `toolbar`
        self.reference_toolbar(quantity.name, bar)
        self.controller = controller
        self.name = quantity.name
        self._quantities = quantities
        self._merged = list(merged or [])
        self._name_width = name_width
        self._caption = caption  # the text of the name slot; by default the quantity's own caption
        self._grab_period_ms = grab_period_ms
        self._attached = True
        channel = quantity.readback or self.name
        self.channels: list[str] = [self.name] + ([channel] if channel != self.name else []) + \
            [m.name for m in self._merged]
        self.value_widgets: dict[str, QtWidgets.QWidget] = {}
        self.sliders: dict[str, QtWidgets.QSlider] = {}
        self.displays: dict[str, QtWidgets.QLabel] = {}
        # a quantity's name: a ValueSync every widget showing it is bound to (FROM_SYNC: the device's
        # confirmed value drives the widgets, not the other way - each widget's own edit still writes
        # through _write as before). Setting .value fans out to all of them, blockSignals handled by
        # the sync itself. See pymodaq_gui.utils.widget_sync.
        self._syncs: dict[str, ValueSync] = {}
        self.pending: set[str] = set()  # writes sent, until Controller reports them settled
        self.failed: set[str] = set()  # writes the plugin rejected, or that never settled
        self.reading: set[str] = set()  # one-shot reads in flight
        self.grabbing: set[str] = set()  # channels whose Grab is checked
        self.used_slots: set[str] = set()  # the fixed slots ('display', 'value', 'slider') this row fills
        self._fill_toolbar(quantity)
        # Closed from construction: a click while closed would reach the hardware thread's silent
        # no-op for a closed device, with no feedback at all - _on_status enables the row on connect.
        self.toolbar.setEnabled(controller.connected)

        controller.device_status.connect(self._on_status)
        controller.written.connect(self._on_written)
        controller.settled.connect(self._on_settled)
        controller.write_failed.connect(self._on_write_failed)
        controller.action_done.connect(self._on_action_done)
        controller.action_failed.connect(self._on_action_failed)
        controller.read_failed.connect(self._on_read_failed)
        controller.new_reading.connect(self._on_new_reading)
        controller.poll_stopped.connect(self._on_poll_stopped)
        self._refresh_led()

    def show_slots(self, slots) -> None:
        """Keep the empty slots of *slots* only: a host whose rows never use a slot drops it from every row,
        so their actions line up without a column of blank space"""
        for slot in SLOTS:
            name = f'{self.name}_{slot}_slot'
            if self.has_action(name):
                self.set_action_visible(name, slot in slots)

    def set_name_width(self, width: int) -> None:
        """Resize the name slot: the host keeps its rows aligned as it adds and removes some"""
        self._name_width = width
        self.caption_label.setFixedWidth(width)

    def detach(self) -> None:
        """Stop sending anything to the device: its host let go of it (a widget can still emit after)."""
        self._attached = False

    # ── Building ─────────────────────────────────────────────────────────────

    def _fill_toolbar(self, quantity: Quantity) -> None:
        """Name, display, value, actions, show graph: each row has the same slots, so the actions line up.

        The row is named after the quantity. A control's readback, when it has one, is the channel the
        display and the actions read.
        """
        row = self.name
        is_measurement = quantity.access is Access.MEASUREMENT
        channel = quantity.readback or row
        has_display = is_measurement or bool(quantity.readback)

        self.led = MultistateLED(states=_led_states(), size=12, readonly=True)  # the row status: see led_state
        self.add_widget(f'{row}_led', self.led, toolbar=row)
        label = QtWidgets.QLabel(self._caption or _caption(quantity))  # shown; the name stays the identifier
        label.setStyleSheet(f'color: {_access_color(quantity)}; font-weight: bold; '
                            f'letter-spacing: {CAPTION_LETTER_SPACING}px;')
        label.setFixedWidth(self._name_width)
        self.caption_label = label
        kind = 'measurement: read from the device' if is_measurement else 'control: set on the device'
        label.setToolTip(f'{row} ({kind})')
        self.add_widget(f'{row}_name', label, toolbar=row)

        widgets = _row_widgets(quantity, self._quantities)
        bar = self.toolbar
        bar.addSeparator()
        if has_display:
            self._add_display(channel)
            self.used_slots.add('display')
        else:
            self._add_placeholder('display', DISPLAY_WIDTH)
        bar.addSeparator()
        if 'value' in widgets or 'toggle' in widgets or 'selector' in widgets:
            self._add_representation(quantity)
            self.used_slots.add('value')
        else:
            self._add_placeholder('value', VALUE_WIDTH)
        if 'slider' in widgets:
            self._add_slider(quantity)
            self.used_slots.add('slider')
        else:
            self._add_placeholder('slider', SLIDER_WIDTH)
        bar.addSeparator()
        if 'read' in widgets or 'label' in widgets:
            self._add_read_action(channel, 'Read', ActionIconNames.SNAP)
        if 'snap' in widgets:
            self._add_read_action(channel, 'Snap', ActionIconNames.SNAP)
        if 'grab' in widgets:
            self._add_grab_action(channel)
        # always the control's own channel: an action is declared on it, never on its readback
        for action_name in quantity.actions:
            if action_name in widgets:
                self._add_action_button(action_name)
        for merged in self._merged:
            self._add_merged_action(merged)
        if 'show_graph' in widgets:
            _viewer_type(self._quantities[channel])  # fails now, at construction, for a shape
            # nothing here can render - the same check a QuantityViewer would otherwise only hit
            # much later, deep inside a Qt paint callback, the first time Show Graph is clicked
            bar.addSeparator()
            self._add_show_graph_action(channel)

    def _add_placeholder(self, slot: str, width: int) -> None:
        """An empty column, so that a row without this slot keeps the others aligned."""
        spacer = QtWidgets.QWidget()
        spacer.setFixedWidth(width)
        self.add_widget(f'{self.name}_{slot}_slot', spacer, toolbar=self.name)

    def _add_display(self, channel: str) -> None:
        display = QtWidgets.QLabel('-')
        display.setFixedWidth(DISPLAY_WIDTH)
        display.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self.displays[channel] = display
        self.add_widget(f'{self.name}_display', display, toolbar=self.name)

    def _add_read_action(self, channel: str, text: str, icon: str) -> None:
        self.add_action(f'{channel}_read', text, icon, f'{text} the value once', toolbar=self.name)
        self.connect_action(f'{channel}_read', lambda *_, channel=channel: self._read(channel))

    def _add_grab_action(self, channel: str) -> None:
        theme = _colors()
        self.add_action(f'{channel}_grab', 'Grab', ActionIconNames.GRAB, 'Follow the value continuously',
                        checkable=True, icon_checked=ActionIconNames.GRAB_STOP,
                        icon_checked_color=theme.green, toolbar=self.name)
        self.connect_action(f'{channel}_grab', lambda *_, channel=channel: self._set_grabbing(
            channel, self.get_action(f'{channel}_grab').isChecked()))

    def _add_action_button(self, action_name: str) -> None:
        """The row control's one declared action as a button, its look taken from the declared
        :class:`~pymodaq.control_modules.devices.capabilities.Action` (icon and label).

        A ``checkable`` one (e.g. a hardware dark-reference toggle) stays pressed between clicks
        instead of firing once; its new checked state is read off the button itself and passed along,
        since ``_run_action`` otherwise has no way to know which way it just flipped."""
        name = self.name
        action = self._quantities[name].actions[action_name]
        label = action.label or action_name.replace('_', ' ').title()
        self.add_action(f'{name}_{action_name}', label, action.icon, f'{label} this control', toolbar=name,
                        checkable=action.checkable, **action.opts)
        button_name = f'{name}_{action_name}'
        if action.checkable:
            self.connect_action(button_name, lambda *_, name=name, action_name=action_name, button_name=button_name:
                                self._run_action(name, action_name, self.get_action(button_name).isChecked()))
        else:
            self.connect_action(button_name, lambda *_, name=name, action_name=action_name:
                                self._run_action(name, action_name))

    def _add_merged_action(self, quantity: Quantity) -> None:
        """A binary control (``merge_into``) as a checkable action in this row, e.g. an axis's enable
        button, right next to its move controls instead of in a row of its own."""
        theme = _colors()
        label = _caption(quantity)
        self.add_action(f'{quantity.name}_merged', label, '', f'Toggle {label.lower()}', checkable=True,
                        icon_checked_color=theme.green, toolbar=self.name)
        self.connect_action(f'{quantity.name}_merged', lambda *_, quantity=quantity: self._write(
            quantity.name, quantity.values[1] if self.get_action(f'{quantity.name}_merged').isChecked()
            else quantity.values[0]))
        action = self.get_action(f'{quantity.name}_merged')
        self.sync_for(quantity.name).bind(
            action, setter=lambda v: action.setChecked(quantity.values.index(v) == 1),
            mode=SyncMode.FROM_SYNC, init_from=None)

    def _add_show_graph_action(self, channel: str) -> None:
        self.add_action(f'{channel}_show_graph', 'Show Graph', 'bid_landscape', 'Show or hide the graph',
                        checkable=True, icon_checked='bid_landscape', icon_checked_color=_colors().green,
                        toolbar=self.name)
        self.connect_action(f'{channel}_show_graph', lambda *_, channel=channel: self.show_graph_toggled.emit(
            channel, self.get_action(f'{channel}_show_graph').isChecked()))

    def set_graph_checked(self, channel: str, checked: bool) -> None:
        """The host showed or closed *channel*'s view itself: the Show Graph button follows, unfired."""
        if self.has_action(f'{channel}_show_graph'):
            action = self.get_action(f'{channel}_show_graph')
            action.blockSignals(True)
            action.setChecked(checked)
            action.blockSignals(False)

    def _add_representation(self, quantity: Quantity) -> None:
        """The one widget showing/editing this control's value - a spinbox, selector or toggle,
        picked by :func:`~pymodaq.control_modules.devices.gui.representations.representation_of` and built from
        the matching :class:`~pymodaq.control_modules.devices.gui.representations.RepresentationRule`, or
        ``quantity.widget_class`` in its place when one was declared (see
        :func:`~pymodaq.control_modules.devices.capabilities.control`)."""
        kind = representation_of(quantity)
        rule = RepresentationFactory.create(kind)
        widget = (quantity.widget_class or rule.default_class)()
        if quantity.widget_class is not None:
            _check_representation_compatible(widget, rule, quantity, kind)
        widget.setFixedWidth(VALUE_WIDTH)
        if kind == 'value':
            widget.setRange(-1e12 if quantity.lo is None else quantity.lo,
                            1e12 if quantity.hi is None else quantity.hi)
            if quantity.units:
                widget.setSuffix(f' {quantity.units}')
        elif kind == 'selector':
            widget.addItems([str(v) for v in quantity.values])
        elif kind == 'toggle':
            widget.setCheckable(True)
            widget.setText(str(quantity.values[0]))
        if quantity.setting and kind in ('value', 'selector'):
            self._watch_setting_backed_domain(quantity, widget, kind)

        widget_ref = ref(widget)
        getter = make_property_getter(widget_ref, rule.property_name)
        setter = make_property_setter(widget_ref, rule.property_name)

        def on_commit(*_args, quantity=quantity, rule=rule, getter=getter, widget=widget):
            value = rule.from_widget(getter(), quantity)
            if rule.extra_setter is not None:  # optimistic, e.g. a toggle's own text - matches the
                rule.extra_setter(widget, value)  # instant checked-state change Qt already made
            self._write(quantity.name, value)
        getattr(widget, rule.commit_signal).connect(on_commit)

        self.value_widgets[quantity.name] = widget
        self.add_widget(f'{quantity.name}_{kind}', widget, toolbar=self.name)

        def set_value(value, setter=setter, rule=rule, quantity=quantity, widget=widget):
            setter(rule.to_widget(value, quantity))
            if rule.extra_setter is not None:
                rule.extra_setter(widget, value)
        self.sync_for(quantity.name).bind(widget, setter=set_value, mode=SyncMode.FROM_SYNC, init_from=None)

    def _watch_setting_backed_domain(self, quantity: Quantity, widget: QtWidgets.QWidget, kind: str) -> None:
        """Keep a ``setting=``-backed representation's domain live from its backing ``Parameter``'s
        own ``limits`` - the runtime counterpart of ``capabilities.py``'s declaration-time
        derivation, for a plugin that discovers its real choices only once open. Watches
        ``Controller.settings``'s own copy (the GUI-thread mirror), since this runs in the GUI
        thread. Never ``'toggle'``: its two values pick the representation itself, not a domain
        that can resize later.
        """
        param = get_param_from_name(self.controller.settings, quantity.setting)
        if param is None:
            return

        def _refresh(_param, limits, widget=widget, quantity=quantity, kind=kind):
            if kind == 'selector':
                quantity.values = list(limits.keys()) if isinstance(limits, dict) else list(limits)
                current = widget.currentText()
                items = [str(v) for v in quantity.values]
                with QSignalBlocker(widget):
                    widget.clear()
                    widget.addItems(items)
                    if current in items:
                        widget.setCurrentText(current)
            else:
                quantity.lo, quantity.hi = limits[0], limits[1]
                with QSignalBlocker(widget):
                    widget.setRange(-1e12 if quantity.lo is None else quantity.lo,
                                    1e12 if quantity.hi is None else quantity.hi)

        param.sigLimitsChanged.connect(_refresh)

    def _add_slider(self, quantity: Quantity) -> None:
        """A slider over the declared range. It writes when released, or at once for keyboard and wheel steps."""
        slider = QtWidgets.QSlider(Qt.Orientation.Horizontal)
        slider.setRange(0, SLIDER_STEPS)
        slider.setFixedWidth(SLIDER_WIDTH)
        slider.sliderReleased.connect(lambda: self._write(quantity.name, self._slider_value(quantity.name)))
        slider.valueChanged.connect(lambda _: None if slider.isSliderDown() else
                                    self._write(quantity.name, self._slider_value(quantity.name)))
        self.sliders[quantity.name] = slider
        self.add_widget(f'{quantity.name}_slider', slider, toolbar=self.name)

        def set_slider(value, slider=slider, quantity=quantity):
            lo, hi = _range_of(quantity)
            # hi == lo is a degenerate (but not rejected) range - nothing to position the slider
            # along, so it just stays put instead of dividing by zero.
            slider.setValue(0 if hi == lo else round((value - lo) / (hi - lo) * SLIDER_STEPS))
        self.sync_for(quantity.name).bind(slider, setter=set_slider, mode=SyncMode.FROM_SYNC, init_from=None)

    def _slider_value(self, name: str) -> float:
        lo, hi = _range_of(self._quantities[name])
        return lo + (hi - lo) * self.sliders[name].value() / SLIDER_STEPS

    def sync_for(self, name: str) -> ValueSync:
        """The :class:`ValueSync` every widget showing *name* is bound to (FROM_SYNC), created on
        first use. Setting its ``.value`` fans out to all of them; see pymodaq_gui.utils.widget_sync."""
        if name not in self._syncs:
            self._syncs[name] = ValueSync()
        return self._syncs[name]

    # ── Requests to the device ───────────────────────────────────────────────

    def _refused(self, name: str, exc: OwnershipError) -> None:
        """Another owner (an extension's run) drives *name*: show it the way a rejected write is shown."""
        self.failed.add(name)
        self._refresh_led()
        self.message.emit(f'error: {exc}')

    def _set_grabbing(self, name: str, grabbing: bool) -> None:
        if grabbing:
            self.grabbing.add(name)
            self._start_grab(name)
        else:
            try:
                self.controller.stop_poll(name)
            except OwnershipError as exc:
                self._set_grab_checked(name, True)  # still polled: the button keeps saying so
                self._refused(name, exc)
                return
            self.grabbing.discard(name)
        self._refresh_led()

    def _start_grab(self, name: str) -> None:
        if self.controller.connected:  # a grab restarts when the device opens again
            try:
                self.controller.poll(name, self._grab_period_ms)
            except OwnershipError as exc:
                self.grabbing.discard(name)
                self._set_grab_checked(name, False)
                self._refused(name, exc)

    def uncheck_grabs(self) -> None:
        """Before the device closes: every Grab button unchecked (closing releases every poll anyway)."""
        for name in list(self.grabbing):
            self.get_action(f'{name}_grab').setChecked(False)

    def _set_grab_checked(self, name: str, checked: bool) -> None:
        if self.has_action(f'{name}_grab'):
            action = self.get_action(f'{name}_grab')
            action.blockSignals(True)
            action.setChecked(checked)
            action.blockSignals(False)

    def _write(self, name: str, value: object) -> None:
        # A widget can still emit after the device is released, or once it is closed: a value box loses the
        # focus when the closed row is disabled, and commits its edit. Nothing to send then.
        if self._attached and self.controller.connected:
            try:
                self.controller.write(name, value)
            except OwnershipError as exc:
                self.pending.discard(name)
                confirmed = getattr(self.controller, name)
                if confirmed is not None:  # the widget shows the real value again
                    sync = self.sync_for(name)
                    sync.set_value(confirmed, emit=False)
                    sync.value_changed.emit(sync.value)  # even when unchanged: the widget itself moved
                self._refused(name, exc)
                return
            self.pending.add(name)
            self.failed.discard(name)
            self._refresh_led()

    def _read(self, name: str) -> None:
        if self._attached:
            try:
                self.controller.read(name, lambda data: self._on_reading(name, data))
            except OwnershipError as exc:
                self._refused(name, exc)
                return
            self.reading.add(name)
            self._refresh_led()

    def _run_action(self, name: str, action_name: str, checked: bool | None = None) -> None:
        """Call one of the row control's declared actions. Only queues the request - ``run_action`` is
        a queued cross-thread call, so nothing about the action having run, let alone succeeded, is
        known yet; see :meth:`_on_action_done` for the side effects that depend on that.

        *checked* is the button's new state for a ``checkable`` action, read off the button by the
        caller (see :meth:`_add_action_button`); ``None`` for a plain action."""
        if not self._attached:
            return
        try:
            self.controller.run_action(name, action_name, checked)
        except OwnershipError as exc:  # never for stop=: an interrupting action is always allowed
            self._refused(name, exc)

    # ── The row's status LED ─────────────────────────────────────────────────

    def led_state(self) -> str:
        """closed: device shut. rejected: last write or action failed. pending: write pending or
        settling. active: read or grab in progress. idle: none of the above."""
        if not self.controller.connected:
            return 'closed'
        if any(n in self.failed for n in self.channels):
            return 'rejected'
        if any(n in self.pending for n in self.channels):
            return 'pending'
        if any(n in self.reading or n in self.grabbing for n in self.channels):
            return 'active'
        return 'idle'

    def led_color(self) -> QColor:
        """The QColor of :meth:`led_state`'s current state, e.g. to compare with a theme colour."""
        return QColor(dict(_led_states())[self.led_state()])

    def _refresh_led(self) -> None:
        self.led.set_state(self.led_state())

    # ── Signals from the controller, for this row's channels only ───────────

    def _on_status(self, connected: bool, _info: str) -> None:
        self.toolbar.setEnabled(connected)  # nothing in it is safe to click before this
        if not connected:
            # Any write, settle or one-shot read in flight when the device dropped has no watcher
            # left to ever confirm or fail it - unlike grabbing, which a reconnect below restarts
            # itself, nothing else clears these, so a reconnected row would otherwise show
            # pending/rejected forever.
            self.pending.clear()
            self.failed.clear()
            self.reading.clear()
        self._refresh_led()
        if connected:
            for name in self.channels:
                quantity = self._quantities[name]
                if quantity.access is Access.CONTROL:
                    self._sync_initial_value(quantity)
            for name in list(self.grabbing):  # _start_grab drops a grab another owner now drives
                self._start_grab(name)
                if name in self.grabbing:
                    # closing with Ini. unchecked it: the grab resumes, and its button says so again
                    self._set_grab_checked(name, True)

    def _on_new_reading(self, name: str, data: object, _read_time: float) -> None:
        if name in self.channels:
            self._on_reading(name, data)

    def _on_reading(self, name: str, data: object) -> None:
        self.reading.discard(name)
        self.failed.discard(name)  # a recovered read clears a previous one's rejected state
        self._refresh_led()
        if name in self.displays:
            self.displays[name].setText(self._display_text(name, data))

    def _display_text(self, name: str, data: object) -> str:
        units = self._quantities[name].units
        if isinstance(data, DataWithAxes):
            if len(data.data) > 1:
                # The toolbar's own text display has no legend to show every curve by name in -
                # a count and the max *across all of them* (not silently just the first curve's
                # own, which said nothing about there being more than one at all) is what fits.
                overall_max = max(np.nanmax(arr) for arr in data.data)
                text = f'{len(data.data)} curves {data.data[0].shape} max {overall_max:.3g}'
                return f'{text} {units}' if units else text
            data = data.data[0]
        text = _format(data)
        return f'{text} {units}' if units and np.asarray(data).size == 1 else text

    def _on_read_failed(self, name: str, message: str) -> None:
        if name not in self.channels:
            return
        self.reading.discard(name)
        self.failed.add(name)
        self._refresh_led()
        self.message.emit(f'error: {name}: {message}')

    def _on_write_failed(self, name: str, message: str) -> None:
        """A rejected write, a write timeout, or a readback that never settled (Controller's message)."""
        if name not in self.channels:
            return
        self.pending.discard(name)
        self.failed.add(name)
        self._refresh_led()
        self.message.emit(f'error: {name}: {message}')

    def _on_written(self, name: str, value: object) -> None:
        """The plugin confirmed the write. The row stays pending (orange) until :meth:`_on_settled`:
        at once for a control with nothing to settle, once the readback reaches the target otherwise.
        Every widget bound to this quantity's sync - value widget, slider, a merged control's action,
        any number of them - updates to the confirmed value, without writing it back."""
        if name in self.channels:
            self.sync_for(name).value = value

    def _on_settled(self, name: str, _value: object) -> None:
        if name not in self.channels:
            return
        self.pending.discard(name)
        self.failed.discard(name)
        self._refresh_led()

    def _on_action_done(self, name: str, action_name: str, result: object) -> None:
        """An action's callback ran without raising. ``interrupts=True`` also clears any
        pending/rejected state (``Controller`` ends the settle watch itself), done here rather than
        optimistically on click, so a failing one (:meth:`_on_action_failed`) leaves the row
        untouched instead of showing a false "stopped" state.

        A non-``None`` result updates every widget showing this control (e.g. Stop reporting where
        it froze), the same fan-out a write uses - but not through _on_written, since this isn't one."""
        if name not in self.channels:
            return
        action = self._quantities[name].actions.get(action_name)
        if action is not None and action.interrupts:
            self.pending.discard(name)
            self.failed.discard(name)
            self._refresh_led()
        if result is not None:
            self.sync_for(name).value = result

    def _on_action_failed(self, name: str, action_name: str, message: str) -> None:
        """An action's callback raised - e.g. a real stop the hardware refused. Turns the row red, the
        same way a rejected write does. Does not touch pending state (nor does ``Controller`` its
        settle watch): nothing about a move already underway changed because this action failed."""
        if name not in self.channels:
            return
        self.failed.add(name)
        self._refresh_led()
        self.message.emit(f'error: {name}: {message}')

    def _on_poll_stopped(self, name: str) -> None:
        """A poll ended - this row's own Grab unchecked, or another owner's forced claim: a Grab
        button left checked would claim a grab nobody runs any more."""
        if name in self.grabbing:
            self.grabbing.discard(name)
            self._set_grab_checked(name, False)
            self._refresh_led()

    def _sync_initial_value(self, quantity: Quantity) -> None:
        """Right after connecting, push *quantity*'s real current value into its own widget,
        instead of leaving it at whatever its construction default happened to be (a combo box's
        first item, a spinbox at 0) until the first write confirmation finally corrects it.

        A ``setting=``-backed control's real current value already sits in ``controller.settings``
        (built from the plugin's own params/``params_state``) - no hardware access needed at all,
        and ``setting=``/``get=`` are mutually exclusive (see ``capabilities.py``'s ``control()``),
        so this is checked first, ahead of ``get=``.

        Otherwise, a control with its own ``get=`` answers a cheap one-shot read the same way a
        Read click would; unlike a plain ``Read``, the result also goes straight into this
        control's own widget sync (a read alone never does that - only a confirmed write does, see
        ``_on_written``), which is the whole point here. A control declaring neither has no way to
        be known from here at all - nothing above the hardware thread can read the plugin directly
        (see ``devices/gui/README.md``) - so its widget just keeps its construction default.
        """
        name = quantity.name
        if quantity.setting:
            param = get_param_from_name(self.controller.settings, quantity.setting)
            if param is not None:
                self.sync_for(name).value = param.value()
            return
        if quantity.get is not None:
            def _on_initial_value(data, name=name):
                self.sync_for(name).value = data
            try:
                self.controller.read(name, _on_initial_value)
            except OwnershipError:
                pass  # its owner's own writes will bring the widget up to date


def _check_representation_compatible(widget: QtWidgets.QWidget, rule: RepresentationRule,
                                     quantity: Quantity, kind: str) -> None:
    """The real ``widget_class=`` compatibility check, done here with a real instance in hand -
    not in ``capabilities.py``, which stays Qt-free (see :class:`RepresentationRule`).

    Also checks the one method :meth:`QuantityRow._add_representation` calls unconditionally right
    after this, past the generic property/commit-signal check above: ``addItems`` for a
    ``'selector'``, ``setCheckable`` for a ``'toggle'`` - otherwise a mismatched ``widget_class``
    passes this check but still raises moments later, an ``AttributeError`` that points at neither
    ``quantity.name`` nor the actual missing capability.
    """
    meta = widget.metaObject()
    if meta.indexOfProperty(rule.property_name) == -1:
        raise ValueError(
            f'widget_class={type(widget).__name__} has no {rule.property_name!r} property, '
            f'needed for {quantity.name!r}\'s representation')
    if not hasattr(widget, rule.commit_signal):
        raise ValueError(
            f'widget_class={type(widget).__name__} has no {rule.commit_signal!r} signal, '
            f'needed for {quantity.name!r}\'s representation')
    if kind == 'selector' and not hasattr(widget, 'addItems'):
        raise ValueError(
            f'widget_class={type(widget).__name__} has no addItems method, '
            f'needed for {quantity.name!r}\'s selector representation')
    if kind == 'toggle' and not hasattr(widget, 'setCheckable'):
        raise ValueError(
            f'widget_class={type(widget).__name__} has no setCheckable method, '
            f'needed for {quantity.name!r}\'s toggle representation')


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
