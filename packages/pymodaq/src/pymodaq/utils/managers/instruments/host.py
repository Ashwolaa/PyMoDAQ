"""Where a device's rows and viewers go in the Dashboard: what the Instruments panel's ticks and placements mean.

For each device of an :class:`~.model.InstrumentsModel`, :class:`DeviceHost` builds the pieces of
:mod:`pymodaq.control_modules.devices.gui` and places them:

- a **row** (a :class:`QuantityRow`: a control with its readback and the controls merged into it, or a
  measurement) is shown while it is ticked in the Instruments panel;
- a row's **Show Graph** opens a viewer of its channel (a :class:`QuantityViewer`, subscribed while open), as in a
  standalone :class:`~pymodaq.control_modules.devices.gui.device_window.DeviceWindow`; unchecking it closes the viewer, and
  so does unticking the row.

Each row is placed **common** - controls with the actuators, measurements with the detectors, viewers next to
the detectors' docks, as legacy modules are - or in its **device**'s own dock. In a common dock a row is a row of
its own, as a legacy module's is, with no device header: the device's Ini. and Settings are in the Instruments
panel. In its own dock, the device's rows sit under its instrument bar (name, Ini., Settings, a + menu showing or
hiding each of its rows as the panel's ticks do, status line). A row shows its name (see
:meth:`~.model.InstrumentsModel.row_name`), its device's title then its quantity's by default. A row's viewers go
where the row goes. :class:`CommonDocks` is the host's view of the common docks; the Dashboard
implements it.
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Protocol

from qtpy import QtWidgets
from qtpy.QtCore import QObject, Signal

from pymodaq_gui.parameter import Parameter, ParameterTree
from pymodaq_gui.plotting.utils.plot_utils import DetachablePanel
from pymodaq_gui.utils import Dock, DockArea
from pymodaq_gui.utils.styling import create_icon
from pymodaq_gui.utils.widgets.widget_with_label_title import WidgetWithLabelTitle
from pymodaq_utils.config import GlobalConfig
from pymodaq_utils.logger import get_module_name, set_logger

from pymodaq.control_modules.devices.capabilities import Access, Quantity
from pymodaq.control_modules.devices.gui import InstrumentBar, QuantityRow, QuantityViewer
from pymodaq.control_modules.devices.gui.utils import caption_width
from pymodaq.utils.managers.instruments.model import (
    DeviceInstrument, Instrument, InstrumentsModel, Placement, Role, quantity_key, quantity_label, quantity_role,
    split_key)

config = GlobalConfig()
logger = set_logger(get_module_name(__file__))

DEFAULT_GRAB_PERIOD_MS = config('pymodaq', 'device_window', 'grab_period_ms')
VIEWER_DOCK_SIZE = (350, 350)  # as a legacy detector's dock
DEVICE_DOCK_SIZE = (400, 300)


class CommonDocks(Protocol):
    """The docks a common row or viewer goes to, shared with the legacy modules"""

    def add_row(self, role: Role, row: QuantityRow) -> None:
        """Stack *row* with the actuators (controls) or the detectors (measurements), as a legacy module's row:
        its name and source button lined up with the modules' names and plugin selectors, reached by the dock's
        lock and its actions on all rows (see :meth:`QuantityRow.collective_action`)"""

    def remove_row(self, role: Role, row: QuantityRow) -> None:
        ...

    def update_alignment(self, role: Role) -> None:
        """Line up the rows of *role*'s dock again: a row's name changed"""

    def replace_row(self, role: Role, old: QuantityRow, new: QuantityRow) -> None:
        """Put *new* in place of *old*, in the same place of *role*'s dock: the row shows another quantity"""

    def add_viewer(self, name: str, title: str, widget: QtWidgets.QWidget) -> None:
        """A dock named *name* holding *widget*, next to the detectors' docks"""

    def remove_viewer(self, name: str) -> None:
        ...


@dataclass
class _Viewer:
    viewer: QuantityViewer
    head: str  # the row it was opened from, and is placed with


class _ViewerArea:
    """The viewers in a device's own dock, stacked: the same interface as :class:`CommonDocks`' viewers"""

    def __init__(self):
        self.widget = QtWidgets.QWidget()
        self.layout = QtWidgets.QVBoxLayout(self.widget)
        self.layout.setContentsMargins(0, 0, 0, 0)
        self._widgets: dict[str, QtWidgets.QWidget] = {}

    def add_viewer(self, name: str, _title: str, widget: QtWidgets.QWidget) -> None:
        self._widgets[name] = widget
        self.layout.addWidget(widget)

    def remove_viewer(self, name: str) -> None:
        widget = self._widgets.pop(name)
        self.layout.removeWidget(widget)
        widget.setParent(None)


