"""The Instruments panel's own tree items

- ``'instrument_group'`` (:class:`InstrumentParameter`): an instrument's group, its **Ini.**, **Settings**, status
  LED, and for a device **Own dock** and **Remove**, on its title line, so that they are there with the group
  collapsed. The two buttons are those of a
  device's :class:`~pymodaq.control_modules.devices.gui.instrument_bar.InstrumentBar`: same icons, same colours.
- ``'show_toggle'`` (:class:`ShowToggleParameter`): a row's show action, checked while its toolbar is shown.

A click only asks: :attr:`InstrumentParameter.sig_ini_requested` and :attr:`~InstrumentParameter.sig_settings_requested`
and :attr:`~InstrumentParameter.sig_own_dock_requested` carry the request, and the buttons show what the model then
sets with ``setOpts(initialized=..., status=..., settings_shown=..., own_dock=...)`` - a refused request puts the
button back.
"""
from __future__ import annotations

from pyqtgraph.parametertree.Parameter import registerParameterType
from pyqtgraph.parametertree.parameterTypes.basetypes import SimpleParameter, WidgetParameterItem
from qtpy import QtCore, QtGui, QtWidgets

from pymodaq_gui.parameter.pymodaq_ptypes.group import GroupParameter, GroupParameterItem
from pymodaq_gui.parameter.pymodaq_ptypes.led import (
    MultistateLedParameter, MultistateLedParameterItem, resolve_limits)
from pymodaq_gui.utils.styling import ThemeColor, create_icon
from pymodaq_gui.utils.widgets import MultistateLED

from pymodaq.control_modules.enums import ActionIconNames

__all__ = ['INSTRUMENT_TYPE', 'SHOW_TOGGLE_TYPE', 'InstrumentParameter', 'ShowToggleParameter']

INSTRUMENT_TYPE = 'instrument_group'
SHOW_TOGGLE_TYPE = 'show_toggle'
STATUS_LED_TYPE = 'instrument_status_led'


def _checkable_button(icon: QtGui.QIcon, text: str, tip: str) -> tuple[QtWidgets.QToolButton, QtGui.QAction]:
    """An icon-only button showing a checkable action, as in a toolbar"""
    button = QtWidgets.QToolButton()
    button.setAutoRaise(True)
    action = QtGui.QAction(icon, text, button)
    action.setCheckable(True)
    action.setToolTip(tip)
    button.setDefaultAction(action)
    return button, action


class InstrumentHeader(QtWidgets.QWidget):
    """An instrument's title line: **Ini.**, **Settings**, its status LED, **Own dock** and **Remove**"""

    def __init__(self, limits) -> None:
        super().__init__()
        layout = QtWidgets.QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(2)
        ini_button, self.ini = _checkable_button(
            create_icon(ActionIconNames.INI, ThemeColor.RED, ThemeColor.GREEN), 'Ini.',
            'Open the instrument (uncheck to close it)')
        settings_button, self.settings = _checkable_button(
            create_icon('settings', icon_checked_color=ThemeColor.GREEN), 'Settings',
            "Show or hide its settings in the Dashboard's Settings dock")
        self.led = MultistateLED(states=resolve_limits(limits), readonly=True)
        self.led.setToolTip('Its status')
        self.own_dock_button, self.own_dock = _checkable_button(
            create_icon('dock_to_bottom', icon_checked_color=ThemeColor.GREEN), 'Own dock',
            "Show its rows in its own dock (uncheck: with the actuators and detectors)")
        self.remove_button = QtWidgets.QToolButton()
        self.remove_button.setAutoRaise(True)
        self.remove = QtGui.QAction(create_icon('remove', ThemeColor.BLUE), 'Remove', self.remove_button)
        self.remove.setToolTip('Remove it from the Dashboard')
        self.remove_button.setDefaultAction(self.remove)
        layout.addWidget(ini_button)
        layout.addWidget(settings_button)
        layout.addWidget(self.led)
        layout.addWidget(self.own_dock_button)
        layout.addWidget(self.remove_button)
        layout.addStretch()


