"""One row of a device - a control with its readback and the controls merged into it, or a measurement -
as a toolbar with its own actions, status LED and state."""
from __future__ import annotations

from typing import Callable
from weakref import ref

import numpy as np
from qtpy import QtWidgets
from qtpy.QtCore import QObject, QSignalBlocker, Qt, Signal
from qtpy.QtGui import QColor

from pymodaq_data.data import DataWithAxes

from pymodaq_utils.config import GlobalConfig

from pymodaq_gui.managers.action_manager import ActionManager, ActionModeButton
from pymodaq_gui.managers.toolbar_extras import ToolbarExtras
from pymodaq_gui.parameter.utils import get_param_from_name
from pymodaq_gui.qt_utils import follow_toolbar_style
from pymodaq_gui.utils.styling import ThemeColor, create_color, create_font
from pymodaq_gui.utils.widget_sync import SyncMode, ValueSync, make_property_getter, make_property_setter
from pymodaq_gui.utils.widgets.label import ElidedLabel
from pymodaq_gui.utils.widgets.multistate_led import MultistateLED
from pymodaq_gui.utils.widgets.toolbar_columns import MAX_WIDTH, BlankCell, set_column_width

from pymodaq.control_modules.enums import ActionIconNames
from pymodaq.control_modules.devices.capabilities import Access, Quantity, row_channels
from pymodaq.control_modules.devices.controller import Controller, OutOfBounds, OwnershipError
from pymodaq.control_modules.devices.gui.representations import (
    RepresentationFactory, RepresentationRule, representation_of)
from pymodaq.control_modules.devices.gui.utils import (
    CAPTION_LETTER_SPACING, DISPLAY_WIDTH, SLIDER_STEPS, SLIDER_WIDTH, SLOTS, VALUE_WIDTH, _access_color, _caption,
    _format, _kind_icon, _shape_text, _led_states, _range_of, _row_widgets, _viewer_type)
from pymodaq.control_modules.kind_icons import ThemeFollower
from pymodaq.control_modules.row_preferences import remember_acquisition_mode, remember_pins

__all__ = ['QuantityRow']

# the compact docks' actions on all their rows (snap, grab...), by name: the suffix of this row's own action
COLLECTIVE_ACTIONS = {'snap': 'read', 'grab': 'grab', 'get_value': 'read', 'refresh_value': 'grab',
                      'show_graph': 'show_graph', 'show_graphs': 'show_graph'}
config = GlobalConfig()

SHOW_GRAPH_TIP = 'Show or hide the graph'
# the column of each slot, by the names a legacy module's row gives them (DAQMoveUI.alignment)
SLOT_COLUMNS = {'display': 'value', 'value': 'setpoint', 'slider': 'slider'}
NARROW_WIDTH = 80  # of a value or a slider, in a dock too narrow
EXTRA_COLUMNS = ('second_setpoint', 'relative_move')  # those of a DAQ_Move no device's row has
LED_SIZE = 12  # among its device's rows
LEGACY_LED_SIZE = 20  # among legacy modules: their LED's size (MultistateLED's default)


