"""Where a device's rows and viewers go in the Dashboard: what the Instruments panel's ticks and placements mean.

For each device of an :class:`~.model.InstrumentsModel`, :class:`DeviceHost` builds the pieces of
:mod:`pymodaq.control_modules.hardware_widgets` and places them:

- a **row** (a :class:`QuantityRow`: a control with its readback and the controls merged into it, or a
  measurement) is placed while any of its quantities is in use (ticked);
- a ticked **measurement** - a readback included - gets a viewer (a :class:`QuantityViewer`, subscribed while
  shown). The row's Show Graph shows or hides it, without changing the tick: hiding a graph never removes the
  row one clicked it in. Show Graph on a channel without a viewer (an unticked measurement ticks it; a control
  without a readback gets a viewer of its own value, not ticked).

Each row is placed **common** - controls with the actuators, measurements with the detectors, viewers next to
the detectors' docks, as legacy modules are - or in its **device**'s own dock, which holds the device's
instrument bar (name, Ini., Settings, status line) above its rows and viewers. :class:`CommonDocks` is the
host's view of the common docks; the Dashboard implements it.
"""
from __future__ import annotations

from typing import Protocol

from qtpy import QtWidgets
from qtpy.QtCore import QObject, Qt, Signal

from pymodaq_gui.plotting.utils.plot_utils import DetachablePanel
from pymodaq_gui.utils import Dock, DockArea
from pymodaq_gui.utils.widgets.widget_with_label_title import WidgetWithLabelTitle
from pymodaq_utils.config import GlobalConfig
from pymodaq_utils.logger import get_module_name, set_logger

from pymodaq.control_modules.hardware.capabilities import Access, Quantity
from pymodaq.control_modules.hardware_widgets import InstrumentBar, QuantityRow, QuantityViewer, rows_of
from pymodaq.utils.managers.instruments.model import (
    DeviceInstrument, Instrument, InstrumentsModel, Placement, Role, quantity_key)

config = GlobalConfig()
logger = set_logger(get_module_name(__file__))

DEFAULT_GRAB_PERIOD_MS = config('pymodaq', 'hardware_module', 'grab_period_ms')


class CommonDocks(Protocol):
    """The docks a common row or viewer goes to, shared with the legacy modules"""

    def add_row(self, role: Role, toolbar: QtWidgets.QToolBar) -> None:
        """Stack *toolbar* with the actuators (a control's row) or the detectors (a measurement's)"""

    def remove_row(self, role: Role, toolbar: QtWidgets.QToolBar) -> None:
        ...

    def add_viewer(self, name: str, title: str, widget: QtWidgets.QWidget) -> None:
        """A dock named *name* holding *widget*, next to the detectors' docks"""

    def remove_viewer(self, name: str) -> None:
        ...

    def show_viewer(self, name: str, shown: bool) -> None:
        ...


class _Device:
    """What the host built for one device"""

    def __init__(self, instrument: DeviceInstrument):
        self.instrument = instrument
        caps = instrument.controller.capabilities
        self.quantities: dict[str, Quantity] = {q.name: q for q in caps.measurements + caps.controls}
        heads, self.merged_into = rows_of(caps)
        self.heads: dict[str, Quantity] = {q.name: q for q in heads}
        self.bar = InstrumentBar(instrument.controller, instrument.title)
        self.rows: dict[str, QuantityRow] = {}  # by head
        self.viewers: dict[str, QuantityViewer] = {}  # by channel
        self.viewer_shown: dict[str, bool] = {}
        self.viewer_row: dict[str, str] = {}  # the row a viewer was placed with, by channel
        self.placed: dict[str, Placement] = {}  # where each placed row went, by head
        self.dock: Dock | None = None
        self.rows_layout: QtWidgets.QVBoxLayout | None = None
        self.viewers_layout: QtWidgets.QVBoxLayout | None = None
        self.settings_panel: DetachablePanel | None = None

    def channels(self, head: str) -> list[str]:
        """The quantities shown in *head*'s row: itself, its readback, the controls merged into it"""
        quantity = self.heads[head]
        names = [head]
        if quantity.readback:
            names.append(quantity.readback)
        names += [merged.name for merged in self.merged_into.get(head, [])]
        return names

    def viewer_channels(self, head: str) -> list[str]:
        """The measurements of *head*'s row: the ones a tick gives a viewer"""
        return [name for name in self.channels(head) if self.quantities[name].access is Access.MEASUREMENT]

    def key(self, name: str) -> str:
        return quantity_key(self.instrument.title, name)


