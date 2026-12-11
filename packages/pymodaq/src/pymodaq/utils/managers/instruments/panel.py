"""The Instruments panel: a :class:`ParameterManager` showing one :class:`~.model.InstrumentsModel`.

Each instrument is a group, collapsed until opened. Its title line holds the buttons of a device's
:class:`~pymodaq.control_modules.devices.gui.hardware_widgets.InstrumentBar` and its status (see :mod:`.panel_items`):

- **Ini.** opens and closes the instrument;
- **Settings** shows its settings in the Dashboard's Settings dock while checked;
- its status LED (the :class:`~pymodaq_gui.utils.status_palette.Status` names: off, idle, running, error).

Under it, a device's **Placement** and its rows, one per toolbar, each with a show action checked while its toolbar
is shown, its readback and the controls merged into it under it; or a legacy controller's modules, each with its
status LED. **Open all** / **Close all** open or close every instrument.

Two views of the same model: **by device**, and **by role** (Controls / Measurements, the extensions' actuators
and detectors, each row named with its instrument). Showing a row in one shows it in the other: the views only
read the model and ask it for changes, and are rebuilt from it when switched. The search box (Ctrl+F) filters the
tree. Right-click a device row to place it with its role or in its device's own dock, or a device's Placement to
place all its rows at once. Only launching is owned - moving a control, acquiring a measurement - never
showing readings: while an extension launches a quantity of a row, its title names the owner and the row's menu
offers **Take over** for that quantity. Once confirmed, the owner loses it (PyMoDAQ's extensions stop their run)
and the row's own toolbar can launch it again.
"""
from __future__ import annotations

from qtpy import QtCore, QtGui, QtWidgets

from pymodaq_gui.managers.parameter_manager import ParameterManager
from pymodaq_gui.parameter import Parameter
from pymodaq_gui.utils.status_palette import Status
from pymodaq_gui.utils.styling import create_icon
from pymodaq_utils.enums import StrEnum

from pymodaq.control_modules.enums import ActionIconNames
from pymodaq.control_modules.devices.gui.hardware_widgets import _colors as theme_colors  # as HardwareModule does
from pymodaq.utils.managers.instruments.model import (
    DeviceInstrument, Instrument, InstrumentsModel, Item, Placement, Role, quantity_key)
from pymodaq.utils.managers.instruments.panel_items import INSTRUMENT_TYPE, SHOW_TOGGLE_TYPE, InstrumentParameter

__all__ = ['InstrumentsPanel', 'ViewMode']

ROLE_TITLES = {Role.CONTROL: 'Controls', Role.MEASUREMENT: 'Measurements'}
STATUSES = [Status.OFF, Status.IDLE, Status.RUNNING, Status.ERROR]
PLACEMENT_MENU = {str(Placement.COMMON): 'Place with its role (common docks)',
                  str(Placement.DEVICE): "Place in the device's own dock"}
PLACEMENT_TEXTS = {Placement.COMMON: 'with its role', Placement.DEVICE: 'own dock'}
TAKE_OVER = 'take_over:'  # + a quantity's name: the context-menu entry taking its launching over


class ViewMode(StrEnum):
    BY_DEVICE = 'by device'
    BY_ROLE = 'by role'


def _what_is_launched(label: str, role: Role) -> str:
    """What owning a quantity reserves: moving a control, acquiring a measurement"""
    return label if role == Role.CONTROL else f"{label}'s acquisition"


def _ask_take_over(label: str, role: Role, owner: str) -> bool:
    """Ask before taking a quantity over: its owner loses it, its run stops"""
    launched = _what_is_launched(label, role)
    verb = 'moved' if role == Role.CONTROL else 'launched'
    answer = QtWidgets.QMessageBox.question(
        None, 'Take over',
        f'{launched} is {verb} by {owner}. Taking it over stops what {owner} is running with it '
        f'(its readings stay shown either way). Take it over?')
    return answer == QtWidgets.QMessageBox.StandardButton.Yes


def _ask_remove(title: str) -> bool:
    """Ask before removing a device from the Dashboard"""
    answer = QtWidgets.QMessageBox.question(
        None, 'Remove', f'Remove {title} from the Dashboard? It is closed, and its rows and viewers go.')
    return answer == QtWidgets.QMessageBox.StandardButton.Yes


def _tell(text: str) -> None:
    QtWidgets.QMessageBox.information(None, 'Instruments', text)


def _owned(title: str, owner: str | None) -> str:
    """A row's title, naming who drives it while someone does"""
    return f'{title} (driven by {owner})' if owner else title