class InstrumentItem(GroupParameterItem):
    """A group whose title line holds an :class:`InstrumentHeader`"""

    def __init__(self, param: InstrumentParameter, depth: int) -> None:
        self.header = None  # optsChanged is called while the group is built, before the header exists
        super().__init__(param, depth)
        self.header = InstrumentHeader(param.opts.get('limits'))
        self.header.ini.triggered.connect(self._on_ini_clicked)  # triggered: a click only, not setChecked
        self.header.settings.triggered.connect(param.request_settings)
        self.header.own_dock.triggered.connect(self._on_own_dock_clicked)
        self.header.remove.triggered.connect(param.request_remove)
        self._show(param.opts)

    def _on_ini_clicked(self, checked: bool) -> None:
        """A click only asks: the button shows whether the instrument is open, which it says once it is (an
        opening may fail)"""
        self.param.request_ini(checked)
        self.header.ini.setChecked(bool(self.param.opts.get('initialized', False)))

    def _on_own_dock_clicked(self, checked: bool) -> None:
        """A click only asks: the button shows where the rows are, once the model has placed them"""
        self.param.request_own_dock(checked)
        self.header.own_dock.setChecked(bool(self.param.opts.get('own_dock', False)))

    def treeWidgetChanged(self) -> None:
        super().treeWidgetChanged()
        tree = self.treeWidget()
        if tree is None:
            return
        self.setFirstColumnSpanned(False)  # the title in column 0, the header in column 1
        tree.setItemWidget(self, 1, self.header)

    def optsChanged(self, param, opts) -> None:
        super().optsChanged(param, opts)
        if self.header is not None:
            self._show(opts)

    def _show(self, opts: dict) -> None:
        if 'initialized' in opts:
            self.header.ini.setChecked(bool(opts['initialized']))
        if 'settings_shown' in opts:
            self.header.settings.setChecked(bool(opts['settings_shown']))
        if 'status' in opts:
            self.header.led.set_state(opts['status'])
        if 'own_dock' in opts:
            self.header.own_dock.setChecked(bool(opts['own_dock']))
        if 'removable' in opts:
            self.header.remove_button.setVisible(bool(opts['removable']))
        if 'has_own_dock' in opts:  # a device's rows can be placed in a dock of its own; a legacy module has its own
            self.header.own_dock_button.setVisible(bool(opts['has_own_dock']))


class InstrumentParameter(GroupParameter):
    """An instrument's group

    Options
    -------
    initialized : bool
        Whether the instrument is open: **Ini.** is checked.
    settings_shown : bool
        Whether its settings are shown: **Settings** is checked.
    status : str
        The LED's state, one of *limits*.
    limits : list
        The LED's states (see :class:`~pymodaq_gui.parameter.pymodaq_ptypes.led.LedParameter`).
    own_dock : bool
        Whether its rows are in its own dock: **Own dock** is checked.
    removable : bool
        Whether its title line has **Remove**.
    has_own_dock : bool
        Whether its title line has **Own dock** (a device's: a legacy module has a dock of its own already).
    """

    itemClass = InstrumentItem
    sig_ini_requested = QtCore.Signal(object, bool)  # (this group, open)
    sig_settings_requested = QtCore.Signal(object, bool)  # (this group, shown)
    sig_own_dock_requested = QtCore.Signal(object, bool)  # (this group, in its own dock)
    sig_remove_requested = QtCore.Signal(object)  # (this group)

    def request_ini(self, opened: bool) -> None:
        """**Ini.** clicked: a request only. ``initialized`` changes once the instrument says it is open or closed
        (an opening may fail)"""
        self.sig_ini_requested.emit(self, bool(opened))

    def request_settings(self, shown: bool) -> None:
        """**Settings** clicked"""
        self.opts['settings_shown'] = bool(shown)
        self.sig_settings_requested.emit(self, bool(shown))

    def request_own_dock(self, own: bool) -> None:
        """**Own dock** clicked: a request only. ``own_dock`` changes once the rows are placed"""
        self.sig_own_dock_requested.emit(self, bool(own))

    def request_remove(self, *_args) -> None:
        """**Remove** clicked"""
        self.sig_remove_requested.emit(self)


class ShowToggleItem(WidgetParameterItem):
    """A checkable show action: the ``visibility`` icon, green while checked"""

    def makeWidget(self) -> QtWidgets.QToolButton:
        button, action = _checkable_button(create_icon('visibility', icon_checked_color=ThemeColor.GREEN),
                                           'Show', self.param.opts.get('tip', 'Show its toolbar'))
        button.sigChanged = action.toggled
        button.value = action.isChecked
        button.setValue = action.setChecked
        button.action = action
        self.hideWidget = False
        return button

    def updateDefaultBtn(self) -> None:
        self.defaultBtn.setVisible(False)


class ShowToggleParameter(SimpleParameter):
    """A bool shown as a checkable show action (see :class:`ShowToggleItem`)"""

    itemClass = ShowToggleItem

    def _interpretValue(self, v) -> bool:
        return bool(v)


class StatusLedItem(MultistateLedParameterItem):
    """A status, only shown: a read-only parameter disables its widget, which paints a LED grey whatever its state"""

    def __init__(self, param, depth) -> None:
        super().__init__(param, depth)
        self.widget.setEnabled(True)

    def optsChanged(self, param, opts) -> None:
        super().optsChanged(param, opts)
        self.widget.setEnabled(True)


class StatusLedParameter(MultistateLedParameter):
    """The status LED of a legacy module's line"""

    itemClass = StatusLedItem


registerParameterType(INSTRUMENT_TYPE, InstrumentParameter)
registerParameterType(STATUS_LED_TYPE, StatusLedParameter)
registerParameterType(SHOW_TOGGLE_TYPE, ShowToggleParameter)