class _AlignedRows:
    """Rows shown together, lined up: a column none of them fills (a value box among measurements) dropped, and
    with *names*, their names as wide as the longest, so their actions line up without blank space"""

    def __init__(self, names: bool = True):
        self.rows: list[QuantityRow] = []
        self.names = names

    def add(self, row: QuantityRow) -> None:
        self.rows.append(row)
        self._align()

    def remove(self, row: QuantityRow) -> None:
        self.rows.remove(row)
        self._align()

    def replace(self, old: QuantityRow, new: QuantityRow) -> None:
        self.rows[self.rows.index(old)] = new
        self._align()

    def realign(self) -> None:
        self._align()

    def _align(self) -> None:
        width = caption_width(row.caption_label.text() for row in self.rows)
        used = set().union(*(row.used_slots for row in self.rows))
        for row in self.rows:
            if self.names:
                row.set_name_width(width)
            row.show_slots(used)


class _Block(_AlignedRows):
    """A device's rows in its own dock, under its header (an :class:`InstrumentBar`)"""

    def __init__(self, bar: InstrumentBar):
        super().__init__()
        self.bar = bar
        self.widget = QtWidgets.QWidget()
        self.layout = QtWidgets.QVBoxLayout(self.widget)
        self.layout.setContentsMargins(0, 0, 0, 0)
        self.layout.setSpacing(0)
        self.layout.addWidget(bar.toolbar)

    def add(self, row: QuantityRow) -> None:
        self.layout.addWidget(row.toolbar)
        row.toolbar.show()
        super().add(row)

    def remove(self, row: QuantityRow) -> None:
        self.layout.removeWidget(row.toolbar)
        row.toolbar.setParent(None)
        super().remove(row)

    def replace(self, old: QuantityRow, new: QuantityRow) -> None:
        self.layout.insertWidget(self.layout.indexOf(old.toolbar), new.toolbar)
        new.toolbar.show()
        self.layout.removeWidget(old.toolbar)
        old.toolbar.setParent(None)
        super().replace(old, new)


class _QuantitySettings:
    """The settings of one row's quantity, as a tree in the shared Settings dock"""

    def __init__(self, title: str, values: dict, settings_dock: Dock | None, timeout_tip: str = '',
                 bounds: dict | None = None):
        self.tree = Parameter.create(name='settings', type='group', children=([bounds] if bounds else []) + [
            {'title': 'Acquisition', 'name': 'acquisition', 'type': 'group', 'children': [
                {'title': 'Wait time (ms):', 'name': 'wait_time', 'type': 'int', 'min': 0,
                 'value': values['wait_time'],
                 'tip': 'The pause from the end of a reading to the start of the next, while grabbed'},
                {'title': 'Timeout (s):', 'name': 'timeout', 'type': 'float', 'min': 0.001, 'decimals': 6,
                 'value': values['timeout'], 'tip': timeout_tip}]}])
        self.view = ParameterTree(showHeader=False)
        self.view.setParameters(self.tree, showTop=False)
        self.widget = WidgetWithLabelTitle(title, closable=True, attachable=True, expand_subwidget=True)
        self.widget.insert_widget(self.view)
        self.panel = DetachablePanel(
            self.widget, settings_dock, title, detached=config('pymodaq', 'control_modules', 'settings_as_popup'),
            layout_config_path=('pymodaq', 'control_modules', 'settings_dock_layout'),
            is_shown=lambda: self.shown)
        self.shown = False

    def show(self, show: bool) -> None:
        self.shown = show
        self.panel.show(show)


def bounds_from_text(quantity: Quantity, text: str | None) -> tuple | list | None:
    """The bounds a row's ``bounds`` setting stands for (see quantity_setting_defaults), for
    :meth:`~pymodaq.control_modules.devices.controller.Controller.set_bounds`: a discrete control's labels back to its
    values. Raises ValueError for a text that is not one."""
    if text is None:
        return None
    try:
        given = json.loads(text)
    except json.JSONDecodeError as error:
        raise ValueError(f'bounds {text!r} are not JSON: {error}') from None
    if not isinstance(given, list):
        raise ValueError(f'bounds {text!r} are not a list')
    if not quantity.values:
        return tuple(given)
    by_label = {str(value): value for value in quantity.values}
    unknown = [label for label in given if str(label) not in by_label]
    if unknown:
        raise ValueError(f'{quantity.name!r} has no value {unknown[0]!r}')
    return [by_label[str(label)] for label in given]


def bounds_to_text(quantity: Quantity, bounds) -> str | None:
    """The ``bounds`` setting standing for *bounds* (see :func:`bounds_from_text`); None for none"""
    if bounds is None:
        return None
    return json.dumps([str(value) for value in bounds] if quantity.values else list(bounds))


