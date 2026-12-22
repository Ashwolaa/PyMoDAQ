"""GUI side of one device: a window laid out as the Dashboard shows a device in its own dock.

A :class:`DeviceWindow` attaches to the registry for its device and drives the returned
:class:`~pymodaq.control_modules.devices.controller.Controller`. It never touches the plugin or the
device thread directly.

The device is chosen in the window, as a DAQ_Move's or DAQ_Viewer's plugin: a selector before Ini. lists the
installed devices (:mod:`~pymodaq.control_modules.devices.discovery`), enabled while the device is closed.
Choosing another lets go of the device shown and builds the new one in its place. ``device_window`` (:func:`main`)
opens the window with no device.

Layout: a :class:`~pymodaq_gui.utils.DockArea`, its docks moved, stacked and resized as in the Dashboard.
The device's dock holds its instrument bar (Ini., Settings, Snap all, Grab all, status) over one row per
quantity (a :class:`~pymodaq.control_modules.devices.gui.device_rows.DeviceRows`, the Dashboard's own). A
row's Show Graph opens a view in a dock of its own beside it. The device's Settings and a row's own settings
(its gear: wait time, timeout) open in a Settings dock, or floating (config ``settings_as_popup``), as a
control module's settings do.

The device is only polled while a channel is grabbed: ``Grab`` polls continuously, ``Snap`` and
``Read`` read once. ``Show Graph`` never polls: a shown view is a
:class:`~pymodaq.control_modules.devices.gui.quantity_viewer.QuantityViewer`, listening to whatever readings
reach the controller, until hidden.
"""
from __future__ import annotations

import sys

from qtpy import QtWidgets
from qtpy.QtGui import QColor

from pymodaq_utils.config import GlobalConfig as Config
from pymodaq_utils.logger import get_module_name, set_logger

from pymodaq_gui.managers.action_manager import ActionManager
from pymodaq_gui.plotting.data_viewers.base import ViewerBase
from pymodaq_gui.plotting.utils.plot_utils import DetachablePanel
from pymodaq_gui.utils import Dock, DockArea
from pymodaq_gui.utils.widgets.widget_with_label_title import WidgetWithLabelTitle

from pymodaq.control_modules.devices.capabilities import Quantity
from pymodaq.control_modules.devices.controller import Controller
from pymodaq.control_modules.devices.device_registry import DeviceKey, DeviceRegistry
from pymodaq.control_modules.devices.discovery import get_device_entries, load_device_class
from pymodaq.control_modules.devices.gui.device_rows import DeviceRows, QuantitySettings, settings_panel
from pymodaq.control_modules.devices.gui.instrument_bar import InstrumentBar
from pymodaq.control_modules.devices.gui.quantity_row import QuantityRow
from pymodaq.control_modules.devices.gui.quantity_viewer import QuantityViewer
from pymodaq.control_modules.devices.gui.utils import (  # noqa: F401 - SLIDER_WIDTH, _viewer_type
    INSTRUMENT_TOOLBAR, SLIDER_WIDTH, _caption, _viewer_type)  # are imported from here by tests and examples

__all__ = ['DeviceWindow', 'main']

config = Config()
logger = set_logger(get_module_name(__file__))

# Default from config_template.toml's [device_window] section; stays a plain module global (not
# inlined where used) so a test can still monkeypatch it directly. Settling's own SETTLE_POLL_MS and
# SETTLE_TIMEOUT_S live in controller.py, next to the watch they configure.
DEFAULT_GRAB_PERIOD_MS = config('pymodaq', 'device_window', 'grab_period_ms')


DEVICE_DOCK_SIZE = (400, 300)  # as the Dashboard's device dock
NO_DEVICE = 'Device'  # the window's title while it shows none
VIEW_DOCK_SIZE = (350, 350)  # as a legacy detector's dock


