"""The Instruments panel: a :class:`ParameterManager` showing one :class:`~.model.InstrumentsModel`.

Each instrument is a group, collapsed until opened. Its title line holds the buttons of a device's
:class:`~pymodaq.control_modules.devices.gui.instrument_bar.InstrumentBar` and its status (see :mod:`.panel_items`):

- **Ini.** opens and closes the instrument;
- **Settings** shows its settings in the Dashboard's Settings dock while checked;
- its status LED (the :class:`~pymodaq_gui.utils.status_palette.Status` names: off, idle, running, error);
- a device's **Own dock**: its rows in its own dock while checked, with the actuators and detectors otherwise;
- a device's **Remove**.

Under it, a device's **Details**, what its experiment says of it: its controller ID, whether it opens at load, and
its **connection settings** (see :mod:`~pymodaq.control_modules.devices.connection`), editable while it is closed and
read-only while it is open, since they apply at opening; an edit is the device's settings', written back to the
experiment by the Dashboard. Then its rows, one per toolbar, each with a show action checked while its toolbar is
shown, and under it its readback and the controls merged into it, each with a show action too: whether the toolbar
holds it. Or a legacy controller's Details (what its experiment says of each module, read-only) and its modules, each
with its status LED. The columns **Type**, **Values** and **Unit** say what each quantity is (:data:`COLUMNS`); a
right-click on the header shows or hides them, for every experiment (kept in the preferences). **Open all** /
**Close all** open or close every instrument; **Add…** asks the host to add one (see :attr:`InstrumentsPanel.on_add`),
and so does a right-click on empty space. A right-click on an instrument's title line offers Add…, a legacy Master's
**Add Slave of**, Open or Close, and Remove. The tree only reads the model and asks it for changes. The search box
(Ctrl+F) filters it. Only launching is owned - moving a control, acquiring a measurement - never
showing readings: while an extension launches a quantity of a row, its title names the owner and the row's menu
offers **Take over** for that quantity. Once confirmed, the owner loses it (PyMoDAQ's extensions stop their run)
and the row's own toolbar can launch it again.
"""
from __future__ import annotations

from functools import partial
from typing import Callable

from qtpy import QtCore, QtGui, QtWidgets

from pymodaq_gui.managers.parameter_manager import ParameterManager
from pymodaq_gui.parameter import Parameter
from pymodaq_gui.qt_utils import follow_toolbar_style
from pymodaq_gui.utils.status_palette import Status
from pymodaq_gui.utils.styling import ThemeColor, create_color, create_icon
from pymodaq_utils.config import GlobalConfig

from pymodaq.control_modules.enums import ActionIconNames
from pymodaq.utils.managers.instruments.model import (
    Detail, Instrument, InstrumentsModel, Item, Placement, Role, quantity_key)
from pymodaq.utils.managers.instruments.panel_items import (
    INSTRUMENT_TYPE, SHOW_TOGGLE_TYPE, STATUS_LED_TYPE, InstrumentParameter)

__all__ = ['InstrumentsPanel']

STATUSES = [Status.OFF, Status.IDLE, Status.RUNNING, Status.ERROR]
TAKE_OVER = 'take_over:'  # + a quantity's name: the context-menu entry taking its launching over
DETAILS = 'details'
ROW_NAME = 'row_name'  # a device row's Name line
COLUMNS = {'Type': 2, 'Values': 3, 'Unit': 4}  # after the tree's own Parameter and Value: what a quantity is
HIDDEN_COLUMNS = ('pymodaq', 'experiment_dock', 'hidden_columns')  # in the preferences
LONGEST_TEXT = 28  # shown in a column; its tooltip has it whole (a long list of allowed values)
KIND_COLORS = {'control': ThemeColor.MAGENTA, 'actuator': ThemeColor.MAGENTA}  # as the rows' names; blue otherwise

config = GlobalConfig()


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