class InstrumentsPanel(ParameterManager):
    """The Instruments panel, showing *model*; :attr:`widget` is the panel to place

    Parameters
    ----------
    model : InstrumentsModel
        The instruments shown, and the single source of the ticks and placements.
    """

    settings_name = 'instruments'

    def __init__(self, model: InstrumentsModel) -> None:
        self.model = model
        self._view = ViewMode.BY_DEVICE
        self._updating = False
        self._items: dict[str, Parameter] = {}  # an item's parameter, by key
        self._instruments: dict[Instrument, Parameter] = {}  # an instrument's group (by device only)
        self._expanded: set[str] = set()  # the groups left open, by title, kept across rebuilds
        self._following: list = []  # (model signal, slot): disconnected when the widget is destroyed
        self.confirm_take_over = _ask_take_over  # callable(label, role, owner) -> bool, replaceable (tests)
        self.confirm_remove = _ask_remove  # callable(title) -> bool, replaceable (tests)
        self.tell = _tell  # callable(text), replaceable (tests)
        super().__init__(action_list=('search',))

        self.toolbar = QtWidgets.QToolBar('Instruments')
        group = QtGui.QActionGroup(self.toolbar)
        self.by_device_action = self.toolbar.addAction('By device')
        self.by_role_action = self.toolbar.addAction('By role')
        for action in (self.by_device_action, self.by_role_action):
            action.setCheckable(True)
            group.addAction(action)
        self.by_device_action.setChecked(True)
        self.toolbar.addSeparator()
        colors = theme_colors()  # Ini.'s colours: green open, red closed
        self.init_all_action = self.toolbar.addAction(create_icon(ActionIconNames.INI, colors.green), 'Open all')
        self.init_all_action.setToolTip('Open every instrument')
        self.close_all_action = self.toolbar.addAction(create_icon(ActionIconNames.INI, colors.red), 'Close all')
        self.close_all_action.setToolTip('Close every instrument')
        self.toolbar.setToolButtonStyle(QtCore.Qt.ToolButtonStyle.ToolButtonTextBesideIcon)

        self.widget = QtWidgets.QWidget()
        layout = QtWidgets.QVBoxLayout(self.widget)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.toolbar)
        layout.addWidget(self.settings_tree)

        self.by_device_action.triggered.connect(lambda: self.set_view(ViewMode.BY_DEVICE))
        self.by_role_action.triggered.connect(lambda: self.set_view(ViewMode.BY_ROLE))
        self.init_all_action.triggered.connect(model.init_all)
        self.close_all_action.triggered.connect(model.close_all)

        self._following = [(model.instrument_added, self._on_instrument_added),
                           (model.instrument_removed, self._rebuild),
                           (model.instrument_changed, self._update_instrument),
                           (model.item_changed, self._update_item),
                           (model.in_use_changed, self._update_tick),
                           (model.placement_changed, self._update_placements)]
        for signal, slot in self._following:
            signal.connect(slot)
        for instrument in model.instruments:
            self._follow_settings(instrument)
        self._rebuild()

    def stop_following(self, *_args) -> None:
        """Stop showing the model's changes: call it before the panel's widget goes, its tree items die with it"""
        for signal, slot in self._following:
            try:
                signal.disconnect(slot)
            except (TypeError, RuntimeError):
                pass
        self._following = []
        # and empty the tree while its widget is still there: each item is removed with its parameter, none is
        # left for the garbage collector to free after the widget (PySide6 then aborts)
        self._quietly(self.settings.clearChildren)
        self._items.clear()
        self._instruments.clear()

    # ── Views ────────────────────────────────────────────────────────────────

    @property
    def view_mode(self) -> ViewMode:
        return self._view

    def set_view(self, mode: ViewMode | str) -> None:
        self._view = ViewMode(mode)
        (self.by_device_action if self._view == ViewMode.BY_DEVICE else self.by_role_action).setChecked(True)
        self._rebuild()

    def item_param(self, key: str) -> Parameter:
        """The parameter of the item *key* in the current view"""
        return self._items[key]

    def instrument_param(self, instrument: Instrument) -> Parameter:
        """The group of *instrument* (by device)"""
        return self._instruments[instrument]

    # ── Building ─────────────────────────────────────────────────────────────

    def _on_instrument_added(self, instrument: Instrument) -> None:
        self._follow_settings(instrument)
        self._rebuild()

    def _follow_settings(self, instrument: Instrument) -> None:
        slot = lambda shown, instrument=instrument: self._update_settings_shown(instrument, shown)  # noqa: E731
        instrument.settings_shown_changed.connect(slot)
        self._following.append((instrument.settings_shown_changed, slot))

    def _rebuild(self, *_args) -> None:
        self._remember_expanded()
        self._items.clear()
        self._instruments.clear()
        if self._view == ViewMode.BY_DEVICE:
            children = [self._instrument_group(index, instrument)
                        for index, instrument in enumerate(self.model.instruments)]
        else:
            children = [self._role_group(role) for role in ROLE_TITLES]
        self._updating = True
        try:
            # the root stays: its children are replaced, so the tree removes each item as its parameter goes
            with self.tree_batch_update():
                self.settings.clearChildren()
                self.settings.addChildren(children)
            self._index_params(self.settings)
        finally:
            self._updating = False
        if self._current_filter_text:
            self._apply_filter(self._current_filter_text)

    def _remember_expanded(self) -> None:
        if self._settings is None:
            return
        for group in self._settings.children():
            if group.opts.get('expanded', False):
                self._expanded.add(group.title())
            else:
                self._expanded.discard(group.title())

    def _index_params(self, param: Parameter) -> None:
        """Find each item's and instrument's parameter back from what their options hold"""
        for child in param.children():
            if 'item_key' in child.opts:
                self._items[child.opts['item_key']] = child
            if 'instrument_index' in child.opts:
                self._instruments[self.model.instruments[child.opts['instrument_index']]] = child
                child.sig_ini_requested.connect(self._on_ini_requested)
                child.sig_settings_requested.connect(self._on_settings_requested)
                child.sig_remove_requested.connect(self._on_remove_requested)
            self._index_params(child)

    def _instrument_group(self, index: int, instrument: Instrument) -> dict:
        children = []
        if isinstance(instrument, DeviceInstrument):
            children.append({'title': 'Placement', 'name': 'placement', 'type': 'str', 'readonly': True,
                             'value': self._placement_text(instrument), 'context': PLACEMENT_MENU,
                             'tip': 'Where its rows are shown; right-click to place all of them'})
            children += [self._row_param(instrument, head, with_device=False) for head in instrument.row_heads]
        else:
            children += [self._module_param(item) for item in instrument.items]
        return {'title': instrument.title, 'name': f'instrument{index}', 'type': INSTRUMENT_TYPE,
                'initialized': instrument.initialized, 'settings_shown': instrument.settings_shown,
                'status': instrument.status, 'limits': STATUSES,
                'removable': isinstance(instrument, DeviceInstrument),
                'expanded': instrument.title in self._expanded, 'instrument_index': index, 'children': children}

    def _role_group(self, role: Role) -> dict:
        children = []
        for instrument in self.model.instruments:
            if isinstance(instrument, DeviceInstrument):
                children += [self._row_param(instrument, head, with_device=True) for head in instrument.row_heads
                             if instrument.item(quantity_key(instrument.title, head)).role == role]
            else:
                children += [self._module_param(item) for item in instrument.items if item.role == role]
        title = ROLE_TITLES[role]
        return {'title': title, 'name': str(role), 'type': 'group', 'expanded': title in self._expanded,
                'children': children}

    def _row_param(self, instrument: DeviceInstrument, head: str, with_device: bool) -> dict:
        """A device's row: its show action, checked while its toolbar is shown, and what else it shows under it"""
        item = instrument.item(quantity_key(instrument.title, head))
        title = f'{instrument.title}/{item.label}' if with_device else item.label
        others = [instrument.item(quantity_key(instrument.title, name)) for name in instrument.channels(head)[1:]]
        return {'title': _owned(title, item.owner), 'name': self._param_name(item), 'type': SHOW_TOGGLE_TYPE,
                'value': self.model.is_in_use(item.key), 'item_key': item.key, 'plain_title': title,
                'context': self._row_menu(instrument, head),
                'tip': f'{item.key}: show its toolbar; right-click to place it',
                'expanded': False,
                'children': [{'title': _owned(other.label, other.owner), 'name': self._param_name(other),
                              'type': 'str', 'value': 'in this row', 'readonly': True, 'item_key': other.key,
                              'plain_title': other.label} for other in others]}

    def _module_param(self, item: Item) -> dict:
        """A legacy module: its status LED"""
        return {'title': item.label, 'name': self._param_name(item), 'type': 'led', 'limits': STATUSES,
                'value': item.status, 'readonly': True, 'item_key': item.key, 'plain_title': item.label}

    @staticmethod
    def _row_menu(instrument: DeviceInstrument, head: str) -> dict:
        """A row's context menu: its placements, and a Take over for each of its quantities someone launches"""
        menu = dict(PLACEMENT_MENU)
        for name, owner in instrument.claimed(head).items():
            item = instrument.item(quantity_key(instrument.title, name))
            menu[TAKE_OVER + name] = f'Take over {_what_is_launched(item.label, item.role)} from {owner}'
        return menu

    @staticmethod
    def _param_name(item: Item) -> str:
        return item.key.replace('/', '__')  # the key itself is in the options: the name only has to be unique

    def _placement_text(self, device: DeviceInstrument) -> str:
        placements = {self.model.placement(quantity_key(device.title, head)) for head in device.row_heads}
        return PLACEMENT_TEXTS[placements.pop()] if len(placements) == 1 else 'mixed'

    # ── Following the model ──────────────────────────────────────────────────

    def _quietly(self, change) -> None:
        """Apply a change coming from the model: not sent back to it"""
        self._updating = True
        try:
            change()
        finally:
            self._updating = False

    def _update_instrument(self, instrument: Instrument) -> None:
        group = self._instruments.get(instrument)
        if group is not None:
            group.setOpts(status=instrument.status, initialized=instrument.initialized)

    def _update_item(self, item: Item) -> None:
        param = self._items.get(item.key)
        if param is None:
            return
        if param.type() == 'led':
            self._quietly(lambda: param.setValue(item.status))
        else:
            self._quietly(lambda: param.setOpts(title=_owned(param.opts['plain_title'], item.owner)))
        if isinstance(item.instrument, DeviceInstrument):  # its row's menu offers Take over while it is driven
            row = self._items.get(item.instrument.row_key(item.name))
            if row is not None:
                row.setOpts(context=self._row_menu(item.instrument, item.instrument.row_of(item.name)))

    def _update_tick(self, key: str, used: bool) -> None:
        param = self._items.get(key)
        if param is not None and param.value() != used:
            self._quietly(lambda: param.setValue(used))

    def _update_settings_shown(self, instrument: Instrument, shown: bool) -> None:
        group = self._instruments.get(instrument)
        if group is not None:
            group.setOpts(settings_shown=shown)

    def _update_placements(self, *_args) -> None:
        for instrument, group in self._instruments.items():
            if isinstance(instrument, DeviceInstrument):
                text = self._placement_text(instrument)
                self._quietly(lambda group=group, text=text: group.child('placement').setValue(text))

    # ── From the tree ────────────────────────────────────────────────────────

    def _instrument_of(self, group: Parameter) -> Instrument | None:
        """The instrument whose group is *group*"""
        return next((instrument for instrument, param in self._instruments.items() if param is group), None)

    def value_changed(self, param: Parameter) -> None:
        if self._updating:
            return
        key = param.opts.get('item_key')
        if key is not None and param.type() == SHOW_TOGGLE_TYPE:
            self.model.set_in_use(key, param.value())

    def _on_ini_requested(self, group: InstrumentParameter, opened: bool) -> None:
        instrument = self._instrument_of(group)
        if instrument is not None:
            instrument.initialize(opened)

    def _on_settings_requested(self, group: InstrumentParameter, shown: bool) -> None:
        instrument = self._instrument_of(group)
        if instrument is not None:
            instrument.show_settings(shown)

    def _on_remove_requested(self, group: InstrumentParameter) -> None:
        """Remove a device, once confirmed. Not while something launches one of its quantities: it would be pulled
        from under that run (a scan...); Take over is there to stop it first"""
        device = self._instrument_of(group)
        if not isinstance(device, DeviceInstrument):
            return
        for head in device.row_heads:
            for name, owner in device.claimed(head).items():
                item = device.item(quantity_key(device.title, name))
                label = _what_is_launched(item.label, item.role)
                self.tell(f'{device.title} is not removed: {owner} launches {label}. '
                          f'Stop it, or take {item.label} over, first.')
                return
        if self.confirm_remove(device.title):
            self.model.request_remove(device)

    def menu_changed(self, param: Parameter, data: str) -> None:
        """From the context menu of a device's row (a placement, or Take over), or of its Placement (all its rows)"""
        key = param.opts.get('item_key')
        if key is not None:
            item = self.model.item(key)
            if not isinstance(item.instrument, DeviceInstrument):
                return
            if data.startswith(TAKE_OVER):
                self._take_over(item.instrument, data[len(TAKE_OVER):])
            else:
                self.model.set_placement(item.instrument.row_key(item.name), data)
        elif param.name() == 'placement':
            device = self._instrument_of(param.parent())
            if isinstance(device, DeviceInstrument):
                self.model.set_device_placement(device, data)

    def _take_over(self, device: DeviceInstrument, name: str) -> None:
        owner = device.controller.owner_of(name)
        item = device.item(quantity_key(device.title, name))
        if owner is not None and self.confirm_take_over(item.label, item.role, owner):
            device.take_over(name)