class DeviceHost(QObject):
    """Builds and places the rows and viewers of the devices of *model*

    Parameters
    ----------
    model:
        The Instruments panel's model.
    common:
        The common docks (the Dashboard's actuators and detectors docks).
    dockarea:
        Where a device's own dock goes.
    settings_dock:
        The dock showing a device's settings, the Dashboard's shared Settings dock.
    """

    message = Signal(str)  # a row's or a bar's status line, prefixed with its device: for the host's status bar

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

    # ── What tests and the Dashboard look at ─────────────────────────────────

    def device(self, title: str) -> _Device:
        return self._devices[self.model.instrument(title)]

    def rows(self, title: str) -> dict[str, QuantityRow]:
        return dict(self.device(title).rows)

    def viewers(self, title: str) -> dict[str, QuantityViewer]:
        return dict(self.device(title).viewers)

    def device_dock(self, title: str) -> Dock | None:
        return self.device(title).dock

    # ── Devices ──────────────────────────────────────────────────────────────

    def _on_instrument_added(self, instrument: Instrument) -> None:
        if not isinstance(instrument, DeviceInstrument) or instrument in self._devices:
            return
        device = _Device(instrument)
        self._devices[instrument] = device
        device.bar.about_to_close.connect(lambda device=device: self._uncheck_grabs(device))
        device.bar.settings_toggled.connect(instrument.show_settings)
        instrument.settings_requested = lambda show, device=device: self._show_settings(device, show)
        for head in device.heads:
            self._sync_row(device, head)

    def _on_instrument_removed(self, instrument: Instrument) -> None:
        device = self._devices.pop(instrument, None)
        if device is None:
            return
        for head in list(device.rows):
            self._remove_row(device, head)
        if device.settings_panel is not None:
            device.settings_panel.show(False)
        instrument.settings_requested = None
        self._close_device_dock(device)

    def _uncheck_grabs(self, device: _Device) -> None:
        for row in device.rows.values():
            row.uncheck_grabs()

    # ── Settings ─────────────────────────────────────────────────────────────

    def _show_settings(self, device: _Device, show: bool) -> None:
        if device.settings_panel is None:
            title = device.instrument.title
            widget = WidgetWithLabelTitle(title, closable=True, attachable=True, expand_subwidget=True)
            widget.insert_widget(device.bar.settings_tree)
            widget.sig_close.connect(lambda device=device: device.instrument.show_settings(False))
            device.settings_panel = DetachablePanel(
                widget, self.settings_dock, f'{title} settings',
                detached=config('pymodaq', 'control_modules', 'settings_as_popup'),
                layout_config_path=('pymodaq', 'control_modules', 'settings_dock_layout'),
                is_shown=lambda device=device: device.instrument.settings_shown)
        device.settings_panel.show(show)
        device.bar.set_settings_checked(show)

    # ── Rows ─────────────────────────────────────────────────────────────────

    def _row_wanted(self, device: _Device, head: str) -> bool:
        return any(self.model.is_in_use(device.key(name)) for name in device.channels(head))

    def _sync_row(self, device: _Device, head: str) -> None:
        wanted = self._row_wanted(device, head)
        if wanted and head not in device.rows:
            self._add_row(device, head)
        elif not wanted and head in device.rows:
            self._remove_row(device, head)
        if head in device.rows:
            for channel in device.viewer_channels(head):
                self._sync_viewer(device, head, channel)

    def _add_row(self, device: _Device, head: str) -> None:
        quantity = device.heads[head]
        row = QuantityRow(device.instrument.controller, quantity, device.quantities,
                          device.merged_into.get(head, []), grab_period_ms=self.grab_period_ms, parent=self)
        title = device.instrument.title
        row.message.connect(device.bar.show_message)
        row.message.connect(lambda text, title=title: self.message.emit(f'{title}: {text}'))
        row.show_graph_toggled.connect(lambda channel, shown, device=device, head=head:
                                       self._on_show_graph(device, head, channel, shown))
        device.rows[head] = row
        self._place_row(device, head)

    def _remove_row(self, device: _Device, head: str) -> None:
        for channel in list(device.viewers):
            if device.viewer_row.get(channel) == head:
                self._remove_viewer(device, channel)
        self._unplace_row(device, head)
        row = device.rows.pop(head)
        row.detach()
        row.toolbar.deleteLater()
        row.deleteLater()

    def _role(self, device: _Device, head: str) -> Role:
        return Role.MEASUREMENT if device.heads[head].access is Access.MEASUREMENT else Role.CONTROL

    def _place_row(self, device: _Device, head: str) -> None:
        placement = self.model.placement(device.key(head))
        toolbar = device.rows[head].toolbar
        if placement == Placement.DEVICE:
            self._device_dock(device)
            device.rows_layout.addWidget(toolbar)
        else:
            self.common.add_row(self._role(device, head), toolbar)
        toolbar.show()
        device.placed[head] = placement

    def _unplace_row(self, device: _Device, head: str) -> None:
        placement = device.placed.pop(head, None)
        row = device.rows.get(head)
        toolbar = row.toolbar if row is not None else None
        if placement == Placement.COMMON and toolbar is not None:
            self.common.remove_row(self._role(device, head), toolbar)
        elif placement == Placement.DEVICE and toolbar is not None and device.rows_layout is not None:
            device.rows_layout.removeWidget(toolbar)
            toolbar.setParent(None)
        self._close_device_dock_if_empty(device)

    # ── Viewers ──────────────────────────────────────────────────────────────

    def _viewer_name(self, device: _Device, channel: str) -> str:
        return device.key(channel)

    def _sync_viewer(self, device: _Device, head: str, channel: str) -> None:
        wanted = self.model.is_in_use(device.key(channel))
        if wanted and channel not in device.viewers:
            self._add_viewer(device, head, channel, shown=True)
        elif not wanted and channel in device.viewers:
            self._remove_viewer(device, channel)

    def _add_viewer(self, device: _Device, head: str, channel: str, shown: bool) -> None:
        viewer = QuantityViewer(device.instrument.controller, device.quantities[channel], parent=self)
        device.viewers[channel] = viewer
        device.viewer_row[channel] = head
        device.viewer_shown[channel] = shown
        self._place_viewer(device, channel)
        self._show_viewer(device, channel, shown)

    def _place_viewer(self, device: _Device, channel: str) -> None:
        viewer = device.viewers[channel]
        head = device.viewer_row[channel]
        quantity = device.quantities[channel]
        if device.placed.get(head) == Placement.DEVICE:
            self._device_dock(device)
            device.viewers_layout.addWidget(viewer.widget)
        else:
            self.common.add_viewer(self._viewer_name(device, channel),
                                   f'{device.instrument.title}/{quantity.label or quantity.name}', viewer.widget)

    def _unplace_viewer(self, device: _Device, channel: str, placement: Placement | None) -> None:
        viewer = device.viewers[channel]
        if placement == Placement.DEVICE:
            if device.viewers_layout is not None:
                device.viewers_layout.removeWidget(viewer.widget)
            viewer.widget.setParent(None)
        else:
            self.common.remove_viewer(self._viewer_name(device, channel))

    def _remove_viewer(self, device: _Device, channel: str) -> None:
        head = device.viewer_row[channel]
        self._unplace_viewer(device, channel, device.placed.get(head, Placement.COMMON))
        viewer = device.viewers.pop(channel)
        del device.viewer_row[channel]
        device.viewer_shown.pop(channel, None)
        viewer.stop()
        viewer.widget.deleteLater()
        viewer.deleteLater()
        row = device.rows.get(head)
        if row is not None:
            row.set_graph_checked(channel, False)
        self._close_device_dock_if_empty(device)

    def _show_viewer(self, device: _Device, channel: str, shown: bool) -> None:
        viewer = device.viewers[channel]
        device.viewer_shown[channel] = shown
        if shown:
            viewer.start()
        else:
            viewer.stop()
        head = device.viewer_row[channel]
        if device.placed.get(head) == Placement.DEVICE:
            viewer.widget.setVisible(shown)
        else:
            self.common.show_viewer(self._viewer_name(device, channel), shown)
        row = device.rows.get(head)
        if row is not None:
            row.set_graph_checked(channel, shown)

    def _on_show_graph(self, device: _Device, head: str, channel: str, shown: bool) -> None:
        if channel in device.viewers:
            self._show_viewer(device, channel, shown)
        elif shown:
            if device.quantities[channel].access is Access.MEASUREMENT:
                self.model.set_in_use(device.key(channel), True)  # through the tick: _sync_viewer adds it
            else:
                self._add_viewer(device, head, channel, shown=True)  # a control's own value, not ticked

    # ── The device's own dock ────────────────────────────────────────────────

    def _device_dock(self, device: _Device) -> Dock:
        if device.dock is None:
            dock = Dock(device.instrument.title, size=(400, 300))
            content = QtWidgets.QWidget()
            layout = QtWidgets.QVBoxLayout(content)
            layout.setContentsMargins(0, 0, 0, 0)
            layout.addWidget(device.bar.toolbar)
            rows = QtWidgets.QWidget()
            device.rows_layout = QtWidgets.QVBoxLayout(rows)
            device.rows_layout.setContentsMargins(0, 0, 0, 0)
            layout.addWidget(rows)
            viewers = QtWidgets.QWidget()
            device.viewers_layout = QtWidgets.QVBoxLayout(viewers)
            device.viewers_layout.setContentsMargins(0, 0, 0, 0)
            layout.addWidget(viewers, stretch=1)
            dock.addWidget(content)
            self.dockarea.addDock(dock, 'bottom')
            device.dock = dock
        return device.dock

    def _close_device_dock_if_empty(self, device: _Device) -> None:
        if device.dock is None:
            return
        if any(placement == Placement.DEVICE for placement in device.placed.values()):
            return
        self._close_device_dock(device)

    def _close_device_dock(self, device: _Device) -> None:
        if device.dock is None:
            return
        device.bar.toolbar.setParent(None)  # kept: the bar goes back in when the dock is rebuilt
        device.dock.close()
        device.dock = None
        device.rows_layout = device.viewers_layout = None

    # ── Following the model ──────────────────────────────────────────────────

    def _device_of_key(self, key: str) -> tuple[_Device | None, str | None]:
        title, _, name = key.partition('/')
        for instrument, device in self._devices.items():
            if instrument.title == title and name in device.quantities:
                return device, name
        return None, None

    def _on_in_use_changed(self, key: str, _used: bool) -> None:
        device, name = self._device_of_key(key)
        if device is not None:
            self._sync_row(device, device.instrument.row_of(name))

    def _on_placement_changed(self, row_key: str, _placement: str) -> None:
        device, head = self._device_of_key(row_key)
        if device is None or head not in device.rows:
            return
        channels = [channel for channel, row in device.viewer_row.items() if row == head]
        old = device.placed.get(head)
        for channel in channels:
            self._unplace_viewer(device, channel, old)
        self._unplace_row(device, head)
        self._place_row(device, head)
        for channel in channels:
            self._place_viewer(device, channel)
            self._show_viewer(device, channel, device.viewer_shown.get(channel, True))
        self._close_device_dock_if_empty(device)

    def close(self) -> None:
        """Remove every row and viewer, and stop sending anything to the devices"""
        for instrument in list(self._devices):
            self._on_instrument_removed(instrument)