class DeviceWindow(QtWidgets.QMainWindow, ActionManager):
    """One device: its instrument bar and rows in a dock, its views and settings in docks beside it.

    Parameters
    ----------
    key :
        Identity of the device in the registry; by default its class with controller id 0.
    plugin_class :
        The new-style plugin class of the device shown first; None: none, until one is chosen in the selector.
    params_state :
        Saved plugin settings, used only by the first module that attaches to *key*.
    registry :
        Registry to attach to. Defaults to the process-wide one.
    grab_period_ms :
        Polling period of a grabbed channel, until a row's own Wait time changes it. Defaults to
        config_template.toml's ``[device_window] grab_period_ms``.
    """

    def __init__(self, key: DeviceKey | None = None, plugin_class: type | None = None,
                 params_state: dict | None = None, registry: DeviceRegistry | None = None,
                 parent: QtWidgets.QWidget | None = None, grab_period_ms: float = DEFAULT_GRAB_PERIOD_MS):
        QtWidgets.QMainWindow.__init__(self, parent)
        ActionManager.__init__(self)
        self._registry = registry if registry is not None else DeviceRegistry.get()
        self._grab_period_ms = grab_period_ms
        self._key: DeviceKey | None = None
        self._attached = False
        self.controller: Controller | None = None
        self.instrument: InstrumentBar | None = None
        self.settings_panel: DetachablePanel | None = None
        self._content: QtWidgets.QWidget | None = None  # what the device's dock shows
        self._clear_device_state()
        # the selector's devices, by the name it shows: the installed ones, imported when chosen (None until then)
        self._device_classes: dict[str, type | None] = {name: None for name in sorted(get_device_entries())}
        self._device_name = ''  # the one shown
        self.setWindowTitle(NO_DEVICE)
        self.dockarea = DockArea()
        self.setCentralWidget(self.dockarea)
        self.channels_dock = Dock(NO_DEVICE, size=DEVICE_DOCK_SIZE)
        self.dockarea.addDock(self.channels_dock, 'left')
        self.settings_dock = Dock('Settings')
        self.settings_dock.label.setDim(True)
        self.dockarea.addDock(self.settings_dock, 'right', self.channels_dock)
        self.settings_dock.setVisible(False)
        if plugin_class is None:
            self._show_no_device()
        else:
            self.set_device(plugin_class, key=key, params_state=params_state)

    def _clear_device_state(self) -> None:
        self._quantities: dict[str, Quantity] = {}
        self._rows: dict[str, QuantityRow] = {}  # by row name; a readback or merged control is in its row
        self._views: dict[str, Dock] = {}  # the view docks in the area, by channel
        self._quantity_viewers: dict[str, QuantityViewer] = {}
        self._viewers: dict[str, ViewerBase] = {}  # each QuantityViewer's own viewer, by name
        self._quantity_settings: dict[str, QuantitySettings] = {}  # a row's own settings, by row, once shown
        self._settings_shown = False
        self.rows_block: DeviceRows | None = None

    @property
    def title(self) -> str:
        """For SharedUI: lets it merge this module's toolbars and menus when run standalone."""
        return self.windowTitle()

    @property
    def status_label(self) -> QtWidgets.QLabel:
        """The status line, at the right end of the instrument bar (of the selector's bar while no device)."""
        return self.instrument.status_label if self.instrument is not None else self._no_device_status

    # ── The device shown, chosen in the selector ─────────────────────────────

    @property
    def device_names(self) -> list[str]:
        """The selector's devices, as it names them"""
        return list(self._device_classes)

    @property
    def device_name(self) -> str:
        """The device shown, as the selector names it ('' for none)"""
        return self._device_name

    def _name_of(self, plugin_class: type) -> str:
        """The selector's name for *plugin_class*: its installed entry's, else its class name (added to the list)"""
        value = f'{plugin_class.__module__}:{plugin_class.__qualname__}'
        for name, entry in get_device_entries().items():
            if entry.value == value:
                self._device_classes[name] = plugin_class
                return name
        name = plugin_class.__name__
        self._device_classes[name] = plugin_class
        return name

    def choose_device(self, name: str) -> bool:
        """Show the device the selector names *name*, imported if needed; whether it is shown. One that cannot be
        imported leaves the window as it is, and says why in the status line."""
        if name == self._device_name:
            return True
        if self.controller is not None and self.controller.connected:
            self.status_label.setText('close the device before choosing another')
            return False
        plugin_class = self._device_classes.get(name)
        if plugin_class is None:
            try:
                plugin_class = load_device_class(name)
            except Exception as error:  # a plugin package that does not import: whatever it raises
                logger.warning(f'The device {name!r} could not be loaded: {error}')
                self.status_label.setText(f'error: {name} could not be loaded: {error}')
                self._select(self._device_name)
                return False
            self._device_classes[name] = plugin_class
        self.set_device(plugin_class)
        return True

    def set_device(self, plugin_class: type, key: DeviceKey | None = None, params_state: dict | None = None) -> None:
        """Show the device of *plugin_class* (attached as *key*, by default its class with controller id 0),
        after letting go of the one shown: its views and settings are closed."""
        self.release()
        self._device_name = self._name_of(plugin_class)
        self._key = key if key is not None else DeviceKey(hardware_class=plugin_class, controller_id=0)
        self.controller = self._registry.attach(self._key, plugin_class, params_state)
        self._attached = True
        self.setWindowTitle(plugin_class.__name__)
        self.channels_dock.setTitle(plugin_class.__name__)
        self.setup_actions()
        self._build_channels(self.controller.capabilities)
        self._build_settings()
        self.instrument.toolbar.insertWidget(self.instrument.get_action('ini'), self._make_selector())
        self.instrument.set_action_visible('title', False)  # the selector names the device

    def _make_selector(self) -> QtWidgets.QComboBox:
        """The selector, made with each device bar (deleted with it): the devices, the one shown selected,
        enabled while it is closed"""
        self.selector = QtWidgets.QComboBox()
        self.selector.setToolTip('The device shown: another can be chosen while it is closed')
        self.selector.setSizeAdjustPolicy(QtWidgets.QComboBox.SizeAdjustPolicy.AdjustToContents)
        if not self._device_name:
            self.selector.addItem('Choose a device...')
            self.selector.model().item(0).setEnabled(False)
        self.selector.addItems(self.device_names)
        self._select(self._device_name)
        self.selector.textActivated.connect(self.choose_device)
        if self.controller is not None:
            self.selector.setEnabled(not self.controller.connected)
            self.controller.device_status.connect(self._on_device_status)
        return self.selector

    def _on_device_status(self, connected: bool, _info: str) -> None:
        self.selector.setEnabled(not connected)

    def _select(self, name: str) -> None:
        """The selector shows *name*, without choosing it"""
        index = self.selector.findText(name) if name else 0
        self.selector.blockSignals(True)
        self.selector.setCurrentIndex(max(index, 0))
        self.selector.blockSignals(False)

    def _show_no_device(self) -> None:
        """The device's dock while there is none: the selector, and a status line"""
        bar = QtWidgets.QToolBar('Device')
        bar.addWidget(self._make_selector())
        spacer = QtWidgets.QWidget()
        spacer.setSizePolicy(QtWidgets.QSizePolicy.Policy.Expanding, QtWidgets.QSizePolicy.Policy.Preferred)
        bar.addWidget(spacer)
        self._no_device_status = QtWidgets.QLabel('no device' if self.device_names else
                                                  'no device installed: see [tool.pymodaq.devices] in a plugin')
        bar.addWidget(self._no_device_status)
        content = QtWidgets.QWidget()
        layout = QtWidgets.QVBoxLayout(content)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(bar)
        layout.addStretch()
        self._set_content(content)
        self.setWindowTitle(NO_DEVICE)
        self.channels_dock.setTitle(NO_DEVICE)

    def _set_content(self, content: QtWidgets.QWidget) -> None:
        if self._content is not None:
            self.channels_dock.removeWidget(self._content, close=False)
            self._content.deleteLater()
        self._content = content
        self.channels_dock.addWidget(content)

    # ── Layout ───────────────────────────────────────────────────────────────

    def setup_actions(self) -> None:
        """The instrument bar: an :class:`InstrumentBar` (name, Ini., Settings, Snap all, Grab all, status)."""
        # Built before the rows: its status handler is then connected first (Qt calls slots in
        # connection order), so a row's own message on reconnect is not overwritten with 'open: ...'.
        self.instrument = InstrumentBar(self.controller, self.title, parent=self)
        self.instrument.about_to_close.connect(self._uncheck_grabs)

    def _build_channels(self, caps) -> None:
        """The device's dock: its instrument bar over one :class:`QuantityRow` per row, lined up. A readback is
        shown in its control's row, a merged control in its target's."""
        for quantity in caps.measurements + caps.controls:
            self._quantities[quantity.name] = quantity
        rows, merged_into = caps.rows()
        self.rows_block = DeviceRows(self.instrument)
        for quantity in rows:
            # no Qt parent: the window holds it (self._rows) and deletes it when it lets go of the device; a row
            # parented to the window and deleted before it crashed PySide6 (its wrapper freed twice)
            row = QuantityRow(self.controller, quantity, self._quantities, merged_into.get(quantity.name, []),
                              grab_period_ms=self._grab_period_ms)
            row.message.connect(self.instrument.show_message)
            row.show_graph_toggled.connect(self._show_view)
            row.settings_toggled.connect(lambda shown, name=quantity.name: self._show_quantity_settings(name, shown))
            self._rows[quantity.name] = row
            self.rows_block.add(row)
        content = QtWidgets.QWidget()
        layout = QtWidgets.QVBoxLayout(content)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.rows_block.widget)
        layout.addStretch()
        # a whole row fits without its toolbar's overflow arrow
        content.setMinimumWidth(max([row.toolbar.sizeHint().width() for row in self._rows.values()] +
                                    [self.instrument.toolbar.sizeHint().width()]))
        self._set_content(content)

    def _build_settings(self) -> None:
        """The device's settings, a panel in the Settings dock (on the right, hidden while nothing is shown in it)
        or floating, as a control module's settings are; the rows' own settings go there too.

        Edits go to the device thread through the :class:`Controller`'s own relay, wired once on
        the shared :class:`Controller` - not here: every window sharing a device edits the same
        settings tree, so a per-window connection would double up (or N-tuple up) a single edit.
        """
        widget = WidgetWithLabelTitle(self.title, closable=True, attachable=True, expand_subwidget=True)
        widget.insert_widget(self.instrument.settings_tree)
        widget.sig_close.connect(lambda: self.show_settings(False))
        self.settings_panel = settings_panel(widget, self.settings_dock, f'{self.title} settings',
                                             is_shown=lambda: self._settings_shown)
        self.instrument.settings_toggled.connect(self.show_settings)

    def show_settings(self, show: bool) -> None:
        """Show or hide the device's settings; its Settings button follows"""
        self._settings_shown = show
        self.settings_panel.show(show)
        self.instrument.set_settings_checked(show)

    def _show_quantity_settings(self, name: str, show: bool) -> None:
        """A row's gear: its quantity's wait time (while grabbed) and timeout, made when first shown"""
        settings = self._quantity_settings.get(name)
        if settings is None:
            if not show:
                return
            row = self._rows[name]
            quantity = self._quantities[name]
            values = {'wait_time': int(row.grab_period_ms), 'timeout': self.controller.timeout(name)}
            if QuantitySettings.has_epsilon(quantity):
                values['epsilon'] = self.controller.epsilon(name)
            settings = QuantitySettings(f'{row.caption_label.text().capitalize()} settings', values,
                                        self.settings_dock,
                                        timeout_tip=QuantitySettings.timeout_tip(self.controller, quantity),
                                        units=quantity.units)
            if 'epsilon' in values:
                settings.tree.child('move', 'epsilon').sigValueChanged.connect(
                    lambda _param, value, name=name: self._set_epsilon(name, value))
            settings.tree.child('acquisition', 'wait_time').sigValueChanged.connect(
                lambda _param, value, row=row: row.set_grab_period(value))
            settings.tree.child('acquisition', 'timeout').sigValueChanged.connect(
                lambda _param, value, name=name: self._set_timeout(name, value))
            settings.widget.sig_close.connect(lambda name=name: self._show_quantity_settings(name, False))
            self._quantity_settings[name] = settings
        settings.show(show)
        self._rows[name].set_settings_checked(show)

    def _set_timeout(self, name: str, seconds: float) -> None:
        """Its default typed back sets it back to its default: it then follows the declared or config one"""
        default = self.controller.default_timeout(name)
        self.controller.set_timeout(name, None if abs(seconds - default) < 1e-9 else seconds)

    def _set_epsilon(self, name: str, epsilon: float) -> None:
        """Its declared epsilon typed back sets it back to it"""
        default = self.controller.default_epsilon(name)
        self.controller.set_epsilon(name, None if abs(epsilon - default) < 1e-12 else epsilon)

    # ── The rows, seen as one window (what this window's own callers and tests look at) ──

    def _row_of(self, name: str) -> QuantityRow:
        """The row showing *name*: its own, or its control's for a readback or a merged control."""
        for row in self._rows.values():
            if name in row.channels:
                return row
        raise KeyError(name)

    def _pieces(self) -> list[ActionManager]:
        return [self, *([self.instrument] if self.instrument is not None else []), *self._rows.values()]

    def get_action(self, name: str):
        """This window's actions (Ini., Settings), then each row's own (``<channel>_read`` …)."""
        for piece in self._pieces():
            if ActionManager.has_action(piece, name):
                return ActionManager.get_action(piece, name)
        return ActionManager.get_action(self, name)  # raises the usual way

    def has_action(self, name: str) -> bool:
        return any(ActionManager.has_action(piece, name) for piece in self._pieces())

    def get_toolbar(self, name: str) -> QtWidgets.QToolBar:
        if name in self._rows:
            return self._rows[name].toolbar
        if name == INSTRUMENT_TOOLBAR and self.instrument is not None:
            return self.instrument.toolbar
        return ActionManager.get_toolbar(self, name)

    def has_toolbar(self, name: str) -> bool:
        return (name in self._rows or (name == INSTRUMENT_TOOLBAR and self.instrument is not None)
                or ActionManager.has_toolbar(self, name))

    @property
    def _leds(self) -> dict:
        return {name: row.led for name, row in self._rows.items()}

    def _merged(self, attribute: str) -> dict:
        merged = {}
        for row in self._rows.values():
            merged.update(getattr(row, attribute))
        return merged

    def _union(self, attribute: str) -> set[str]:
        return set().union(*(getattr(row, attribute) for row in self._rows.values()))

    @property
    def _value_widgets(self) -> dict[str, QtWidgets.QWidget]:
        return self._merged('value_widgets')

    @property
    def _sliders(self) -> dict[str, QtWidgets.QSlider]:
        return self._merged('sliders')

    @property
    def _displays(self) -> dict[str, QtWidgets.QLabel]:
        return self._merged('displays')

    @property
    def _pending(self) -> set[str]:
        return self._union('pending')

    @property
    def _failed(self) -> set[str]:
        return self._union('failed')

    @property
    def _reading(self) -> set[str]:
        return self._union('reading')

    @property
    def _grabbing(self) -> set[str]:
        return self._union('grabbing')

    def _led_color(self, name: str) -> QColor:
        """The status LED colour of the row showing *name*."""
        return self._row_of(name).led_color()

    def _write(self, name: str, value: object) -> None:
        """Write *value* to *name* through its row, as its widget would."""
        self._row_of(name)._write(name, value)

    # ── Views ────────────────────────────────────────────────────────────────

    def _show_view(self, name: str, shown: bool) -> None:
        """Show Graph: the view subscribes to *name* while shown, and only then."""
        if shown:
            self._view(name).setVisible(True)
            self._quantity_viewers[name].start()
        elif name in self._views:
            self._views[name].setVisible(False)
            self._quantity_viewers[name].stop()

    def _view(self, name: str) -> Dock:
        """The view dock of *name*, made when first shown or shown again after it was closed, right of the last
        one (of the device's dock for the first), as the Dashboard places its viewers.

        Holds a :class:`QuantityViewer`: the standard PyMoDAQ data viewer matching the quantity's
        declared shape (:func:`_viewer_type`) - the same ``Viewer0D``/``Viewer1D``/``Viewer2D``
        ``DAQ_Viewer`` itself uses - subscribed to the quantity while the view is shown.
        """
        if name not in self._views:
            viewer = QuantityViewer(self.controller, self._quantities[name], parent=self)
            self._quantity_viewers[name] = viewer
            self._viewers[name] = viewer.viewer
            dock = Dock(name, size=VIEW_DOCK_SIZE, closable=True)
            dock.setTitle(_caption(self._quantities[name]).capitalize())
            dock.addWidget(viewer.widget)
            dock.sigClosed.connect(lambda _dock, name=name: self._on_view_closed(name))
            self.dockarea.addDock(dock, 'right', list(self._views.values())[-1] if self._views else
                                  self.channels_dock)
            self._views[name] = dock
        return self._views[name]

    def _on_view_closed(self, name: str) -> None:
        """The user closed the view: unsubscribe it, and uncheck its action without firing it. Shown again, it is
        made anew (a closed dock has left the area)."""
        self._views.pop(name, None)
        self._quantity_viewers[name].stop()
        self._row_of(name).set_graph_checked(name, False)

    # ── Device ───────────────────────────────────────────────────────────────

    def initialize(self) -> None:
        """Open the device on its device thread. The status line reports the result. Nothing without a device."""
        if self.instrument is not None:
            self.instrument.initialize()

    def _uncheck_grabs(self) -> None:
        for row in self._rows.values():
            row.uncheck_grabs()

    def release(self) -> None:
        """Let go of the device shown: its views and settings closed, its rows and bar deleted, detached from the
        registry. The device closes when the last module lets go of it; the timeouts and epsilons set from here go
        back to their defaults (the controller is shared). The window shows no device after."""
        if not self._attached:
            return
        self._attached = False
        for name, dock in list(self._views.items()):
            self._quantity_viewers[name].stop()
            dock.close()
        for viewer in self._quantity_viewers.values():
            viewer.stop()
            viewer.widget.deleteLater()
            viewer.deleteLater()
        for row in self._rows.values():
            row.detach()
        for name in self._quantity_settings:
            self.controller.set_timeout(name, None)
            if QuantitySettings.has_epsilon(self._quantities[name]):
                self.controller.set_epsilon(name, None)
        for settings in self._quantity_settings.values():
            settings.close()
        self.settings_panel.close()
        self.settings_dock.setVisible(False)
        self.controller.device_status.disconnect(self._on_device_status)
        self._registry.detach(self._key)
        for row in self._rows.values():
            row.toolbar.deleteLater()
            row.deleteLater()
        self.instrument.dispose()
        self.instrument = self.controller = self.settings_panel = None
        self._key = None
        self._device_name = ''
        self._clear_device_state()
        self._show_no_device()

    def closeEvent(self, event):
        self.release()
        super().closeEvent(event)


def main():
    """``device_window``: a device window with no device, chosen in its selector among the installed ones"""
    from pymodaq_gui.qt_utils import mkQApp
    from pymodaq_gui.utils.shared_ui import SharedUI

    app = mkQApp('PyMoDAQ Device')
    window = DeviceWindow()
    window.resize(1000, 450)
    shared_ui = SharedUI(window)  # Help, Preferences and a Toolbars menu, as daq_move and daq_viewer have
    shared_ui.affect_application(window)
    shared_ui.show()
    sys.exit(app.exec())


if __name__ == '__main__':
    main()