class QuantityRow(QObject, ActionManager):
    """One row of a device, as a toolbar (:attr:`toolbar`) the host places wherever it wants.

    A row is a measurement, or a control together with its readback (shown in the same row: its
    display and its read/grab actions read the readback) and the binary controls merged into it
    (``merge_into``, each a checkable action). Its channels are :attr:`channels`. Its columns are the same
    for every row, in the same order, from the most to the least needed while the device is used: the icon of its
    kind of quantity, name, status LED, settings, Stop, acquisition (Snap and Grab as one button,
    :attr:`acquisition_button`), display, value widget, slider, Show Graph. A column the row does not use is blank,
    so a host can line its rows up (:attr:`alignment`). What only some quantities have, the declared actions and the
    merged controls, is in :attr:`extras`: pinned on the row or in its ``⋯`` menu, as the user prefers. *key*, if
    given, is what the user's choices for this row are saved under. *caption* replaces the name slot's text: a host
    showing the rows of several devices together names the device too.

    It talks to its device through *controller* only and reacts to the controller's signals for its
    own channels only, so any number of rows - of any number of devices - can live in one host. Its
    actions are its own (``get_action(f'{channel}_read')`` …), so two devices declaring the same
    quantity name never collide. What is the host's to decide goes out as signals: :attr:`message`, a
    status-line text (an error, a refusal), and :attr:`show_graph_toggled`, a Show Graph click - the
    host places the view (see :class:`QuantityViewer`) and calls :meth:`set_graph_checked` if the
    view is closed some other way.

    *key* names the row in the user's configuration, which keeps the last acquisition mode and the pins they
    chose for it; without one, nothing is kept.

    *source*, if given, is where the row comes from (its device and quantity): the icon is then a button, the
    **source** button, with *source* as its tooltip and a menu for the host to fill (:meth:`set_source_menu`). A click
    on it goes out as :attr:`source_clicked`: the host shows where the row comes from. The name, the LED and the source button stay
    enabled while the device is closed; the rest of the row is disabled until it opens.
    """

    message = Signal(str)                   # a status line for the host: 'error: ...'
    show_graph_toggled = Signal(str, bool)  # (channel, shown): the host shows or hides that view
    source_clicked = Signal()               # the source button: the host shows where the row comes from
    settings_toggled = Signal(bool)         # its gear: the host shows or hides the quantity's settings

    def __init__(self, controller: Controller, quantity: Quantity, merged: list[Quantity] | None = None,
                 grab_period_ms: float = 200.0, parent: QObject | None = None, caption: str | None = None,
                 source: str | None = None, key: str = '') -> None:
        QObject.__init__(self, parent)
        bar = QtWidgets.QToolBar(quantity.name)
        follow_toolbar_style(bar)
        ActionManager.__init__(self, toolbar=bar)  # the row's toolbar is ActionManager's own `toolbar`
        self.reference_toolbar(quantity.name, bar)
        self.controller = controller
        self.name = quantity.name
        self.access = quantity.access  # a control's row or a measurement's: fixed, as the quantity's access is
        self._merged = list(merged or [])
        self._caption = caption  # the text of the name slot; by default the quantity's own caption
        self._source = source
        self.source_button: QtWidgets.QToolButton | None = None
        self.acquisition_button: ActionModeButton | None = None  # none for a control without readback
        self._columns: dict[str, QtWidgets.QWidget] = {}  # see alignment
        self._last_value = ''  # the text of the last single value read
        self._grab_period_ms = grab_period_ms
        self._attached = True
        self._module_look = False  # see set_module_look
        self._locked = False  # see set_locked
        self.channels: list[str] = row_channels(quantity, self._merged)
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
        self._hidden: set[str] = set()  # the parts not shown, see set_part_shown
        self._readback_columns: dict[str, tuple] = {}  # by slot: (column, the readback's widget, a blank)
        self.used_slots: set[str] = set()  # the fixed slots ('display', 'value', 'slider') this row fills
        self._domain_widgets: dict[str, tuple[QtWidgets.QWidget, str]] = {}  # each control's: (widget, kind)
        self._fill_toolbar(quantity)
        if self.acquisition_button is not None:
            remember_acquisition_mode(self.acquisition_button, config, key)
        remember_pins(self.extras, config, key)
        # Closed from construction: a click while closed would reach the device thread's silent
        # no-op for a closed device, with no feedback at all - _on_status enables the row on connect.
        self._enable(controller.connected)

        controller.device_status.connect(self._on_status)
        controller.written.connect(self._on_written)
        controller.settled.connect(self._on_settled)
        controller.write_failed.connect(self._on_write_failed)
        controller.action_done.connect(self._on_action_done)
        controller.action_failed.connect(self._on_action_failed)
        controller.read_failed.connect(self._on_read_failed)
        controller.new_reading.connect(self._on_new_reading)
        controller.poll_stopped.connect(self._on_poll_stopped)
        controller.quantity_updated.connect(self._on_quantity_updated)
        self._refresh_led()

    def show_slots(self, slots) -> None:
        """Keep the empty slots of *slots* only: a host whose rows never use a slot drops it from every row,
        so their actions line up without a column of blank space"""
        for slot in SLOTS:
            name = f'{self.name}_{slot}_slot'
            if self.has_action(name):
                self.set_action_visible(name, slot in slots and slot not in self.used_slots)

    def _part_actions(self, channel: str) -> list[str]:
        """What the row shows of *channel*, a part of it: the readback's display, Read, Grab and Show Graph, or the
        button of a control merged into it"""
        names = [f'{channel}_{suffix}' for suffix in ('read', 'grab', 'show_graph', 'merged')]
        if channel == self._channel:
            names.append(f'{self.name}_display')
        return [name for name in names if self.has_action(name)]

    def set_part_shown(self, channel: str, shown: bool) -> None:
        """Show or hide a part of the row: its readback, or a control merged into it. Hidden, its acquisition stops
        and its graph closes; a move still reads the readback to know when it is there. The host then lines its rows
        up again (:attr:`used_slots` changes)."""
        if channel == self.name or channel not in self.channels:
            raise KeyError(f'{channel!r} is not a part of the row {self.name!r}')
        if not shown:
            if channel in self.grabbing:
                self._set_grab_checked(channel, False)
                self._set_grabbing(channel, False)
            if self.has_action(f'{channel}_show_graph') and self.is_action_checked(f'{channel}_show_graph'):
                self.set_graph_checked(channel, False)
                self.show_graph_toggled.emit(channel, False)
        for name in self._part_actions(channel):
            self.set_action_visible(name, shown)
        self._hidden = self._hidden - {channel} if shown else self._hidden | {channel}
        if channel == self._channel:
            (self.used_slots.add if shown else self.used_slots.discard)('display')
            for slot, (column, widget, blank) in self._readback_columns.items():
                self._columns[column] = widget if shown else blank
                self.set_action_visible(f'{self.name}_{slot}_slot', not shown)

    def set_module_look(self, on: bool) -> None:
        """Name the row as a legacy module names its own (*on*), among which a host can place it: the modules'
        font, coloured green while the device is open. Off, the row's compact name (bold capitals in its access
        colour), for a row among other rows of its device."""
        self._module_look = on
        self.led.set_size(LEGACY_LED_SIZE if on else LED_SIZE)
        if self.source_button is not None:
            self.set_action_visible(f'{self.name}_ini_slot', on)
        if self.access is Access.CONTROL:
            for column in EXTRA_COLUMNS:  # of a DAQ_Move
                self.set_action_visible(f'{self.name}_{column}_slot', on)
        if self.access is Access.MEASUREMENT:  # as a detector's row: no value shown, but a state next to the name
            self.set_action_visible(f'{self.name}_display', not on)
            self._value_separator.setVisible(not on)
            self.set_action_visible(f'{self.name}_stop_slot', not on)
            self._show_state()
        label = self.caption_label
        if on:
            label.setFont(create_font('Tahoma', 14, True, True))  # as ControlModuleUI._setup_name_widget
            label.setMinimumWidth(0)  # its own width, until its host lines it up with others
            label.setMaximumWidth(MAX_WIDTH)
        else:
            label.setFont(QtWidgets.QLabel().font())
        self._refresh_name_color()

    def collective_action(self, name: str) -> QtWidgets.QWidgetAction | None:
        """This row's action for the dock's action *name* on all its rows (see :data:`COLLECTIVE_ACTIONS`), on
        the channel it displays; None if it has none"""
        suffix = COLLECTIVE_ACTIONS.get(name)
        if suffix is None or self._channel in self._hidden or not self.has_action(f'{self._channel}_{suffix}'):
            return None
        return self.get_action(f'{self._channel}_{suffix}')

    def set_locked(self, locked: bool) -> None:
        """The dock's lock: everything that reads or writes the device is disabled; what only shows (name, LED,
        source, display, Show Graph) stays enabled, and what stops the device"""
        self._locked = locked
        self._enable(self.controller.connected)

    def _enable(self, connected: bool) -> None:
        """Enable what can be clicked while the device is open and the row unlocked: all but the name, LED and
        source button, which stay enabled (nothing else is safe to click before the device opens); the lock
        leaves enabled what only shows, and Stop"""
        always = {f'{self.name}_{slot}' for slot in ('name', 'led', 'source', 'kind', 'settings')}  # set while closed, too
        unlocked = {f'{self.name}_display', *self._stops, *(f'{channel}_show_graph' for channel in self.channels)}
        for name in self.actions_names:
            if name not in always:
                self.set_action_enabled(name, connected and (not self._locked or name in unlocked))

    def _refresh_name_color(self) -> None:
        label = self.caption_label
        if self._module_look:
            color = create_color(ThemeColor.GREEN if self.controller.connected else ThemeColor.TEXT)
            label.setStyleSheet(f'color: {QColor(color).name()};')
        else:
            label.setStyleSheet(f'color: {self._name_color}; font-weight: bold; '
                                f'letter-spacing: {CAPTION_LETTER_SPACING}px;')

    def set_caption(self, text: str) -> None:
        """The text of the name slot: its host renamed the row"""
        self._caption = text
        self.caption_label.setText(text)

    @property
    def alignment(self) -> dict[str, QtWidgets.QWidget | None]:
        """Its widget in each column a host lines up across its rows, by the name of the column (see
        :func:`~pymodaq_gui.utils.widgets.toolbar_columns.line_up`)"""
        hidden = (*SLOT_COLUMNS.values(), 'stop') if self._module_look and self.access is Access.MEASUREMENT else ()
        return {column: widget for column, widget in self._columns.items() if column not in hidden}

    def set_source_menu(self, fill: Callable[[QtWidgets.QMenu], None]) -> None:
        """Give the source button an arrow opening a menu, filled by *fill* each time it opens (what else the row
        can show); nothing for a row without a source"""
        if self.source_button is None:
            return
        menu = QtWidgets.QMenu(self.source_button)
        self.source_button.setMenu(menu)
        self.source_button.setPopupMode(QtWidgets.QToolButton.ToolButtonPopupMode.MenuButtonPopup)
        menu.aboutToShow.connect(lambda: fill(menu))

    def _quantity(self, name: str) -> Quantity:
        """The quantity *name* as it is now: its controller owns it (one following its setting is replaced)"""
        return self.controller.quantity(name)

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
        self._channel = channel  # the one its display, read, grab and Show Graph are on
        has_display = is_measurement or bool(quantity.readback)

        label = ElidedLabel(self._caption or _caption(quantity))  # shown; the name stays the identifier
        self._name_color = _access_color(quantity)
        label.setContentsMargins(0, 0, 6, 0)  # before the LED
        self.caption_label = label
        self._refresh_name_color()
        kind = 'measurement: read from the device' if is_measurement else 'control: set on the device'
        label.setToolTip(f'{row} ({kind})')
        if self._source is not None:  # first: what the row is
            button = QtWidgets.QToolButton()
            button.setText(self._source)
            button.setToolTip(f'{self._source}\nShow it in the Experiment dock')
            button.clicked.connect(self.source_clicked)
            self.source_button = button
            self.add_widget(f'{row}_source', button, toolbar=row)
            self._columns['source'] = button
        else:
            image = QtWidgets.QLabel()
            image.setToolTip(label.toolTip())
            image.setContentsMargins(2, 0, 2, 0)
            self.add_widget(f'{row}_kind', image, toolbar=row)
            self._columns['source'] = image
        self._show_kind()
        ThemeFollower(self._columns['source'], self._show_kind)
        self.add_widget(f'{row}_name', label, toolbar=row)
        self.led = MultistateLED(states=_led_states(), size=LED_SIZE, readonly=True)  # the row status: see led_state
        self.add_widget(f'{row}_led', self.led, toolbar=row)  # after the name, as on a legacy module's row
        if self._source is not None:
            # where a legacy row has its Ini. button: a device's opens and closes all its rows, it is in their menu
            ini_slot = BlankCell()
            self.add_widget(f'{row}_ini_slot', ini_slot, toolbar=row)
            self._columns['connect'] = ini_slot
            self.set_action_visible(f'{row}_ini_slot', False)  # in the module look only
        # its quantity's settings (wait time, timeout), not the device's (its instrument bar's gear, or the Instruments
        # panel): an icon of its own, so the two are not taken one for the other
        self.add_action(f'{row}_settings', 'Settings', 'tune',
                        'Show the settings of this quantity (wait time, timeout)', checkable=True,
                        icon_checked_color=ThemeColor.GREEN, toolbar=row)
        self.connect_action(f'{row}_settings', lambda *_: self.settings_toggled.emit(  # no argument on PySide6
            self.get_action(f'{row}_settings').isChecked()))
        self._columns['settings'] = self._button_of(f'{row}_settings')
        self._columns['name'] = label

        widgets = _row_widgets(quantity, {q.name: q for q in self.controller.quantities})
        bar = self.toolbar
        bar.addSeparator()
        # always the control's own channel: an action is declared on it, never on its readback
        buttons = [name for name in quantity.actions if name in widgets]
        stops = [name for name in buttons if quantity.actions[name].interrupts]
        self._stops = {f'{row}_{name}' for name in stops}
        for action_name in stops:  # always on the row, at the same place
            self._add_action_button(action_name)
        if stops:
            self._columns['stop'] = self._button_of(f'{row}_{stops[0]}')
        else:
            self._add_blank('stop')
        if 'read' in widgets or 'label' in widgets:
            self._add_read_action(channel, 'Read', ActionIconNames.SNAP)
        if 'snap' in widgets:
            self._add_read_action(channel, 'Snap', ActionIconNames.SNAP)
        if 'grab' in widgets:
            self._add_grab_action(channel)
        modes = {mode: f'{channel}_{suffix}' for mode, suffix in (('snap', 'read'), ('grab', 'grab'))
                 if self.has_action(f'{channel}_{suffix}')}
        if modes:
            self.acquisition_button = self.add_action_modes(modes, toolbar=row)
            self._columns['acquire'] = self.acquisition_button
        else:
            self._add_blank('acquire')
        if quantity.readback:  # it can be hidden, see set_part_shown
            self._add_stand_in('acquire')
        self._value_separator = bar.addSeparator()
        if has_display:
            self._add_display(channel)
            self.used_slots.add('display')
            if quantity.readback:
                self._add_stand_in('display')
        else:
            self._add_placeholder('display')
        if 'value' in widgets or 'toggle' in widgets or 'selector' in widgets:
            self._add_representation(quantity)
            self.used_slots.add('value')
        else:
            self._add_placeholder('value')
        if 'slider' in widgets:
            self._add_slider(quantity)
            self.used_slots.add('slider')
        else:
            self._add_placeholder('slider')
        if not is_measurement:
            for column in EXTRA_COLUMNS:
                self._add_blank(column)
                self.set_action_visible(f'{row}_{column}_slot', False)  # in the module look only
        bar.addSeparator()
        if 'show_graph' in widgets:
            _viewer_type(self._quantity(channel))  # fails now, at construction, for a shape
            # nothing here can render - the same check a QuantityViewer would otherwise only hit
            # much later, deep inside a Qt paint callback, the first time Show Graph is clicked
            self._add_show_graph_action(channel)
            self._columns['graph'] = self._button_of(f'{channel}_show_graph')
        else:
            self._add_blank('graph')
        if quantity.readback:
            self._add_stand_in('graph')
        self.extras = ToolbarExtras(bar)
        for action_name in buttons:
            if action_name not in stops:
                self._add_action_button(action_name, extra=True)
        for merged in self._merged:
            self._add_merged_action(merged)

    def _show_kind(self) -> None:
        """The icon of the kind of its quantity, in the colours of the theme"""
        icon, widget = _kind_icon(self._quantity(self.name)), self._columns['source']
        if self.source_button is not None:
            widget.setIcon(icon)
        else:
            widget.setPixmap(icon.pixmap(self.toolbar.iconSize()))

    def _button_of(self, action_name: str) -> QtWidgets.QWidget:
        """The button its toolbar shows an action with"""
        return self.toolbar.widgetForAction(self.get_action(action_name))

    def _add_blank(self, column: str) -> None:
        """Nothing in *column*, which other rows may use"""
        cell = BlankCell()
        self.add_widget(f'{self.name}_{column}_slot', cell, toolbar=self.name)
        self._columns[column] = cell

    def _add_stand_in(self, slot: str) -> None:
        """A blank for the *slot* just filled, shown only while the readback, which is what fills it, is hidden: what
        comes after stays lined up"""
        column = SLOT_COLUMNS.get(slot, slot)
        widget = self._columns[column]
        if isinstance(widget, BlankCell):
            return  # nothing of the readback there
        if slot in SLOT_COLUMNS:
            self._add_placeholder(slot)
        else:
            self._add_blank(slot)
        self._readback_columns[slot] = (column, widget, self._columns[column])
        self._columns[column] = widget
        self.set_action_visible(f'{self.name}_{slot}_slot', False)

    def _add_placeholder(self, slot: str) -> None:
        """An empty column, so that a row without this slot keeps the others aligned."""
        cell = BlankCell()
        self.add_widget(f'{self.name}_{slot}_slot', cell, toolbar=self.name)
        self._columns[SLOT_COLUMNS[slot]] = cell

    def _add_display(self, channel: str) -> None:
        display = ElidedLabel('-')  # shortened, not cut, in the width its host gives it
        display.setFixedWidth(DISPLAY_WIDTH)
        set_column_width(display, DISPLAY_WIDTH, NARROW_WIDTH)
        self._columns['value'] = display
        display.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self.displays[channel] = display
        self.add_widget(f'{self.name}_display', display, toolbar=self.name)

    def _add_read_action(self, channel: str, text: str, icon: str) -> None:
        self.add_action(f'{channel}_read', text, icon, f'{text} the value once', auto_toolbar=False)
        self.connect_action(f'{channel}_read', lambda *_, channel=channel: self._read(channel))

    def _add_grab_action(self, channel: str) -> None:
        self.add_action(f'{channel}_grab', 'Grab', ActionIconNames.GRAB, 'Follow the value continuously',
                        checkable=True, icon_checked=ActionIconNames.GRAB_STOP,
                        icon_checked_color=ThemeColor.GREEN, auto_toolbar=False)
        self.connect_action(f'{channel}_grab', lambda *_, channel=channel: self._set_grabbing(
            channel, self.get_action(f'{channel}_grab').isChecked()))

    def _add_action_button(self, action_name: str, extra: bool = False) -> None:
        """The row control's one declared action as a button, its look taken from the declared
        :class:`~pymodaq.control_modules.devices.capabilities.Action` (icon and label): one of the row's
        :attr:`extras` with *extra*, at the end of its fixed part otherwise.

        A ``checkable`` one (e.g. a hardware dark-reference toggle) stays pressed between clicks
        instead of firing once; its new checked state is read off the button itself and passed along,
        since ``_run_action`` otherwise has no way to know which way it just flipped."""
        name = self.name
        action = self._quantity(name).actions[action_name]
        label = action.label or action_name.replace('_', ' ').title()
        button_name = f'{name}_{action_name}'
        self.add_action(button_name, label, action.icon, f'{label} this {self.access.value}',
                        toolbar=None if extra else name, auto_toolbar=not extra,
                        checkable=action.checkable, **action.opts)
        if extra:
            self.extras.add_action(action_name, self.get_action(button_name), pinned=action.pinned)
        if action.checkable:
            self.connect_action(button_name, lambda *_, name=name, action_name=action_name, button_name=button_name:
                                self._run_action(name, action_name, self.get_action(button_name).isChecked()))
        else:
            self.connect_action(button_name, lambda *_, name=name, action_name=action_name:
                                self._run_action(name, action_name))

    def _add_merged_action(self, quantity: Quantity) -> None:
        """A binary control (``merge_into``) as a checkable action in this row, e.g. an axis's enable
        button, right next to its move controls instead of in a row of its own."""
        label = _caption(quantity)
        self.add_action(f'{quantity.name}_merged', label, '', f'Toggle {label.lower()}', checkable=True,
                        icon_checked_color=ThemeColor.GREEN, auto_toolbar=False)
        name = quantity.name
        # not its bare name: a declared action may have the same one
        self.extras.add_action(f'{name}_merged', self.get_action(f'{name}_merged'))
        self.connect_action(f'{name}_merged', lambda *_, name=name: self._write(
            name, self._quantity(name).values[1] if self.get_action(f'{name}_merged').isChecked()
            else self._quantity(name).values[0]))
        action = self.get_action(f'{name}_merged')
        self.sync_for(name).bind(
            action, setter=lambda v, name=name: action.setChecked(self._quantity(name).values.index(v) == 1),
            mode=SyncMode.FROM_SYNC, init_from=None)

    def _add_show_graph_action(self, channel: str) -> None:
        self.add_action(f'{channel}_show_graph', 'Show Graph', 'bid_landscape', SHOW_GRAPH_TIP,
                        checkable=True, icon_checked='bid_landscape', icon_checked_color=ThemeColor.GREEN,
                        toolbar=self.name)
        self.connect_action(f'{channel}_show_graph', lambda *_, channel=channel: self.show_graph_toggled.emit(
            channel, self.get_action(f'{channel}_show_graph').isChecked()))

    def set_graph_checked(self, channel: str, checked: bool) -> None:
        """The host showed or closed *channel*'s view itself: the Show Graph button follows, unfired."""
        if self.has_action(f'{channel}_show_graph'):
            self.get_action(f'{channel}_show_graph').setChecked(checked)  # not triggered: nothing is sent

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
        set_column_width(widget, VALUE_WIDTH, NARROW_WIDTH)
        self._columns['setpoint'] = widget
        if kind == 'toggle':
            widget.setCheckable(True)
            widget.setText(str(quantity.values[0]))
        self._domain_widgets[quantity.name] = (widget, kind)  # refreshed on quantity_updated
        self._apply_limits(quantity.name)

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

    def _on_quantity_updated(self, name: str) -> None:
        """The controller's quantity *name* got a new range or unit (its backing setting changed, see
        ``Controller.quantity_updated``) or new bounds: its widgets follow it"""
        if name in self.channels:
            self._apply_limits(name)

    def _limits(self, name: str):
        """What the control *name* may be set to, from its controller (declared range narrowed by the user's bounds)"""
        return self.controller.limits(name)

    def _apply_limits(self, name: str) -> None:
        """Show on *name*'s widget what it may be set to: the spinbox's range and unit, the selector's values with the
        forbidden ones greyed out, on a toggle's tooltip the value its bounds allow"""
        if name not in self._domain_widgets:
            return
        quantity = self._quantity(name)
        widget, kind = self._domain_widgets[name]
        limits = self._limits(name)
        with QSignalBlocker(widget):
            if kind == 'selector':
                current = widget.currentText()
                items = [str(v) for v in quantity.values]
                if [widget.itemText(i) for i in range(widget.count())] != items:
                    widget.clear()
                    widget.addItems(items)
                    if current in items:
                        widget.setCurrentText(current)
                allowed = {str(v) for v in limits}
                model = widget.model()
                for index, item in enumerate(items):
                    model.item(index).setEnabled(item in allowed)
            elif kind == 'toggle':  # a click on a forbidden value is refused like any write: the row says why
                widget.setToolTip('' if len(limits) == len(quantity.values) else
                                  f'Bounds allow only: {", ".join(str(v) for v in limits) or "none"}')
            else:
                lo, hi = limits
                widget.setRange(-1e12 if lo is None else lo, 1e12 if hi is None else hi)
                if quantity.units or widget.suffix():  # a custom widget_class without a unit is left alone
                    widget.setSuffix(f' {quantity.units}' if quantity.units else '')

    def _add_slider(self, quantity: Quantity) -> None:
        """A slider over the declared range. It writes when released, or at once for keyboard and wheel steps."""
        slider = QtWidgets.QSlider(Qt.Orientation.Horizontal)
        slider.setRange(0, SLIDER_STEPS)
        slider.setFixedWidth(SLIDER_WIDTH)
        set_column_width(slider, SLIDER_WIDTH, NARROW_WIDTH)
        self._columns['slider'] = slider
        slider.sliderReleased.connect(lambda: self._write(quantity.name, self._slider_value(quantity.name)))
        slider.valueChanged.connect(lambda _: None if slider.isSliderDown() else
                                    self._write(quantity.name, self._slider_value(quantity.name)))
        self.sliders[quantity.name] = slider
        self.add_widget(f'{quantity.name}_slider', slider, toolbar=self.name)

        def set_slider(value, slider=slider, quantity=quantity):
            lo, hi = self._slider_range(quantity.name)
            # hi == lo is a degenerate (but not rejected) range - nothing to position the slider
            # along, so it just stays put instead of dividing by zero.
            slider.setValue(0 if hi == lo else round((value - lo) / (hi - lo) * SLIDER_STEPS))
        self.sync_for(quantity.name).bind(slider, setter=set_slider, mode=SyncMode.FROM_SYNC, init_from=None)

    def _slider_range(self, name: str) -> tuple[float, float]:
        """The slider's span: what the control may be set to, 0 to 1 standing in for an open end"""
        lo, hi = self._limits(name)
        declared_lo, declared_hi = _range_of(self._quantity(name))
        return declared_lo if lo is None else lo, declared_hi if hi is None else hi

    def _slider_value(self, name: str) -> float:
        lo, hi = self._slider_range(name)
        return lo + (hi - lo) * self.sliders[name].value() / SLIDER_STEPS

    def sync_for(self, name: str) -> ValueSync:
        """The :class:`ValueSync` every widget showing *name* is bound to (FROM_SYNC), created on
        first use. Setting its ``.value`` fans out to all of them; see pymodaq_gui.utils.widget_sync."""
        if name not in self._syncs:
            self._syncs[name] = ValueSync()
        return self._syncs[name]

    # ── Requests to the device ───────────────────────────────────────────────

    def _refused(self, name: str, exc: Exception) -> None:
        """Another owner (an extension's run) drives *name*, or the value is out of its bounds: show it the way a
        rejected write is shown."""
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

    def set_settings_checked(self, checked: bool) -> None:
        """Its gear, when the host shows or hides the quantity's settings some other way"""
        self.get_action(f'{self.name}_settings').setChecked(checked)  # not triggered: nothing is sent

    @property
    def grab_period_ms(self) -> float:
        """The wait from the end of a reading to the next while grabbed (see :meth:`set_grab_period`)"""
        return self._grab_period_ms

    def set_grab_period(self, period_ms: float) -> None:
        """The wait from the end of a reading to the next while grabbed: a running grab goes on with it"""
        if period_ms == self._grab_period_ms:
            return
        self._grab_period_ms = period_ms
        for name in list(self.grabbing):
            if not self.controller.connected:
                continue  # restarted with it when the device opens
            try:
                self.controller.stop_poll(name)
            except OwnershipError:
                continue  # another owner drives it: its period is that owner's
            self._start_grab(name)

    def uncheck_grabs(self) -> None:
        """Before the device closes: every Grab button unchecked (closing releases every poll anyway)."""
        for name in list(self.grabbing):
            self.get_action(f'{name}_grab').setChecked(False)

    def _set_grab_checked(self, name: str, checked: bool) -> None:
        if self.has_action(f'{name}_grab'):
            self.get_action(f'{name}_grab').setChecked(checked)  # not triggered: nothing is sent

    def _write(self, name: str, value: object) -> None:
        # A widget can still emit after the device is released, or once it is closed: a value box loses the
        # focus when the closed row is disabled, and commits its edit. Nothing to send then.
        if self._attached and self.controller.connected:
            try:
                self.controller.write(name, value)
            except (OwnershipError, OutOfBounds) as exc:
                self.pending.discard(name)
                confirmed = self.controller.last_value(name)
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
                self.controller.read(name, lambda data: None)  # its answer comes back as new_reading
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
        self._enable(connected)
        self._refresh_name_color()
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
            live = {q.name: q for q in self.controller.quantities}  # one removed: the row is about to go
            for name in self.channels:
                quantity = live.get(name)
                if quantity is not None and quantity.access is Access.CONTROL:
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
            text, tip = self._display_text(name, data)
            display = self.displays[name]
            display.setText(text)
            display.setToolTip(tip)
            self._last_value = text
            if self.has_action(f'{name}_show_graph'):
                self.get_action(f'{name}_show_graph').setToolTip(
                    f'{SHOW_GRAPH_TIP}\nLast value: {tip}' if tip else SHOW_GRAPH_TIP)
            self._show_state()

    def _show_state(self) -> None:
        """Among modules, the row of a discrete measurement says its last value after its name"""
        values = self._quantity(self.name).values if self.access is Access.MEASUREMENT else []
        if self._module_look and values:
            self.caption_label.set_state(self._last_value or '-', [str(value) for value in values])
        else:
            self.caption_label.set_state(None)

    def _display_text(self, name: str, data: object) -> tuple[str, str]:
        """What the display shows of a reading, and its tooltip: a single value, with its units; nothing for an array
        or a reading of several channels (as a DAQ_Viewer's toolbar shows nothing: the view shows them), their shape
        in the tooltip only."""
        units = self._quantity(name).units
        if isinstance(data, DataWithAxes) and len(data.data) > 1:
            arrays = [np.asarray(array) for array in data.data]
            labels = f" ({', '.join(data.labels)})" if len(data.labels) == len(arrays) else ''
            return '', f'{len(arrays)} channels{labels}, each {_shape_text(arrays[0])}'
        if isinstance(data, DataWithAxes):
            data = data.data[0]
        values = np.asarray(data)
        if values.size != 1:
            return '', _shape_text(values)
        text = _format(values)
        text = f'{text} {units}' if units else text
        return text, text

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
        action = self._quantity(name).actions.get(action_name)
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
        be known from here at all - nothing above the device thread can read the plugin directly
        (see ``devices/README.md``, Part 2) - so its widget just keeps its construction default.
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
