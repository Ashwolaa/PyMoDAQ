"""The device's instrument part: its name, Ini., Settings, Snap all / Grab all and status line, and its settings
tree."""
from __future__ import annotations

from typing import Callable

from pyqtgraph.parametertree import ParameterTree
from qtpy import QtCore, QtWidgets
from qtpy.QtCore import QObject, Signal

from pymodaq_utils.config import GlobalConfig

from pymodaq_gui.managers.action_manager import ActionManager
from pymodaq_gui.parameter.utils import clear_parameter_tree
from pymodaq_gui.qt_utils import follow_toolbar_style
from pymodaq_gui.utils.styling import ThemeColor

from pymodaq.control_modules.enums import ActionIconNames
from pymodaq.control_modules.devices.capabilities import Access, quantity_backed_by, quantity_from_setting
from pymodaq.control_modules.devices.controller import Controller
from pymodaq.control_modules.devices.setting_domain import params_of
from pymodaq.control_modules.devices.gui.utils import INSTRUMENT_TOOLBAR
from pymodaq.control_modules.row_preferences import remember_acquisition_mode

__all__ = ['InstrumentBar']

config = GlobalConfig()


class InstrumentBar(QObject, ActionManager):
    """A device's instrument part: its name, **Ini.** (open/close the device), **Settings**, its
    status line - as a toolbar (:attr:`toolbar`) - and its settings tree (:attr:`settings_tree`),
    both the host's to place.

    Driven by *controller* only: **Ini.** queues ``ini_hardware``/``close_hardware`` on its hardware
    thread, and the status line follows ``device_status``/``device_error``; :meth:`show_message`
    lets the host (its rows) write to it too. :attr:`settings_toggled` fires when **Settings** is
    clicked - showing the tree is the host's job, :meth:`set_settings_checked` keeps the button in step when the host hides it.

    **Snap all** and **Grab all**, one button (:attr:`acquisition_button`), act on the rows the host shows under the
    bar, as a compact dock's do on its modules: hidden until the host gives them with :meth:`set_collective_rows`.
    Grab all is checked as soon as a row grabs (see :meth:`follow_row`), so a click then stops them all.

    :meth:`hide_connection_settings` hides the connection settings from this tree only, where the host shows
    them elsewhere (the Dashboard, in the experiment's Details).

    The settings tree is the :class:`Controller`'s own GUI-side copy; its edits are relayed once, by
    the :class:`Controller` itself (``_relay_settings_change``), however many hosts show it.
    """

    settings_toggled = Signal(bool)

    def __init__(self, controller: Controller, title: str, parent: QObject | None = None) -> None:
        QObject.__init__(self, parent)
        bar = QtWidgets.QToolBar('Instrument')
        follow_toolbar_style(bar)
        ActionManager.__init__(self, toolbar=bar)
        self.reference_toolbar(INSTRUMENT_TOOLBAR, bar)
        self.controller = controller
        self.title = title
        self._disposed = False
        self.status_label = QtWidgets.QLabel('not open')

        title_label = QtWidgets.QLabel(title)
        title_label.setStyleSheet('font-weight: bold; font-size: 11pt;')
        self.add_widget('title', title_label, toolbar=INSTRUMENT_TOOLBAR)
        bar.addSeparator()
        self.add_action('ini', 'Ini.', ActionIconNames.INI, 'Open the device (uncheck to close it)',
                        checkable=True, icon_color=ThemeColor.RED, icon_checked_color=ThemeColor.GREEN,
                        toolbar=INSTRUMENT_TOOLBAR)
        self.connect_action('ini', lambda *_: self._set_device_open(self.get_action('ini').isChecked()))
        self.add_action('show_settings', 'Settings', 'settings', 'Show or hide the device settings',
                        checkable=True, icon_checked_color=ThemeColor.GREEN, toolbar=INSTRUMENT_TOOLBAR)
        self.connect_action('show_settings', lambda *_: self.settings_toggled.emit(
            self.get_action('show_settings').isChecked()))
        bar.addSeparator()
        self._collective_rows: Callable[[], list] = list
        self.add_action('snap_all', 'Snap all', 'looks_one', 'Read every row once', auto_toolbar=False)
        self.connect_action('snap_all', lambda *_: self._apply_to_rows('snap'))
        self.add_action('grab_all', 'Grab all', ActionIconNames.GRAB, 'Grab every row; while one is grabbing, stop them all',
                        checkable=True, icon_checked=ActionIconNames.GRAB_STOP, icon_checked_color=ThemeColor.GREEN,
                        auto_toolbar=False)
        self.connect_action('grab_all', lambda *_: self._grab_all(self.get_action('grab_all').isChecked()))
        self.acquisition_button = self.add_action_modes({'snap': 'snap_all', 'grab': 'grab_all'},
                                                        toolbar=INSTRUMENT_TOOLBAR)
        remember_acquisition_mode(self.acquisition_button, config, title)
        for name in ('snap_all', 'grab_all'):
            self.set_action_visible(name, False)
            self.set_action_enabled(name, False)
        spacer = QtWidgets.QWidget()  # pushes the status to the right end of the toolbar
        spacer.setSizePolicy(QtWidgets.QSizePolicy.Policy.Expanding, QtWidgets.QSizePolicy.Policy.Preferred)
        self.add_widget('spacer', spacer, toolbar=INSTRUMENT_TOOLBAR)
        self.add_widget('status', self.status_label, toolbar=INSTRUMENT_TOOLBAR)

        self._settings_tree: ParameterTree | None = None
        self._followed: dict = {}  # the Grab followed for each row, see follow_row
        self._connection_hidden = False  # hide_connection_settings was called: applied when the tree is made

        controller.device_status.connect(self._on_status)
        controller.device_error.connect(self._on_error)
        if controller.connected:  # made after the device opened (a dock or a row shown later): no status comes
            self._show_open(True)
            self.status_label.setText('open')

    def insert_before_spacer(self, widget: QtWidgets.QWidget) -> None:
        """Put *widget* on the toolbar after the buttons, before the spacer pushing the status to its right end"""
        spacer = self.get_action('spacer').widget
        before = next(action for action in self.toolbar.actions() if self.toolbar.widgetForAction(action) is spacer)
        self.toolbar.insertWidget(before, widget)

    @property
    def settings_tree(self) -> ParameterTree:
        """The controller's own settings, made when first asked: only the device's own bar shows them, not the
        bars heading its rows in the common docks"""
        if self._settings_tree is None:
            self._settings_tree = ParameterTree(showHeader=False)
            self._settings_tree.setParameters(self.controller.settings, showTop=False)
            self._settings_tree.setContextMenuPolicy(QtCore.Qt.ContextMenuPolicy.CustomContextMenu)
            self._settings_tree.customContextMenuRequested.connect(self._show_setting_menu)
            if self._connection_hidden:
                self._hide_connection_items()
        return self._settings_tree

    def dispose(self) -> None:
        """Delete the bar and its widgets, once only

        The controller may outlive the bar (another bar, row or device uses it): its settings would keep the
        settings tree alive, and its signals would reach deleted widgets. Deleting the bar disconnects them.
        """
        if self._disposed:
            return
        self._disposed = True
        if self._settings_tree is not None:
            clear_parameter_tree(self._settings_tree)  # its items no longer follow the controller's settings
            self._settings_tree.deleteLater()
        self.toolbar.deleteLater()  # its actions, and the slots connected to them, go with it
        self.deleteLater()

    def initialize(self) -> None:
        """Open the device on its device thread. The status line reports the result."""
        self.controller.open_device()

    def close_device(self) -> None:
        """Close the device on its device thread, everyone sharing it told first (``Controller.about_to_close``)"""
        self.controller.close_device()

    def _set_device_open(self, opened: bool) -> None:
        if opened:
            self.initialize()
        else:
            self.close_device()

    def setting_menu_entries(self, setting: str) -> list[tuple[str, object]]:
        """The (text, callable) entries of the settings tree's menu on the entry *setting*: make it a quantity of the
        device, as a control or a measurement, or stop; none for an entry that cannot be one"""
        controller = self.controller
        if setting in [q.name for q in controller.setting_quantities]:
            return [('Stop using as a quantity', lambda: self._change_quantities(
                controller.remove_setting_quantity, setting))]
        caps = controller.capabilities
        quantities = caps.quantities
        if setting in [q.name for q in quantities] or quantity_backed_by(quantities, setting) is not None:
            return []  # a quantity already, or backing one
        try:
            quantity_from_setting(params_of(controller.settings), setting, Access.CONTROL)
        except ValueError:
            return []
        return [(f'Use as a {access.value}', lambda access=access: self._change_quantities(
                    controller.add_setting_quantity, setting, access))
                for access in (Access.CONTROL, Access.MEASUREMENT)]

    def _change_quantities(self, change, *args) -> None:
        try:
            change(*args)
        except (ValueError, RuntimeError) as error:  # OwnershipError is a RuntimeError
            self.show_message(str(error))

    def _show_setting_menu(self, pos) -> None:
        item = self._settings_tree.itemAt(pos)
        param = getattr(item, 'param', None)
        entries = self.setting_menu_entries(param.name()) if param is not None else []
        if not entries:
            return
        menu = QtWidgets.QMenu(self._settings_tree)
        for text, callback in entries:
            menu.addAction(text).triggered.connect(lambda _checked=False, callback=callback: callback())
        menu.exec(self._settings_tree.viewport().mapToGlobal(pos))
        menu.deleteLater()

    def set_collective_rows(self, rows: Callable[[], list]) -> None:
        """Show Snap all and Grab all, acting on the rows *rows* returns (:class:`QuantityRow` s, read when clicked)"""
        self._collective_rows = rows
        for name in ('snap_all', 'grab_all'):
            self.set_action_visible(name, True)

    def _apply_to_rows(self, name: str, checked: bool | None = None) -> None:
        """Trigger each row's own action for *name* (see :meth:`QuantityRow.collective_action`); a checkable one
        only where it is not in the state *checked* already"""
        for row in self._collective_rows():
            action = row.collective_action(name)
            if action is None or not action.isEnabled():
                continue
            if checked is None or action.isChecked() != checked:
                action.trigger()

    def _grab_all(self, grab: bool) -> None:
        self._apply_to_rows('grab', grab)
        self._show_running()  # one another owner reads did not start, or goes on

    def follow_row(self, row) -> None:
        """Show whether *row*, one of those Grab all acts on, is grabbing. Called again when a part of the row is hidden
        or shown: it has no Grab while its readback is hidden"""
        action, followed = row.collective_action('grab'), self._followed.pop(row, None)
        if followed is not None and followed is not action:
            followed.toggled.disconnect(self._show_running)
        if action is not None:
            if followed is not action:
                action.toggled.connect(self._show_running)
            self._followed[row] = action
        self._show_running()

    def unfollow_row(self, row) -> None:
        """*row* is no longer one of those Grab all acts on"""
        followed = self._followed.pop(row, None)
        if followed is not None:
            followed.toggled.disconnect(self._show_running)
        self._show_running()

    @QtCore.Slot()
    def _show_running(self, *_) -> None:
        """Grab all checked while a row grabs, without grabbing or stopping any"""
        actions = [row.collective_action('grab') for row in self._collective_rows()]
        self.get_action('grab_all').setChecked(any(action is not None and action.isChecked() for action in actions))

    def show_message(self, text: str) -> None:
        self.status_label.setText(text)

    def set_settings_checked(self, checked: bool) -> None:
        """The host showed or hid the settings itself: the button follows (``setChecked`` fires no click)."""
        self.get_action('show_settings').setChecked(checked)

    def hide_connection_settings(self) -> None:
        """Hide the connection settings (see :mod:`~pymodaq.control_modules.devices.connection`) from
        :attr:`settings_tree`, and the groups left with nothing else shown; the other trees showing them keep them.
        The tree is made when first asked for: they are hidden then, if not made yet"""
        self._connection_hidden = True
        if self._settings_tree is not None:
            self._hide_connection_items()

    def _hide_connection_items(self) -> None:
        from pymodaq.control_modules.devices.connection import is_connection

        def hide(param) -> bool:
            """Hide *param* if it is a connection setting or holds only some; whether it was"""
            if param.hasChildren():
                hidden = [hide(child) for child in param.children()]
                gone = all(hidden)
            else:
                gone = is_connection(param)
            if gone:
                for item in param.items:
                    if item.treeWidget() is self._settings_tree:
                        item.setHidden(True)
            return gone

        for child in self.controller.settings.children():
            hide(child)

    def _on_status(self, connected: bool, info: str) -> None:
        self.status_label.setText(f"{'open' if connected else 'closed'}: {info}")
        self._show_open(connected)

    def _show_open(self, connected: bool) -> None:
        """Ini. checked and green while the device is open, without opening or closing it; Snap all and Grab all
        enabled while it is open, Grab all unchecked when it closes (closing stops every grab)."""
        for name in ('snap_all', 'grab_all'):
            self.set_action_enabled(name, connected)
        if not connected:
            self.get_action('grab_all').setChecked(False)  # not triggered: nothing is sent
        ini = self.get_action('ini')
        ini.blockSignals(True)
        ini.setChecked(connected)
        ini.blockSignals(False)
        ini.set_icon(ActionIconNames.INI, ThemeColor.GREEN if connected else ThemeColor.RED)

    def _on_error(self, message: str) -> None:
        self.status_label.setText(f'error: {message}')