def _bounds_group(quantity: Quantity, bounds) -> dict | None:
    """The Bounds group of a control's settings, showing *bounds*: Set bounds, Min and Max for a continuous control,
    a tick per value for a discrete one (ticked: allowed); None for a measurement"""
    if quantity.access is not Access.CONTROL:
        return None
    tip = 'What the control may be set to, by any writer (this row, a scan, a script): it narrows the declared range'
    if quantity.values:
        allowed = list(quantity.values) if bounds is None else bounds
        return {'title': 'Allowed values', 'name': 'bounds', 'type': 'group', 'tip': tip, 'children': [
            {'title': str(value), 'name': f'value{index}', 'type': 'bool', 'value': value in allowed}
            for index, value in enumerate(quantity.values)]}
    lo, hi = (quantity.lo, quantity.hi) if bounds is None else bounds
    declared = {key: value for key, value in (('min', quantity.lo), ('max', quantity.hi)) if value is not None}
    suffix = {'suffix': quantity.units, 'siPrefix': False} if quantity.units else {}
    return {'title': 'Bounds', 'name': 'bounds', 'type': 'group', 'tip': tip, 'children': [
        {'title': 'Set bounds:', 'name': 'on', 'type': 'bool', 'value': bounds is not None},
        {'title': 'Min:', 'name': 'lo', 'type': 'float', 'value': 0.0 if lo is None else lo, **declared, **suffix},
        {'title': 'Max:', 'name': 'hi', 'type': 'float', 'value': 1.0 if hi is None else hi, **declared, **suffix}]}


def _bounds_of_group(quantity: Quantity, group: Parameter) -> tuple | list | None:
    """The bounds the Bounds group shows (see :func:`_bounds_group`); None when they leave the declared range as is"""
    if quantity.values:
        allowed = [value for index, value in enumerate(quantity.values) if group.child(f'value{index}').value()]
        return None if len(allowed) == len(quantity.values) else allowed
    if not group.child('on').value():
        return None
    return group.child('lo').value(), group.child('hi').value()


def _show_bounds_in_group(quantity: Quantity, group: Parameter, bounds) -> None:
    """Put *bounds* (the ones in force) back in the Bounds group, e.g. after they were refused or loaded"""
    if quantity.values:
        allowed = list(quantity.values) if bounds is None else bounds
        for index, value in enumerate(quantity.values):
            group.child(f'value{index}').setValue(value in allowed)
        return
    group.child('on').setValue(bounds is not None)
    if bounds is not None:
        for name, value in zip(('lo', 'hi'), bounds):
            if value is not None:
                group.child(name).setValue(value)


class _Device:
    """What the host built for one device"""

    def __init__(self, instrument: DeviceInstrument):
        self.instrument = instrument
        caps = instrument.controller.capabilities
        self.quantities: dict[str, Quantity] = {q.name: q for q in caps.measurements + caps.controls}
        self.bar = InstrumentBar(instrument.controller, instrument.title)  # the device dock's header
        self.bar.hide_connection_settings()  # shown in the Instruments panel's Details: the experiment's
        self.rows: dict[str, QuantityRow] = {}  # by head
        self.open_viewers: dict[str, _Viewer] = {}  # by channel
        self.placed: dict[str, Placement] = {}  # where each shown row went, by head
        self.dock: Dock | None = None
        self.rows_block: _Block | None = None  # its rows in its own dock
        self.viewers: _ViewerArea | None = None  # the viewers in its own dock
        self.settings_panel: DetachablePanel | None = None
        self.quantity_settings: dict[str, _QuantitySettings] = {}  # shown once, by head
        self.instrument_slots: list[tuple[object, object]] = []  # the host's slots on the instrument: see remove

    def connect(self, signal, slot) -> None:
        """Connect *slot* to a signal of something the host does not delete on removal (the instrument, the
        settings panel): disconnected by :meth:`DeviceHost._on_instrument_removed`"""
        signal.connect(slot)
        self.instrument_slots.append((signal, slot))

    def merged_into(self, head: str) -> list[Quantity]:
        quantity = self.quantities[head]
        return [self.quantities[name] for name in self.instrument.channels(head)
                if name not in (head, quantity.readback)]

    def key(self, name: str) -> str:
        return quantity_key(self.instrument.title, name)


