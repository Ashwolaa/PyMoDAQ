"""GUI side of one device: a window with an instrument toolbar and one toolbar per quantity.

A :class:`HardwareModule` attaches to the registry for its device and drives the returned
:class:`~pymodaq.control_modules.devices.controller.Controller`. It never touches the plugin or the
hardware thread directly.

Layout: the instrument toolbar sits on top (Ini., status, Settings). A channel dock on the left holds
one ``QToolBar`` per declared quantity, built from
:func:`~pymodaq.control_modules.devices.capabilities.toolbar_widgets`. Views (plots) open on the right.

The device is only polled while a channel is grabbed: ``Grab`` polls continuously, ``Snap`` and
``Read`` read once. ``Show Graph`` never polls: a shown view is a
:class:`~pymodaq.control_modules.devices.gui.quantity_viewer.QuantityViewer`, listening to whatever readings
reach the controller, until hidden.

Only the widgets handled in :meth:`HardwareModule._fill_channel_toolbar` are built; other default
names are skipped until they are implemented.
"""
from __future__ import annotations

from qtpy import QtWidgets
from qtpy.QtCore import Qt, Signal, Slot
from qtpy.QtGui import QColor

from pymodaq_utils.config import GlobalConfig as Config

from pymodaq_gui.managers.action_manager import ActionManager
from pymodaq_gui.plotting.data_viewers.base import ViewerBase

from pymodaq.control_modules.devices.capabilities import Quantity
from pymodaq.control_modules.devices.controller import Controller
from pymodaq.control_modules.devices.hardware_registry import HardwareKey, HardwareRegistry
from pymodaq.control_modules.devices.gui.instrument_bar import InstrumentBar
from pymodaq.control_modules.devices.gui.quantity_row import QuantityRow
from pymodaq.control_modules.devices.gui.quantity_viewer import QuantityViewer
from pymodaq.control_modules.devices.gui.utils import (  # noqa: F401 - SLIDER_WIDTH, _colors, _viewer_type
    ACTION_WIDTH, DISPLAY_WIDTH, INSTRUMENT_TOOLBAR, SLIDER_WIDTH, VALUE_WIDTH, _caption, _colors, caption_width,
    _viewer_type, row_action_count, rows_of)  # are imported from here by tests and examples

__all__ = ['HardwareModule']

config = Config()

# Default from config_template.toml's [hardware_module] section; stays a plain module global (not
# inlined where used) so a test can still monkeypatch it directly. Settling's own SETTLE_POLL_MS and
# SETTLE_TIMEOUT_S live in controller.py, next to the watch they configure.
DEFAULT_GRAB_PERIOD_MS = config('pymodaq', 'hardware_module', 'grab_period_ms')


class _ViewDock(QtWidgets.QDockWidget):
    """A view dock that tells its owner when the user closes it."""

    closed = Signal()

    def closeEvent(self, event):
        super().closeEvent(event)
        self.closed.emit()