def _ask_remove(title: str, along: list[str]) -> bool:
    """Ask before removing an instrument from the Dashboard, naming what goes with it (a Master's Slaves)"""
    what = f'{title} and {", ".join(along)}' if along else title
    shared = ' They share its controller.' if along else ''
    answer = QtWidgets.QMessageBox.question(
        None, 'Remove', f'Remove {what} from the Dashboard? It is closed, and its rows and viewers go.{shared}')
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
        self._updating = False
        self._items: dict[str, Parameter] = {}  # an item's parameter, by key
        self._names: dict[str, Parameter] = {}  # a device row's Name line, by row key
        self._instruments: dict[Instrument, Parameter] = {}  # an instrument's group
        self._expanded: set[str] = set()  # the groups left open, by title, kept across rebuilds
        self._following: list = []  # (model signal, slot): disconnected when the widget is destroyed
        self.confirm_take_over = _ask_take_over  # callable(label, role, owner) -> bool, replaceable (tests)
        self.confirm_remove = _ask_remove  # callable(title, along) -> bool, replaceable (tests)
        self.tell = _tell  # callable(text), replaceable (tests)
        # callable(title of a Master or None): the host asks what to add, a Slave of that Master if given
        self.on_add: Callable[[str | None], None] | None = None
        super().__init__(action_list=('search',))
        self._context_filter = _ContextMenuFilter(self)

        self.toolbar = QtWidgets.QToolBar('Instruments')
        self.init_all_action = self.toolbar.addAction(create_icon(ActionIconNames.INI, ThemeColor.GREEN), 'Open all')
        self.init_all_action.setToolTip('Open every instrument')
        self.close_all_action = self.toolbar.addAction(create_icon(ActionIconNames.INI, ThemeColor.RED), 'Close all')
        self.close_all_action.setToolTip('Close every instrument')
        self.add_action = self.toolbar.addAction(create_icon('add'), 'Add…')
        self.add_action.setToolTip('Add a device, an actuator or a detector to the experiment')
        follow_toolbar_style(self.toolbar)

        self.widget = QtWidgets.QWidget()
        layout = QtWidgets.QVBoxLayout(self.widget)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.toolbar)
        layout.addWidget(self.settings_tree)

        self.init_all_action.triggered.connect(model.init_all)
        self.close_all_action.triggered.connect(model.close_all)
        self.add_action.triggered.connect(lambda: self._add(None))
        self.tree.viewport().installEventFilter(self._context_filter)
        self.tree.setColumnCount(2 + len(COLUMNS))
        self.tree.setHeaderLabels(['Parameter', 'Value', *COLUMNS])
        header = self.tree.header()
        header.setToolTip('Right-click to choose the columns')
        # as wide as what they hold: a narrow dock scrolls, no name nor button is squeezed
        for column in range(self.tree.columnCount()):
            header.setSectionResizeMode(column, QtWidgets.QHeaderView.ResizeMode.ResizeToContents)
        header.setContextMenuPolicy(QtCore.Qt.ContextMenuPolicy.CustomContextMenu)
        header.customContextMenuRequested.connect(self._on_header_menu_requested)
        for name in config.get(HIDDEN_COLUMNS, []):  # not in the preferences of an older version
            if name in COLUMNS:
                self.tree.setColumnHidden(COLUMNS[name], True)

        self._following = [(model.instrument_added, self._on_instrument_added),
                           (model.instrument_removed, self._rebuild),
                           (model.instrument_changed, self._update_instrument),
                           (model.item_changed, self._update_item),
                           (model.in_use_changed, self._update_tick),
                           (model.part_shown_changed, self._update_tick),
                           (model.placement_changed, self._update_placements),
                           (model.row_name_changed, self._update_row_name),
                           (model.quantities_changed, self._rebuild)]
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
        self._names.clear()
        self._instruments.clear()

    # ── Finding ──────────────────────────────────────────────────────────────

    def item_param(self, key: str) -> Parameter:
        """The parameter of the item *key*"""
        return self._items[key]

    def instrument_param(self, instrument: Instrument) -> Parameter:
        """The group of *instrument*"""
        return self._instruments[instrument]

    def reveal(self, key: str) -> None:
        """Show the item *key*: its instrument expanded, the item selected and scrolled to"""
        param = self.item_param(key)
        parent = param.parent()
        while parent is not None and parent is not self.settings:
            parent.setOpts(expanded=True)
            parent = parent.parent()
        for item in list(param.items):
            self.tree.setCurrentItem(item)
            self.tree.scrollToItem(item)

    # ── Building ─────────────────────────────────────────────────────────────

    def _on_instrument_added(self, instrument: Instrument) -> None:
        self._follow_settings(instrument)
        self._rebuild()

    def _follow_settings(self, instrument: Instrument) -> None:
        slot = lambda shown, instrument=instrument: self._update_settings_shown(instrument, shown)  # noqa: E731
        instrument.settings_shown_changed.connect(slot)
        self._following.append((instrument.settings_shown_changed, slot))
        details = lambda instrument=instrument: self._update_details(instrument)  # noqa: E731
        instrument.details_changed.connect(details)
        self._following.append((instrument.details_changed, details))

    def _rebuild(self, *_args) -> None:
        self._remember_expanded()
        self._items.clear()
        self._names.clear()
        self._instruments.clear()
        children = [self._instrument_group(index, instrument) for index, instrument in enumerate(self.model.instruments)]
        self._updating = True
        try:
            # the root stays: its children are replaced, so the tree removes each item as its parameter goes
            with self.tree_batch_update():
                self.settings.clearChildren()
                self.settings.addChildren(children)
            self._index_params(self.settings)
            for key in self._items:
                self._describe(self.model.item(key))
            for line in self.settings.items:  # the hidden root: no taller for the columns added
                for column in COLUMNS.values():
                    line.setSizeHint(column, QtCore.QSize(1, 1))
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
            if 'row_name_of' in child.opts:
                self._names[child.opts['row_name_of']] = child
            if 'instrument_index' in child.opts:
                self._instruments[self.model.instruments[child.opts['instrument_index']]] = child
                child.sig_ini_requested.connect(self._on_ini_requested)
                child.sig_settings_requested.connect(self._on_settings_requested)
                child.sig_own_dock_requested.connect(self._on_own_dock_requested)
                child.sig_remove_requested.connect(self._on_remove_requested)
            self._index_params(child)

    def _instrument_group(self, index: int, instrument: Instrument) -> dict:
        """An instrument's group: its Details, then its rows, then its items in no row (a legacy controller's
        modules), each with its status LED"""
        details = instrument.details()
        children = ([self._details(instrument, details)] if details else []) + \
            [self._row_param(instrument, head) for head in instrument.row_heads] + \
            [self._module_param(item) for item in instrument.items if not instrument.in_a_row(item.name)]
        return {'title': instrument.title, 'name': f'instrument{index}', 'type': INSTRUMENT_TYPE,
                'initialized': instrument.initialized, 'settings_shown': instrument.settings_shown,
                'status': instrument.status, 'limits': STATUSES,
                'own_dock': instrument.has_own_dock and self.model.device_placement(instrument) == Placement.DEVICE,
                'removable': instrument.removable, 'has_own_dock': instrument.has_own_dock,
                'expanded': instrument.title in self._expanded, 'instrument_index': index, 'children': children}

    @staticmethod
    def _detail_param(detail: Detail, initialized: bool) -> dict:
        return {**detail.options, 'name': detail.name, 'title': detail.title, 'type': detail.type,
                'value': detail.value, 'tip': detail.tip, 'detail_path': detail.path,
                'readonly': detail.readonly or (detail.readonly_while_open and initialized),
                'readonly_while_open': detail.readonly_while_open, 'fixed_readonly': detail.readonly}

    def _details(self, instrument: Instrument, details: list[Detail]) -> dict:
        """An instrument's Details, as it states them: under a sub-group per group when there are several (a legacy
        controller's modules)"""
        groups: dict[str, list[Detail]] = {}
        for detail in details:
            groups.setdefault(detail.group, []).append(detail)
        if len(groups) == 1:
            children = [self._detail_param(detail, instrument.initialized) for detail in details]
        else:
            children = [{'title': title, 'name': title, 'type': 'group',
                         'children': [self._detail_param(detail, instrument.initialized) for detail in shown]}
                        for title, shown in groups.items()]
        return {'title': 'Details', 'name': DETAILS, 'type': 'group', 'expanded': False, 'children': children,
                'tip': 'What its experiment says of it'}

    def _row_param(self, instrument: Instrument, head: str) -> dict:
        """A device's row: its show action, checked while its toolbar is shown, and what else it shows under it"""
        item = instrument.item(quantity_key(instrument.title, head))
        title = self._row_title(item)
        others = [instrument.item(quantity_key(instrument.title, name)) for name in instrument.channels(head)[1:]]
        return {'title': _owned(title, item.owner), 'name': self._param_name(item), 'type': SHOW_TOGGLE_TYPE,
                'value': self.model.is_in_use(item.key), 'item_key': item.key, 'plain_title': title,
                'context': self._row_menu(instrument, head),
                'tip': f'{item.key}: show its toolbar',
                'expanded': False,
                'children': [{'title': 'Name', 'name': ROW_NAME, 'type': 'str', 'value': self.model.row_name(item.key),
                              'row_name_of': item.key,
                              'tip': 'The name of the row, unique among all rows: empty for its default one'}] +
                            [{'title': _owned(other.label, other.owner), 'name': self._param_name(other),
                              'type': SHOW_TOGGLE_TYPE, 'value': self.model.is_part_shown(other.key), 'part': True,
                              'item_key': other.key, 'plain_title': other.label,
                              'tip': self._part_tip(other)} for other in others]}

    @staticmethod
    def _part_tip(item: Item) -> str:
        if item.instrument.describe(item.name).kind == 'readback':
            return f'{item.key}: show it in this toolbar, with its Read, Grab and Show Graph'
        return f'{item.key}: show it in this toolbar'

    def _row_title(self, item: Item) -> str:
        """A device row's line: its quantity, after the name given to the row if any"""
        given = self.model.given_row_name(item.key)
        return f'{given} ({item.label})' if given else item.label

    def _module_param(self, item: Item) -> dict:
        """A legacy module: its status LED"""
        return {'title': item.label, 'name': self._param_name(item), 'type': STATUS_LED_TYPE, 'limits': STATUSES,
                'value': item.status, 'readonly': True, 'item_key': item.key, 'plain_title': item.label}

    @staticmethod
    def _row_menu(instrument: Instrument, head: str) -> dict:
        """A row's context menu: a Take over for each of its quantities someone launches (none: no menu)"""
        menu = {}
        for name, owner in instrument.claimed(head).items():
            item = instrument.item(quantity_key(instrument.title, name))
            menu[TAKE_OVER + name] = f'Take over {_what_is_launched(item.label, item.role)} from {owner}'
        return menu

    @staticmethod
    def _param_name(item: Item) -> str:
        return item.key.replace('/', '__')  # the key itself is in the options: the name only has to be unique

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
        if group is None:
            return
        group.setOpts(status=instrument.status, initialized=instrument.initialized)
        self._update_details(instrument)  # a detail applied at opening is read-only while open

    @staticmethod
    def _detail_params(group: Parameter) -> dict[tuple, Parameter]:
        """The details shown in an instrument's *group*, by path"""
        if DETAILS not in [child.name() for child in group.children()]:
            return {}
        found = {}

        def collect(param: Parameter) -> None:
            for child in param.children():
                if 'detail_path' in child.opts:
                    found[tuple(child.opts['detail_path'])] = child
                collect(child)
        collect(group.child(DETAILS))
        return found

    def _update_details(self, instrument: Instrument) -> None:
        """What *instrument* states of its details now: shown in place, or the panel rebuilt when they are others"""
        group = self._instruments.get(instrument)
        if group is None:
            return
        shown = self._detail_params(group)
        details = instrument.details()
        if set(shown) != {detail.path for detail in details}:
            self._rebuild()
            return
        for detail in details:
            param = shown[detail.path]
            readonly = detail.readonly or (detail.readonly_while_open and instrument.initialized)
            if param.opts.get('readonly') != readonly:
                param.setOpts(readonly=readonly)
            if param.value() != detail.value:
                self._quietly(lambda param=param, value=detail.value: param.setValue(value))

    def _describe(self, item: Item) -> None:
        """Say what *item* is, in the columns of its line"""
        description = item.instrument.describe(item.name)
        color = create_color(KIND_COLORS.get(description.kind, ThemeColor.BLUE))
        texts = {'Type': description.kind, 'Values': description.values, 'Unit': description.units}
        for line in self._items[item.key].items:
            try:
                if line.treeWidget() is not self.tree:
                    continue
            except RuntimeError:  # a line of a former tree
                continue
            for name, column in COLUMNS.items():
                text = texts[name]
                line.setText(column, text if len(text) <= LONGEST_TEXT else f'{text[:LONGEST_TEXT - 1]}…')
                line.setToolTip(column, '\n'.join(text for text in (texts[name], description.docs) if text))
            line.setForeground(COLUMNS['Type'], QtGui.QBrush(color))

    def _on_header_menu_requested(self, pos: QtCore.QPoint) -> None:
        self.columns_menu().exec(self.tree.header().mapToGlobal(pos))

    def columns_menu(self) -> QtWidgets.QMenu:
        """The right-click menu of the header: the columns saying what a quantity is, each shown or hidden"""
        menu = QtWidgets.QMenu(self.tree)
        for name, column in COLUMNS.items():
            action = menu.addAction(name)
            action.setCheckable(True)
            action.setChecked(not self.tree.isColumnHidden(column))
            action.toggled.connect(partial(self.set_column_shown, name))
        return menu

    def set_column_shown(self, name: str, shown: bool) -> None:
        """Show or hide the column *name* (one of :data:`COLUMNS`), here and the next times"""
        self.tree.setColumnHidden(COLUMNS[name], not shown)
        config[HIDDEN_COLUMNS] = [other for other, column in COLUMNS.items() if self.tree.isColumnHidden(column)]
        config.save()

    def _update_item(self, item: Item) -> None:
        param = self._items.get(item.key)
        if param is None:
            return
        self._describe(item)  # its range or unit may have changed
        if param.type() == STATUS_LED_TYPE:
            self._quietly(lambda: param.setValue(item.status))
        else:
            self._quietly(lambda: param.setOpts(title=_owned(param.opts['plain_title'], item.owner)))
        if item.instrument.in_a_row(item.name):  # its row's menu offers Take over while it is driven
            row = self._items.get(item.instrument.row_key(item.name))
            if row is not None:
                row.setOpts(context=self._row_menu(item.instrument, item.instrument.row_of(item.name)))

    def _update_tick(self, key: str, used: bool) -> None:
        param = self._items.get(key)
        if param is not None and param.value() != used:
            self._quietly(lambda: param.setValue(used))

    def _update_row_name(self, key: str, _name: str) -> None:
        param = self._names.get(key)
        if param is not None and param.value() != self.model.row_name(key):
            self._quietly(lambda: param.setValue(self.model.row_name(key)))
        row = self._items.get(key)
        if row is not None:
            title = self._row_title(self.model.item(key))
            row.setOpts(plain_title=title, title=_owned(title, self.model.item(key).owner))

    def _update_settings_shown(self, instrument: Instrument, shown: bool) -> None:
        group = self._instruments.get(instrument)
        if group is not None:
            group.setOpts(settings_shown=shown)

    def _update_placements(self, *_args) -> None:
        for instrument, group in self._instruments.items():
            if instrument.has_own_dock:
                group.setOpts(own_dock=self.model.device_placement(instrument) == Placement.DEVICE)

    # ── From the tree ────────────────────────────────────────────────────────

    # adding, and the right-click menu
    def _add(self, slave_of: str | None) -> None:
        if self.on_add is not None:
            self.on_add(slave_of)

    def menu_at(self, pos: QtCore.QPoint) -> QtWidgets.QMenu | None:
        """The right-click menu at *pos* in the tree's viewport: on empty space or an instrument's title line;
        None elsewhere (a row keeps its own menu)"""
        item = self.tree.itemAt(pos)
        if item is None:
            return self.menu_for(None)
        param = getattr(item, 'param', None)
        if param is not None and param.type() == INSTRUMENT_TYPE:
            return self.menu_for(param)
        return None

    def menu_for(self, group: Parameter | None) -> QtWidgets.QMenu:
        """The right-click menu of an instrument's group, or of empty space (*group* None)"""
        menu = QtWidgets.QMenu(self.tree)
        menu.addAction(create_icon('add'), 'Add…').triggered.connect(lambda: self._add(None))
        instrument = None if group is None else self._instrument_of(group)
        if instrument is None:
            return menu
        if instrument.accepts_slaves:
            menu.addAction(f'Add Slave of {instrument.title}…').triggered.connect(
                lambda: self._add(instrument.title))
        menu.addSeparator()
        opened = instrument.initialized
        menu.addAction('Close' if opened else 'Open').triggered.connect(
            lambda: instrument.initialize(not opened))
        if instrument.removable:
            menu.addAction('Remove').triggered.connect(lambda: self._on_remove_requested(group))
        return menu

    def _instrument_of(self, group: Parameter) -> Instrument | None:
        """The instrument whose group is *group*"""
        return next((instrument for instrument, param in self._instruments.items() if param is group), None)

    def value_changed(self, param: Parameter) -> None:
        if self._updating:
            return
        key = param.opts.get('item_key')
        if key is not None and param.type() == SHOW_TOGGLE_TYPE:
            if param.opts.get('part', False):
                self.model.set_part_shown(key, param.value())
            else:
                self.model.set_in_use(key, param.value())
        elif 'detail_path' in param.opts:  # one of an instrument's Details: its own to take
            instrument = self._instrument_holding(param)
            if instrument is not None:
                self.model.set_detail(instrument, tuple(param.opts['detail_path']), param.value())
        elif 'row_name_of' in param.opts:
            key = param.opts['row_name_of']
            if param.value() == self.model.row_name(key):
                return
            try:
                self.model.set_row_name(key, param.value())
            except ValueError as error:
                self.tell(str(error))
            # the line shows the name kept (the old one if refused, the default one if emptied) once its editor is
            # done: set at once, the editor's own pending value came back over it
            QtCore.QTimer.singleShot(0, partial(self._update_row_name, key, ''))

    def _instrument_holding(self, param: Parameter) -> Instrument | None:
        """The instrument whose group holds *param*, at any depth"""
        while param is not None:
            instrument = self._instrument_of(param)
            if instrument is not None:
                return instrument
            param = param.parent()
        return None

    def _on_ini_requested(self, group: InstrumentParameter, opened: bool) -> None:
        instrument = self._instrument_of(group)
        if instrument is not None:
            instrument.initialize(opened)

    def _on_settings_requested(self, group: InstrumentParameter, shown: bool) -> None:
        instrument = self._instrument_of(group)
        if instrument is not None:
            instrument.show_settings(shown)

    def _on_own_dock_requested(self, group: InstrumentParameter, own: bool) -> None:
        instrument = self._instrument_of(group)
        if instrument is not None and instrument.has_own_dock:
            self.model.set_device_placement(instrument, Placement.DEVICE if own else Placement.COMMON)

    def _on_remove_requested(self, group: InstrumentParameter) -> None:
        """Remove an instrument, once confirmed, asked once naming what goes with it (a Master's Slaves). Not while
        something launches one of its quantities: it would be pulled from under that run (a scan...); Take over is
        there to stop it first"""
        instrument = self._instrument_of(group)
        if instrument is None or not instrument.removable:
            return
        for head in instrument.row_heads:
            for name, owner in instrument.claimed(head).items():
                item = instrument.item(quantity_key(instrument.title, name))
                label = _what_is_launched(item.label, item.role)
                self.tell(f'{instrument.title} is not removed: {owner} launches {label}. '
                          f'Stop it, or take {item.label} over, first.')
                return
        if self.confirm_remove(instrument.title, instrument.removed_along):
            self.model.request_remove(instrument)

    def menu_changed(self, param: Parameter, data: str) -> None:
        """From the context menu of a device's row: Take over"""
        key = param.opts.get('item_key')
        if key is None or not data.startswith(TAKE_OVER):
            return
        item = self.model.item(key)
        self._take_over(item.instrument, data[len(TAKE_OVER):])

    def _take_over(self, instrument: Instrument, name: str) -> None:
        if not instrument.in_a_row(name):
            return
        owner = instrument.claimed(instrument.row_of(name)).get(name)
        item = instrument.item(quantity_key(instrument.title, name))
        if owner is not None and self.confirm_take_over(item.label, item.role, owner):
            instrument.take_over(name)


class _ContextMenuFilter(QtCore.QObject):
    """Shows the panel's right-click menu on empty space and title lines; lets the others through (a row's)"""

    def __init__(self, panel: InstrumentsPanel) -> None:
        super().__init__(panel.tree)
        self._panel = panel

    def eventFilter(self, watched: QtCore.QObject, event: QtCore.QEvent) -> bool:
        if event.type() != QtCore.QEvent.Type.ContextMenu:
            return False
        menu = self._panel.menu_at(event.pos())
        if menu is None:
            return False
        menu.exec(event.globalPos())
        menu.deleteLater()
        return True
