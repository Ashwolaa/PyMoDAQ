"""Where a device's rows and viewers go in the Dashboard: what the Instruments panel's ticks and placements mean.

For each device of an :class:`~.model.InstrumentsModel`, :class:`DeviceHost` builds the pieces of
:mod:`pymodaq.control_modules.devices.gui` and places them:

- a **row** (a :class:`QuantityRow`: a control with its readback and the controls merged into it, or a
  measurement) is shown while it is ticked in the Instruments panel;
- a row's **Show Graph** opens a viewer of its channel (a :class:`QuantityViewer`, subscribed while open), as in a
  standalone :class:`~pymodaq.control_modules.devices.gui.hardware_module.HardwareModule`; unchecking it closes the viewer, and
  so does unticking the row.

Each row is placed **common** - controls with the actuators, measurements with the detectors, viewers next to
the detectors' docks, as legacy modules are - or in its **device**'s own dock. Wherever a device's rows are, they
sit under a header: the device's instrument bar (name, Ini., Settings, a + menu showing or hiding each of its
rows as the panel's ticks do, status line), as a legacy module's toolbar carries its own Ini. and Settings. In a common dock a device's rows of one role form one block, its header on top.
Each row's name starts with its device's. A row's viewers go where the row goes. :class:`CommonDocks` is the
host's view of the common docks; the Dashboard implements it.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol

from qtpy import QtWidgets
from qtpy.QtCore import QObject, Signal

from pymodaq_gui.plotting.utils.plot_utils import DetachablePanel
from pymodaq_gui.utils import Dock, DockArea
from pymodaq_gui.utils.styling import create_icon
from pymodaq_gui.utils.widgets.widget_with_label_title import WidgetWithLabelTitle
from pymodaq_utils.config import GlobalConfig
from pymodaq_utils.logger import get_module_name, set_logger

from pymodaq.control_modules.devices.capabilities import Quantity
from pymodaq.control_modules.devices.gui import InstrumentBar, QuantityRow, QuantityViewer
from pymodaq.control_modules.devices.gui.utils import _caption, caption_width
from pymodaq.utils.managers.instruments.model import (
    DeviceInstrument, Instrument, InstrumentsModel, Placement, Role, quantity_key, quantity_label, quantity_role,
    split_key)

config = GlobalConfig()
logger = set_logger(get_module_name(__file__))

DEFAULT_GRAB_PERIOD_MS = config('pymodaq', 'hardware_module', 'grab_period_ms')
VIEWER_DOCK_SIZE = (350, 350)  # as a legacy detector's dock
DEVICE_DOCK_SIZE = (400, 300)


class CommonDocks(Protocol):
    """The docks a common row or viewer goes to, shared with the legacy modules"""

    def add_block(self, role: Role, widget: QtWidgets.QWidget) -> None:
        """Stack *widget*, a device's rows of one role under its header, with the actuators (controls) or the
        detectors (measurements)"""

    def remove_block(self, role: Role, widget: QtWidgets.QWidget) -> None:
        ...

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


class _Block:
    """A device's rows in one place, under the device's own header (an :class:`InstrumentBar`)

    Its rows' names are as wide as its longest one, and a column none of them fills (a value box in a block of
    measurements) is dropped, so their actions line up within the block without blank space.
    """

    def __init__(self, bar: InstrumentBar):
        self.bar = bar
        self.rows: list[QuantityRow] = []
        self.widget = QtWidgets.QWidget()
        self.layout = QtWidgets.QVBoxLayout(self.widget)
        self.layout.setContentsMargins(0, 0, 0, 0)
        self.layout.setSpacing(0)
        self.layout.addWidget(bar.toolbar)

    def add(self, row: QuantityRow) -> None:
        self.rows.append(row)
        self.layout.addWidget(row.toolbar)
        row.toolbar.show()
        self._align()

    def remove(self, row: QuantityRow) -> None:
        self.rows.remove(row)
        self.layout.removeWidget(row.toolbar)
        row.toolbar.setParent(None)
        self._align()

    def _align(self) -> None:
        """Names as wide as the longest, and only the columns some row of the block fills"""
        width = caption_width(row.caption_label.text() for row in self.rows)
        used = set().union(*(row.used_slots for row in self.rows))
        for row in self.rows:
            row.set_name_width(width)
            row.show_slots(used)

    @property
    def empty(self) -> bool:
        return not self.rows


class _Device:
    """What the host built for one device"""

    def __init__(self, instrument: DeviceInstrument):
        self.instrument = instrument
        caps = instrument.controller.capabilities
        self.quantities: dict[str, Quantity] = {q.name: q for q in caps.measurements + caps.controls}
        self.bar = InstrumentBar(instrument.controller, instrument.title)  # the device dock's header
        self.bar.hide_connection_settings()  # shown in the Instruments panel's Details: the experiment's
        self.blocks: dict[Role, _Block] = {}  # its rows in the common docks, by role
        self.rows: dict[str, QuantityRow] = {}  # by head
        self.open_viewers: dict[str, _Viewer] = {}  # by channel
        self.placed: dict[str, Placement] = {}  # where each shown row went, by head
        self.dock: Dock | None = None
        self.rows_block: _Block | None = None  # its rows in its own dock
        self.viewers: _ViewerArea | None = None  # the viewers in its own dock
        self.settings_panel: DetachablePanel | None = None
        self.instrument_slots: list[tuple[object, object]] = []  # the host's slots on the instrument: see remove

    def connect(self, signal, slot) -> None:
        """Connect *slot* to a signal of something the host does not delete on removal (the instrument, the
        settings panel): disconnected by :meth:`DeviceHost._on_instrument_removed`"""
        signal.connect(slot)
        self.instrument_slots.append((signal, slot))

    def caption(self, head: str) -> str:
        """A row's name: its device's, then its quantity's"""
        return f'{self.instrument.title} · {_caption(self.quantities[head])}'

    def bars(self) -> list[InstrumentBar]:
        return [self.bar] + [block.bar for block in self.blocks.values()]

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
        model.instrument_added.connect(self._on_instrument_added)
        model.instrument_removed.connect(self._on_instrument_removed)
        model.in_use_changed.connect(self._on_in_use_changed)
        model.placement_changed.connect(self._on_placement_changed)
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
        device.connect(instrument.settings_shown_changed,
                       lambda shown, device=device: [bar.set_settings_checked(shown) for bar in device.bars()])
        for head in instrument.row_heads:
            self._sync_row(device, head)

    def _on_instrument_removed(self, instrument: Instrument) -> None:
        device = self._devices.pop(instrument, None)
        if device is None:
            return
        for head in list(device.rows):
            self._remove_row(device, head)  # the last row of a block takes the block away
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
        for bar in device.bars():
            bar.set_settings_checked(show)

    # ── Rows ─────────────────────────────────────────────────────────────────

    def _sync_row(self, device: _Device, head: str) -> None:
        shown = self.model.is_in_use(device.key(head))
        if shown and head not in device.rows:
            self._add_row(device, head)
        elif not shown and head in device.rows:
            self._remove_row(device, head)

    def _add_row(self, device: _Device, head: str) -> None:
        row = QuantityRow(device.instrument.controller, device.quantities[head], device.quantities,
                          device.merged_into(head), grab_period_ms=self.grab_period_ms, parent=self,
                          caption=device.caption(head))  # its block sizes its name slot
        title = device.instrument.title
        for bar in device.bars():
            row.message.connect(bar.show_message)
        row.message.connect(lambda text, title=title: self.message.emit(f'{title}: {text}'))
        row.show_graph_toggled.connect(lambda channel, shown, device=device, head=head:
                                       self._on_show_graph(device, head, channel, shown))
        device.rows[head] = row
        self._place_row(device, head)

    def _remove_row(self, device: _Device, head: str) -> None:
        for channel in [channel for channel, slot in device.open_viewers.items() if slot.head == head]:
            self._close_viewer(device, channel)
        self._unplace_row(device, head)
        row = device.rows.pop(head)
        row.detach()
        row.toolbar.deleteLater()
        row.deleteLater()

    def _block_of(self, device: _Device, head: str, placement: Placement) -> _Block:
        """Where *head*'s row goes: its device's own dock, or its device's block of its role, made if needed"""
        if placement == Placement.DEVICE:
            return self._device_dock(device).rows_block
        role = quantity_role(device.quantities[head])
        if role not in device.blocks:
            bar = InstrumentBar(device.instrument.controller, device.instrument.title)
            self._connect_bar(device, bar)
            for row in device.rows.values():
                row.message.connect(bar.show_message)
            device.blocks[role] = _Block(bar)
            self.common.add_block(role, device.blocks[role].widget)
        return device.blocks[role]

    def _place_row(self, device: _Device, head: str) -> None:
        placement = self.model.placement(device.key(head))
        self._block_of(device, head, placement).add(device.rows[head])
        device.placed[head] = placement

    def _unplace_row(self, device: _Device, head: str) -> None:
        placement = device.placed.pop(head)
        block = self._block_of(device, head, placement)
        block.remove(device.rows[head])
        if placement == Placement.COMMON and block.empty:
            role = quantity_role(device.quantities[head])
            del device.blocks[role]
            self.common.remove_block(role, block.widget)
            block.bar.dispose()
            block.widget.deleteLater()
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

    def _on_in_use_changed(self, key: str, _used: bool) -> None:
        device, head = self._device_of_key(key)
        if device is not None:
            self._sync_row(device, head)

    def _on_placement_changed(self, row_key: str, _placement: str) -> None:
        device, head = self._device_of_key(row_key)
        if device is None or head not in device.rows:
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

    def add_block(self, role: Role, widget: QtWidgets.QWidget) -> None:
        self.dashboard.compact_manager(role == Role.CONTROL).add_widget(widget)  # in a row toolbar of its own

    def remove_block(self, role: Role, widget: QtWidgets.QWidget) -> None:
        self.dashboard.remove_from_compact_manager(role == Role.CONTROL, widget)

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