class DeviceHost(QObject):
    """Builds and places the rows and viewers of the devices of *model*

    Parameters
    ----------
    model : InstrumentsModel
        The Instruments panel's model.
    common : CommonDocks
        The common docks (the Dashboard's actuators and detectors docks).
    dockarea : DockArea
        Where a device's own dock goes.
    settings_dock : Dock, optional
        The dock showing a device's settings, the Dashboard's shared Settings dock.
    grab_period_ms : float
        Polling period of a grabbed row.
    """

    message = Signal(str)  # a row's status line, prefixed with its device: for the host's status bar
    source_clicked = Signal(str)  # a row's source button, with the row's key: show where it comes from

    def __init__(self, model: InstrumentsModel, common: CommonDocks, dockarea: DockArea,
                 settings_dock: Dock | None = None, grab_period_ms: float = DEFAULT_GRAB_PERIOD_MS,
                 parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.model = model
        self.common = common
        self.dockarea = dockarea
        self.settings_dock = settings_dock
        self.grab_period_ms = grab_period_ms
        self._devices: dict[DeviceInstrument, _Device] = {}
        # the rows in each common dock, their columns lined up; the dock lines their names up with the modules'
        self._common_rows: dict[Role, _AlignedRows] = {role: _AlignedRows(names=False) for role in Role}
        model.instrument_added.connect(self._on_instrument_added)
        model.instrument_removed.connect(self._on_instrument_removed)
        model.in_use_changed.connect(self._on_in_use_changed)
        model.quantities_changed.connect(self._on_quantities_changed)
        model.placement_changed.connect(self._on_placement_changed)
        model.row_name_changed.connect(self._on_row_name_changed)
        model.row_switched.connect(self._on_row_switched)
        model.quantity_setting_changed.connect(self._on_quantity_setting_changed)
        for instrument in model.devices:
            self._on_instrument_added(instrument)

    def device(self, title: str) -> _Device:
        """What was built for the device titled *title*"""
        return self._devices[self.model.instrument(title)]

    # ── Devices ──────────────────────────────────────────────────────────────

    def _on_instrument_added(self, instrument: Instrument) -> None:
        if not isinstance(instrument, DeviceInstrument) or instrument in self._devices:
            return
        device = _Device(instrument)
        self._devices[instrument] = device
        self._connect_bar(device, device.bar)
        device.connect(instrument.about_to_close, lambda device=device: self._uncheck_grabs(device))
        instrument.settings_requested = lambda show, device=device: self._show_settings(device, show)
        device.connect(instrument.settings_shown_changed, device.bar.set_settings_checked)
        for head in instrument.row_heads:
            self._apply_timeout(device, head)  # a row not shown is still driven by the extensions
            self._apply_bounds(device, head)
            self._sync_row(device, head)

    def _on_instrument_removed(self, instrument: Instrument) -> None:
        device = self._devices.pop(instrument, None)
        if device is None:
            return
        for head in list(device.rows):
            self._remove_row(device, head)
        for head in instrument.row_heads:  # the controller is shared: another experiment gets its own timeouts
            instrument.controller.set_timeout(head, None)
            if instrument.controller.bounds(head) is not None:
                instrument.controller.set_bounds(head, None)
        for quantity in instrument.controller.setting_quantities:  # and its own settings made quantities
            try:
                instrument.controller.remove_setting_quantity(quantity.name)
            except RuntimeError as error:  # driven by a run still: it stays
                logger.warning(f'{instrument.title}: {quantity.name!r} stays a quantity: {error}')
        instrument.settings_requested = None
        self._close_device_dock(device)
        # Undo what was built for it: its slots capture the device (and the host), and PySide6 hides the slots a
        # signal holds from the garbage collector, so the device, its widgets and the host were never freed
        for signal, slot in device.instrument_slots:
            signal.disconnect(slot)
        device.instrument_slots.clear()
        device.bar.dispose()
        if device.settings_panel is not None:
            device.settings_panel.close()
            device.settings_panel = None

    def _connect_bar(self, device: _Device, bar: InstrumentBar) -> None:
        bar.about_to_close.connect(lambda device=device: self._uncheck_grabs(device))
        bar.settings_toggled.connect(device.instrument.show_settings)
        bar.set_settings_checked(device.instrument.settings_shown)
        self._add_rows_button(device, bar)

    def _add_rows_button(self, device: _Device, bar: InstrumentBar) -> None:
        """A + button after Settings: its menu shows or hides each row of the device, as the panel's ticks do"""
        button = QtWidgets.QToolButton()
        button.setIcon(create_icon('add'))
        button.setText('+')
        button.setToolTip('Show or hide rows of this device')
        button.setPopupMode(QtWidgets.QToolButton.ToolButtonPopupMode.InstantPopup)
        menu = QtWidgets.QMenu(button)
        button.setMenu(menu)
        menu.aboutToShow.connect(lambda device=device, menu=menu: self._fill_rows_menu(device, menu))
        spacer = bar.get_action('spacer').widget
        before = next(action for action in bar.toolbar.actions() if bar.toolbar.widgetForAction(action) is spacer)
        bar.toolbar.insertWidget(before, button)
        bar.rows_button = button

    def _fill_rows_menu(self, device: _Device, menu: QtWidgets.QMenu) -> None:
        menu.clear()
        heads = device.instrument.row_heads
        for role, title in ((Role.CONTROL, 'Controls'), (Role.MEASUREMENT, 'Measurements')):
            of_role = [head for head in heads if quantity_role(device.quantities[head]) == role]
            if not of_role:
                continue
            menu.addSection(title)
            for head in of_role:
                key = device.key(head)
                action = menu.addAction(quantity_label(device.quantities[head]))
                action.setCheckable(True)
                action.setChecked(self.model.is_in_use(key))
                action.toggled.connect(lambda used, key=key: self.model.set_in_use(key, used))

    def _uncheck_grabs(self, device: _Device) -> None:
        for row in device.rows.values():
            row.uncheck_grabs()

    # ── Settings ─────────────────────────────────────────────────────────────

    def _show_settings(self, device: _Device, show: bool) -> None:
        if device.settings_panel is None:
            title = device.instrument.title
            widget = WidgetWithLabelTitle(title, closable=True, attachable=True, expand_subwidget=True)
            widget.insert_widget(device.bar.settings_tree)
            device.connect(widget.sig_close, lambda device=device: device.instrument.show_settings(False))
            device.settings_panel = DetachablePanel(
                widget, self.settings_dock, f'{title} settings',
                detached=config('pymodaq', 'control_modules', 'settings_as_popup'),
                layout_config_path=('pymodaq', 'control_modules', 'settings_dock_layout'),
                is_shown=lambda device=device: device.instrument.settings_shown)
        device.settings_panel.show(show)
        device.bar.set_settings_checked(show)

    # ── Rows ─────────────────────────────────────────────────────────────────

    def _sync_row(self, device: _Device, head: str) -> None:
        shown = self.model.is_in_use(device.key(head))
        if shown and head not in device.rows:
            self._add_row(device, head)
        elif not shown and head in device.rows:
            self._remove_row(device, head)

    def _add_row(self, device: _Device, head: str) -> None:
        device.rows[head] = self._make_row(device, head)
        self._place_row(device, head)

    def _make_row(self, device: _Device, head: str) -> QuantityRow:
        title = device.instrument.title
        row = QuantityRow(device.instrument.controller, device.quantities[head], device.quantities,
                          device.merged_into(head), grab_period_ms=self.grab_period_ms, parent=self,
                          caption=self.model.row_name(device.key(head)),
                          source=f'{title} / {quantity_label(device.quantities[head])}')
        row.set_grab_period(self.model.quantity_setting(device.key(head), 'wait_time'))
        row.settings_toggled.connect(lambda shown, device=device, head=head:
                                     self._show_quantity_settings(device, head, shown))
        row.source_clicked.connect(lambda key=device.key(head): self.source_clicked.emit(key))
        row.message.connect(device.bar.show_message)
        row.message.connect(lambda text, title=title: self.message.emit(f'{title}: {text}'))
        row.show_graph_toggled.connect(lambda channel, shown, device=device, head=head:
                                       self._on_show_graph(device, head, channel, shown))
        self._add_source_menu(device, head, row)
        return row

    def _add_source_menu(self, device: _Device, head: str, row: QuantityRow) -> None:
        """The source button's arrow: the quantities of the same device and role this row can show instead"""
        button = row.source_button
        menu = QtWidgets.QMenu(button)
        button.setMenu(menu)
        button.setPopupMode(QtWidgets.QToolButton.ToolButtonPopupMode.MenuButtonPopup)
        menu.aboutToShow.connect(lambda device=device, head=head, menu=menu: self._fill_source_menu(device, head, menu))

    def _fill_source_menu(self, device: _Device, head: str, menu: QtWidgets.QMenu) -> None:
        menu.clear()
        role = quantity_role(device.quantities[head])
        for other in device.instrument.row_heads:
            if quantity_role(device.quantities[other]) != role:
                continue
            key = device.key(other)
            used = other != head and self.model.is_in_use(key)
            text = quantity_label(device.quantities[other])
            action = menu.addAction(f'{text}   (used by {self.model.row_name(key)})' if used else text)
            action.setCheckable(True)
            action.setChecked(other == head)
            action.setEnabled(not used)
            if other != head and not used:
                action.triggered.connect(lambda _checked=False, old=device.key(head), new=key:
                                         self.model.switch_row(old, new))

    # ── A quantity's settings ────────────────────────────────────────────────

    def _show_quantity_settings(self, device: _Device, head: str, show: bool) -> None:
        key = device.key(head)
        settings = device.quantity_settings.get(head)
        if settings is None:
            if not show:
                return
            controller = device.instrument.controller
            values = {'wait_time': self.model.quantity_setting(key, 'wait_time'), 'timeout': controller.timeout(head)}
            tip = ('How long a move may take to reach its target before it fails' if
                   device.quantities[head].access is Access.CONTROL else 'How long a reading may take before it fails')
            quantity = device.quantities[head]
            settings = _QuantitySettings(f'{self.model.row_name(key)} settings', values, self.settings_dock,
                                         timeout_tip=f'{tip}; {controller.default_timeout(head):g} s by default',
                                         bounds=_bounds_group(quantity, controller.bounds(head)))
            if quantity.access is Access.CONTROL:
                settings.tree.child('bounds').sigTreeStateChanged.connect(
                    lambda *_args, device=device, head=head: self._on_bounds_edited(device, head))
            settings.tree.child('acquisition', 'wait_time').sigValueChanged.connect(
                lambda param, value, key=key: self.model.set_quantity_setting(key, 'wait_time', value))
            settings.tree.child('acquisition', 'timeout').sigValueChanged.connect(
                lambda param, value, device=device, head=head: self._on_timeout_edited(device, head, value))
            settings.widget.sig_close.connect(lambda device=device, head=head:
                                              self._show_quantity_settings(device, head, False))
            device.quantity_settings[head] = settings
        settings.show(show)
        row = device.rows.get(head)
        if row is not None:
            row.set_settings_checked(show)

    def _close_quantity_settings(self, device: _Device, head: str) -> None:
        settings = device.quantity_settings.pop(head, None)
        if settings is not None:
            settings.shown = False
            settings.panel.close()

    def _on_quantity_setting_changed(self, row_key: str, name: str, _value) -> None:
        device, head = self._device_of_key(row_key)
        if device is None:
            return
        value = self.model.quantity_setting(row_key, name)
        if name == 'wait_time' and head in device.rows:
            device.rows[head].set_grab_period(value)
        if name == 'bounds':
            self._apply_bounds(device, head)
            return
        if name == 'timeout':
            self._apply_timeout(device, head)
            value = device.instrument.controller.timeout(head)  # shown: the one in force, its default included
        settings = device.quantity_settings.get(head)
        if settings is not None and settings.tree.child('acquisition', name).value() != value:
            settings.tree.child('acquisition', name).setValue(value)

    def _apply_timeout(self, device: _Device, head: str) -> None:
        """The row's Timeout setting, to its quantity's controller: None gives it its own timeout back"""
        try:
            device.instrument.controller.set_timeout(head, self.model.quantity_setting(device.key(head), 'timeout'))
        except ValueError as error:
            logger.warning(f'{device.key(head)} keeps its default timeout: {error}')

    def _apply_bounds(self, device: _Device, head: str) -> None:
        """The row's Bounds setting, to its quantity's controller, then shown in its settings tree: the ones in force
        (a refused one leaves the controller's as they were)"""
        quantity = device.quantities.get(head)
        if quantity is None or quantity.access is not Access.CONTROL:
            return
        controller = device.instrument.controller
        try:
            bounds = bounds_from_text(quantity, self.model.quantity_setting(device.key(head), 'bounds'))
            if bounds != controller.bounds(head):
                controller.set_bounds(head, bounds)
        except ValueError as error:
            logger.warning(f'{device.key(head)} keeps its bounds: {error}')
        settings = device.quantity_settings.get(head)
        if settings is not None:
            group = settings.tree.child('bounds')
            with group.treeChangeBlocker():
                _show_bounds_in_group(quantity, group, controller.bounds(head))

    def _on_bounds_edited(self, device: _Device, head: str) -> None:
        settings = device.quantity_settings.get(head)
        quantity = device.quantities[head]
        bounds = _bounds_of_group(quantity, settings.tree.child('bounds'))
        if bounds is not None and not quantity.values and bounds[0] > bounds[1]:
            logger.warning(f'{device.key(head)}: Min is above Max, the bounds are not changed')
            return
        self.model.set_quantity_setting(device.key(head), 'bounds', bounds_to_text(quantity, bounds))

    def _on_timeout_edited(self, device: _Device, head: str, value: float) -> None:
        """Its default typed back in the tree sets it back to its default: it then follows the declared or config one"""
        default = device.instrument.controller.default_timeout(head)
        self.model.set_quantity_setting(device.key(head), 'timeout', None if abs(value - default) < 1e-9 else value)

    def _remove_row(self, device: _Device, head: str) -> None:
        for channel in [channel for channel, slot in device.open_viewers.items() if slot.head == head]:
            self._close_viewer(device, channel)
        self._unplace_row(device, head)
        self._close_quantity_settings(device, head)
        row = device.rows.pop(head)
        row.detach()
        row.toolbar.deleteLater()
        row.deleteLater()

    def _place_row(self, device: _Device, head: str) -> None:
        placement = self.model.placement(device.key(head))
        row = device.rows[head]
        row.set_module_look(placement == Placement.COMMON)  # among legacy modules, named as they are
        if placement == Placement.DEVICE:
            self._device_dock(device).rows_block.add(row)
        else:
            role = quantity_role(device.quantities[head])
            self._common_rows[role].add(row)
            self.common.add_row(role, row)
            row.toolbar.show()
        device.placed[head] = placement

    def _unplace_row(self, device: _Device, head: str) -> None:
        placement = device.placed.pop(head)
        row = device.rows[head]
        if placement == Placement.DEVICE:
            device.rows_block.remove(row)
        else:
            role = quantity_role(device.quantities[head])
            self._common_rows[role].remove(row)
            self.common.remove_row(role, row)
        self._close_device_dock_if_empty(device)

    # ── Viewers: opened and closed by a row's Show Graph ─────────────────────

    def _on_show_graph(self, device: _Device, head: str, channel: str, shown: bool) -> None:
        if shown and channel not in device.open_viewers:
            viewer = QuantityViewer(device.instrument.controller, device.quantities[channel], parent=self)
            device.open_viewers[channel] = _Viewer(viewer, head)
            self._place_viewer(device, channel)
            viewer.start()
        elif not shown and channel in device.open_viewers:
            self._close_viewer(device, channel)

    def _viewers_of(self, device: _Device, placement: Placement):
        """Where a viewer placed so goes: the device dock's viewer area, or the common docks (one interface)"""
        return self._device_dock(device).viewers if placement == Placement.DEVICE else self.common

    def _place_viewer(self, device: _Device, channel: str) -> None:
        slot = device.open_viewers[channel]
        title = f'{device.instrument.title}/{quantity_label(device.quantities[channel])}'
        self._viewers_of(device, device.placed[slot.head]).add_viewer(device.key(channel), title, slot.viewer.widget)
        slot.viewer.widget.show()

    def _unplace_viewer(self, device: _Device, channel: str, placement: Placement) -> None:
        self._viewers_of(device, placement).remove_viewer(device.key(channel))

    def _close_viewer(self, device: _Device, channel: str) -> None:
        slot = device.open_viewers[channel]
        self._unplace_viewer(device, channel, device.placed[slot.head])
        del device.open_viewers[channel]
        slot.viewer.stop()
        slot.viewer.widget.deleteLater()
        slot.viewer.deleteLater()
        row = device.rows.get(slot.head)
        if row is not None:
            row.set_graph_checked(channel, False)

    # ── The device's own dock ────────────────────────────────────────────────

    def _device_dock(self, device: _Device) -> _Device:
        """The device's own dock, created when its first row goes there"""
        if device.dock is None:
            dock = Dock(device.instrument.title, size=DEVICE_DOCK_SIZE)
            content = QtWidgets.QWidget()
            layout = QtWidgets.QVBoxLayout(content)
            layout.setContentsMargins(0, 0, 0, 0)
            device.rows_block = _Block(device.bar)
            layout.addWidget(device.rows_block.widget)
            device.viewers = _ViewerArea()
            layout.addWidget(device.viewers.widget, stretch=1)
            dock.addWidget(content)
            self.dockarea.addDock(dock, 'bottom')
            device.dock = dock
        return device

    def _close_device_dock_if_empty(self, device: _Device) -> None:
        if device.dock is not None and Placement.DEVICE not in device.placed.values():
            self._close_device_dock(device)

    def _close_device_dock(self, device: _Device) -> None:
        if device.dock is None:
            return
        device.bar.toolbar.setParent(None)  # kept: the bar goes back in when the dock is rebuilt
        device.dock.close()
        device.dock = None
        device.rows_block = device.viewers = None

    # ── Following the model ──────────────────────────────────────────────────

    def _device_of_key(self, key: str) -> tuple[_Device | None, str | None]:
        title, name = split_key(key)
        for instrument, device in self._devices.items():
            if instrument.title == title and name in device.quantities:
                return device, name
        return None, None

    def _on_quantities_changed(self, instrument: DeviceInstrument, added_keys: list, removed_keys: list) -> None:
        """A settings entry made a quantity of a device, or no longer: the rows of the removed ones go (before the
        quantities are forgotten), the added ones get their timeout; their rows follow in_use_changed"""
        device = self._devices.get(instrument)
        if device is None:
            return
        for key in removed_keys:
            head = split_key(key)[1]
            if head in device.rows:
                self._remove_row(device, head)
            self._close_quantity_settings(device, head)
            device.placed.pop(head, None)
        caps = instrument.controller.capabilities
        device.quantities = {q.name: q for q in caps.measurements + caps.controls}
        for key in added_keys:
            self._apply_timeout(device, split_key(key)[1])

    def _on_in_use_changed(self, key: str, _used: bool) -> None:
        device, head = self._device_of_key(key)
        if device is not None:
            self._sync_row(device, head)

    def _on_row_name_changed(self, row_key: str, _name: str) -> None:
        device, head = self._device_of_key(row_key)
        if device is None or head not in device.rows:
            return
        device.rows[head].set_caption(self.model.row_name(row_key))
        if device.placed[head] == Placement.DEVICE:
            device.rows_block.realign()
        else:
            self.common.update_alignment(quantity_role(device.quantities[head]))

    def _on_row_switched(self, old_key: str, new_key: str) -> None:
        """The row of *old_key* now shows *new_key*'s quantity: a new row, in the old one's place"""
        device, old = self._device_of_key(old_key)
        _, new = self._device_of_key(new_key)
        if device is None or old not in device.rows or new in device.rows:
            return  # nothing shown to move: in_use_changed follows, which syncs the rows
        for channel in [channel for channel, slot in device.open_viewers.items() if slot.head == old]:
            self._close_viewer(device, channel)
        old_row = device.rows.pop(old)
        placement = device.placed.pop(old)
        self._close_quantity_settings(device, old)
        row = device.rows[new] = self._make_row(device, new)
        device.placed[new] = placement
        row.set_module_look(placement == Placement.COMMON)
        if placement == Placement.DEVICE:
            device.rows_block.replace(old_row, row)
        else:
            role = quantity_role(device.quantities[new])
            self._common_rows[role].replace(old_row, row)
            self.common.replace_row(role, old_row, row)
        old_row.detach()
        old_row.toolbar.deleteLater()
        old_row.deleteLater()

    def _on_placement_changed(self, row_key: str, _placement: str) -> None:
        device, head = self._device_of_key(row_key)
        if device is None or head not in device.rows or device.placed[head] == self.model.placement(row_key):
            return
        channels = [channel for channel, slot in device.open_viewers.items() if slot.head == head]
        old = device.placed[head]
        for channel in channels:
            self._unplace_viewer(device, channel, old)
        self._unplace_row(device, head)
        self._place_row(device, head)
        for channel in channels:
            self._place_viewer(device, channel)
        self._close_device_dock_if_empty(device)


class DashboardCommonDocks:
    """:class:`CommonDocks` for the Dashboard: its compact Actuators / Detectors docks and its viewer docks"""

    def __init__(self, dashboard):
        self.dashboard = dashboard
        self._viewer_docks: dict[str, Dock] = {}

    def add_row(self, role: Role, row: QuantityRow) -> None:
        self.dashboard.compact_manager(role == Role.CONTROL).add_widget(
            row.toolbar, create_toolbar=False, align={'name': row.caption_label, 'selector': row.source_button},
            collective=row)

    def remove_row(self, role: Role, row: QuantityRow) -> None:
        self.dashboard.remove_from_compact_manager(role == Role.CONTROL, row.toolbar)

    def update_alignment(self, role: Role) -> None:
        compact = self.dashboard.compact_actuator_manager if role == Role.CONTROL else \
            self.dashboard.compact_detector_manager
        if compact is not None:
            compact.update_alignment()

    def replace_row(self, role: Role, old: QuantityRow, new: QuantityRow) -> None:
        self.dashboard.compact_manager(role == Role.CONTROL).replace_widget(
            old.toolbar, new.toolbar, align={'name': new.caption_label, 'selector': new.source_button},
            collective=new)

    def add_viewer(self, name: str, title: str, widget: QtWidgets.QWidget) -> None:
        dock = Dock(name, size=VIEWER_DOCK_SIZE)  # the name is what the layout file stores
        dock.setTitle(title)
        dock.addWidget(widget)
        docks = self.dashboard.docks_viewer
        if docks:
            self.dashboard.dockarea.addDock(dock, 'right', docks[-1])
        else:
            self.dashboard.dockarea.addDock(dock, 'bottom')
        self._viewer_docks[name] = dock

    def remove_viewer(self, name: str) -> None:
        dock = self._viewer_docks.pop(name, None)
        if dock is not None:
            for widget in list(dock.widgets):
                dock.removeWidget(widget, close=False)
            dock.close()