class DashboardCommonDocks:
    """:class:`CommonDocks` for the Dashboard: its compact Actuators / Detectors docks and its viewer docks"""

    def __init__(self, dashboard):
        self.dashboard = dashboard
        self._viewer_docks: dict[str, Dock] = {}

    def _compact(self, role: Role, create: bool):
        dashboard = self.dashboard
        if role == Role.CONTROL:
            if dashboard.compact_actuator_manager is None and create:
                dashboard.create_compact_actuator_manager()
                if dashboard.compact_detector_manager is not None:
                    dashboard.compact_actuator_manager.show('bottom', dashboard.compact_detector_manager.dock)
                else:
                    dashboard.compact_actuator_manager.show('top')
            return dashboard.compact_actuator_manager
        if dashboard.compact_detector_manager is None and create:
            dashboard.create_compact_detector_manager()
            dashboard.compact_detector_manager.show('top')
        return dashboard.compact_detector_manager

    def add_row(self, role: Role, toolbar: QtWidgets.QToolBar) -> None:
        self._compact(role, create=True).add_widget(toolbar, create_toolbar=False)

    def remove_row(self, role: Role, toolbar: QtWidgets.QToolBar) -> None:
        compact = self._compact(role, create=False)
        if compact is None:
            return
        if compact.remove_widget(toolbar):  # the last row, a legacy module's or a device's
            compact.close()
            if role == Role.CONTROL:
                self.dashboard.compact_actuator_manager = None
            else:
                self.dashboard.compact_detector_manager = None
        toolbar.setParent(None)

    def add_viewer(self, name: str, title: str, widget: QtWidgets.QWidget) -> None:
        dock = Dock(name, size=(350, 350))  # the name is what the layout file stores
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
                widget.setParent(None)
            dock.close()

    def show_viewer(self, name: str, shown: bool) -> None:
        dock = self._viewer_docks.get(name)
        if dock is not None:
            dock.setVisible(shown)