class HardwareModule(QtWidgets.QMainWindow, ActionManager):
    """One device: instrument toolbar on top, channel toolbars in a dock on the left.

    Parameters
    ----------
    key :
        Identity of the device in the registry.
    plugin_class :
        The new-style plugin class of the device.
    params_state :
        Saved plugin settings, used only by the first module that attaches to *key*.
    registry :
        Registry to attach to. Defaults to the process-wide one.
    grab_period_ms :
        Polling period of a grabbed channel. Defaults to config_template.toml's
        ``[hardware_module] grab_period_ms``.
    """

    def __init__(self, key: HardwareKey, plugin_class: type, params_state: dict | None = None,
                 registry: HardwareRegistry | None = None, parent: QtWidgets.QWidget | None = None,
                 grab_period_ms: float = DEFAULT_GRAB_PERIOD_MS):
        QtWidgets.QMainWindow.__init__(self, parent)
        ActionManager.__init__(self)
        self._registry = registry if registry is not None else HardwareRegistry.get()
        self._key = key
        self._attached = True
        self._grab_period_ms = grab_period_ms
        self._quantities: dict[str, Quantity] = {}
        self._rows: dict[str, QuantityRow] = {}  # by row name; a readback or merged control is in its row
        self._views: dict[str, _ViewDock] = {}
        self._quantity_viewers: dict[str, QuantityViewer] = {}
        self._viewers: dict[str, ViewerBase] = {}  # each QuantityViewer's own viewer, by name
        self.controller: Controller = self._registry.attach(key, plugin_class, params_state)
        self.setWindowTitle(plugin_class.__name__)
        self.setCentralWidget(QtWidgets.QWidget())  # the area the views will fill

        self.setup_actions()
        self._build_channels(self.controller.capabilities)
        self._build_settings()
        self.controller.device_status.connect(self._on_status)

    @property
    def title(self) -> str:
        """For SharedUI: lets it merge this module's toolbars and menus when run standalone."""
        return self.windowTitle()

    @property
    def status_label(self) -> QtWidgets.QLabel:
        """The status line, at the right end of the instrument toolbar."""
        return self.instrument.status_label

    # ── Layout ───────────────────────────────────────────────────────────────

    def setup_actions(self) -> None:
        """The instrument toolbar, on top: an :class:`InstrumentBar` (name, Ini., Settings, status)."""
        # Built before the rows: its status handler is then connected first (Qt calls slots in
        # connection order), so a row's own message on reconnect is not overwritten with 'open: ...'.
        self.instrument = InstrumentBar(self.controller, self.title, parent=self)
        self.addToolBar(Qt.ToolBarArea.TopToolBarArea, self.instrument.toolbar)
        self.instrument.about_to_close.connect(self._uncheck_grabs)

    def _build_settings(self) -> None:
        """The instrument's settings tree in a dock, shown and hidden by its Settings button.

        Edits go to the hardware thread through the :class:`Controller`'s own relay, wired once on
        the shared :class:`Controller` - not here: every window sharing a device edits the same
        settings tree, so a per-window connection would double up (or N-tuple up) a single edit.
        """
        self.settings_dock = QtWidgets.QDockWidget('Settings', self)
        self.settings_dock.setWidget(self.instrument.settings_tree)
        self.addDockWidget(Qt.DockWidgetArea.LeftDockWidgetArea, self.settings_dock)
        self.settings_dock.hide()
        self.instrument.settings_toggled.connect(self.settings_dock.setVisible)
        self.settings_dock.visibilityChanged.connect(self.instrument.set_settings_checked)

    def _build_channels(self, caps) -> None:
        """One :class:`QuantityRow` per row, stacked in a dock on the left. A readback is shown in its
        control's row, a merged control in its target's."""
        container = QtWidgets.QWidget()
        layout = QtWidgets.QVBoxLayout(container)
        layout.setSpacing(8)
        for quantity in caps.measurements + caps.controls:
            self._quantities[quantity.name] = quantity
        rows, merged_into = rows_of(caps)
        name_width = caption_width(_caption(q) for q in rows)
        # a whole row fits without the toolbar's overflow arrow: name, display, value, its buttons, separators
        max_actions = max((row_action_count(q, self._quantities, merged_into.get(q.name, [])) for q in rows),
                          default=4)
        container.setMinimumWidth(
            name_width + DISPLAY_WIDTH + VALUE_WIDTH + SLIDER_WIDTH + max_actions * ACTION_WIDTH + 60)
        for quantity in rows:
            row = QuantityRow(self.controller, quantity, self._quantities, merged_into.get(quantity.name, []),
                              name_width=name_width, grab_period_ms=self._grab_period_ms, parent=self)
            row.message.connect(self.instrument.show_message)
            row.show_graph_toggled.connect(self._show_view)
            self._rows[quantity.name] = row
            layout.addWidget(row.toolbar)
        layout.addStretch()
        self.channels_dock = QtWidgets.QDockWidget('Channels', self)
        self.channels_dock.setWidget(container)
        self.addDockWidget(Qt.DockWidgetArea.LeftDockWidgetArea, self.channels_dock)
        # Closed from construction, like each row's own toolbar: re-enabled by _on_status.
        self.channels_dock.setEnabled(False)

    # ── The rows, seen as one window (what this window's own callers and tests look at) ──

    def _row_of(self, name: str) -> QuantityRow:
        """The row showing *name*: its own, or its control's for a readback or a merged control."""
        for row in self._rows.values():
            if name in row.channels:
                return row
        raise KeyError(name)

    def _pieces(self) -> list[ActionManager]:
        return [self, self.instrument, *self._rows.values()]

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
        if name == INSTRUMENT_TOOLBAR:
            return self.instrument.toolbar
        return ActionManager.get_toolbar(self, name)

    def has_toolbar(self, name: str) -> bool:
        return name in self._rows or name == INSTRUMENT_TOOLBAR or ActionManager.has_toolbar(self, name)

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
        view = self._view(name)
        view.setVisible(shown)
        if shown:
            self._quantity_viewers[name].start()
        else:
            self._quantity_viewers[name].stop()

    def _view(self, name: str) -> _ViewDock:
        """The view dock of *name*, created on first use and hidden until shown.

        Holds a :class:`QuantityViewer`: the standard PyMoDAQ data viewer matching the quantity's
        declared shape (:func:`_viewer_type`) - the same ``Viewer0D``/``Viewer1D``/``Viewer2D``
        ``DAQ_Viewer`` itself uses - subscribed to the quantity while the view is shown.
        """
        if name not in self._views:
            viewer = QuantityViewer(self.controller, self._quantities[name], parent=self)
            self._quantity_viewers[name] = viewer
            self._viewers[name] = viewer.viewer
            dock = _ViewDock(name, self)
            dock.setWidget(viewer.widget)
            dock.closed.connect(lambda name=name: self._on_view_closed(name))
            self.addDockWidget(Qt.DockWidgetArea.RightDockWidgetArea, dock)
            dock.hide()
            self._views[name] = dock
        return self._views[name]

    def _on_view_closed(self, name: str) -> None:
        """The user closed the view: unsubscribe it, and uncheck its action without firing it."""
        self._quantity_viewers[name].stop()
        self._row_of(name).set_graph_checked(name, False)

    # ── Device ───────────────────────────────────────────────────────────────

    def initialize(self) -> None:
        """Open the device on its hardware thread. The status line reports the result."""
        self.instrument.initialize()

    def _uncheck_grabs(self) -> None:
        for row in self._rows.values():
            row.uncheck_grabs()

    def release(self) -> None:
        """Detach from the registry. The device closes when the last module lets go of it."""
        if self._attached:
            self._attached = False
            for row in self._rows.values():
                row.detach()
            self._registry.detach(self._key)

    def closeEvent(self, event):
        self.release()
        super().closeEvent(event)

    # ── Signals from the controller (the instrument bar and each row follow theirs themselves) ──

    @Slot(bool, str)
    def _on_status(self, connected: bool, _info: str) -> None:
        self.channels_dock.setEnabled(connected)  # nothing in it is safe to click before this
