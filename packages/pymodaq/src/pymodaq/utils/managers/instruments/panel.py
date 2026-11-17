"""The Instruments panel: one :class:`~.model.InstrumentsModel`, two views and a text filter.

- **By device**: each instrument with its rows (a device: one per toolbar, a measurement or a control, with its
  readback and the controls merged into it as children) or its modules (a legacy controller, master first). An instrument row has its status LED, **Ini.** and **Settings**; a quantity heading a row has its tick (its toolbar shown),
  status and owner. Right-click a device or one of its quantities to place its rows with their role or in the
  device's own dock.
- **By role**: Controls and Measurements (the extensions' actuators and detectors), every row named with its
  instrument, a control's readback and merged controls under it.

Both views show the same model: ticking a quantity in one ticks it in the other, and the filter applies to both.
"""
from __future__ import annotations

from qtpy import QtCore, QtGui, QtWidgets
from qtpy.QtCore import Qt

from pymodaq_gui.utils.status_palette import Status, StatusPalette
from pymodaq_gui.utils.styling import create_icon
from pymodaq_utils.enums import StrEnum

from pymodaq.control_modules.enums import ActionIconNames
from pymodaq.utils.managers.instruments.model import (
    DeviceInstrument, Instrument, InstrumentsModel, Item, Placement, Role, quantity_key)

__all__ = ['InstrumentsPanel', 'ViewMode', 'status_icon']

KEY_ROLE = Qt.ItemDataRole.UserRole
COLUMNS = ['Name', 'Status', 'Ini.', 'Settings', 'Owner']
NAME, STATUS, INI, SETTINGS, OWNER = range(len(COLUMNS))
ROLE_TITLES = {Role.CONTROL: 'Controls', Role.MEASUREMENT: 'Measurements'}
BUTTON_ICON_SIZE = 20


class ViewMode(StrEnum):
    BY_DEVICE = 'by device'
    BY_ROLE = 'by role'


def status_icon(status: Status) -> QtGui.QIcon:
    """A round LED of the status's colour"""
    pixmap = QtGui.QPixmap(14, 14)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QtGui.QPainter(pixmap)
    painter.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)
    painter.setBrush(StatusPalette.color(status))
    painter.setPen(Qt.PenStyle.NoPen)
    painter.drawEllipse(1, 1, 12, 12)
    painter.end()
    return QtGui.QIcon(pixmap)


class _View(QtWidgets.QTreeWidget):
    """One view of the model: a tree whose items are found back by key (an item) or instrument (a row)"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setColumnCount(len(COLUMNS))
        self.setHeaderLabels(COLUMNS)
        self.setUniformRowHeights(True)
        self.setIconSize(QtCore.QSize(BUTTON_ICON_SIZE, BUTTON_ICON_SIZE))
        header = self.header()
        header.setStretchLastSection(True)  # the owner
        for column in (NAME, STATUS, INI, SETTINGS):
            header.setSectionResizeMode(column, QtWidgets.QHeaderView.ResizeMode.ResizeToContents)
        self.items: dict[str, QtWidgets.QTreeWidgetItem] = {}
        self.instrument_items: dict[Instrument, QtWidgets.QTreeWidgetItem] = {}


class InstrumentsPanel(QtWidgets.QWidget):
    """The Instruments panel, showing *model*"""

    def __init__(self, model: InstrumentsModel, parent: QtWidgets.QWidget | None = None) -> None:
        super().__init__(parent)
        self.model = model
        self._updating = False
        self._buttons: dict[tuple[Instrument, int], QtWidgets.QToolButton] = {}

        self.toolbar = QtWidgets.QToolBar('Instruments')
        group = QtGui.QActionGroup(self)
        self.by_device_action = self.toolbar.addAction('By device')
        self.by_role_action = self.toolbar.addAction('By role')
        for action in (self.by_device_action, self.by_role_action):
            action.setCheckable(True)
            group.addAction(action)
        self.by_device_action.setChecked(True)
        self.toolbar.addSeparator()
        self.filter_edit = QtWidgets.QLineEdit()
        self.filter_edit.setPlaceholderText('Filter')
        self.filter_edit.setClearButtonEnabled(True)
        self.toolbar.addWidget(self.filter_edit)
        self.toolbar.addSeparator()
        self.init_all_action = self.toolbar.addAction(create_icon(ActionIconNames.INI), 'Init all')
        self.close_all_action = self.toolbar.addAction(create_icon('close'), 'Close all')

        self.by_device = _View()
        self.by_role = _View()
        self.by_role.setColumnHidden(INI, True)
        self.by_role.setColumnHidden(SETTINGS, True)
        self.stack = QtWidgets.QStackedWidget()
        self.stack.addWidget(self.by_device)
        self.stack.addWidget(self.by_role)
        self._role_items = {}
        for role, title in ROLE_TITLES.items():
            header = QtWidgets.QTreeWidgetItem([title])
            header.setFlags(Qt.ItemFlag.ItemIsEnabled)
            self.by_role.addTopLevelItem(header)
            header.setExpanded(True)
            self._role_items[role] = header

        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.toolbar)
        layout.addWidget(self.stack)

        self.by_device_action.triggered.connect(lambda: self.set_view(ViewMode.BY_DEVICE))
        self.by_role_action.triggered.connect(lambda: self.set_view(ViewMode.BY_ROLE))
        self.filter_edit.textChanged.connect(self.set_filter)
        self.init_all_action.triggered.connect(model.init_all)
        self.close_all_action.triggered.connect(model.close_all)
        for view in (self.by_device, self.by_role):
            view.itemChanged.connect(self._on_item_changed)
        self.by_device.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.by_device.customContextMenuRequested.connect(self._show_placement_menu)

        model.instrument_added.connect(self._add_instrument)
        model.instrument_removed.connect(self._remove_instrument)
        model.instrument_changed.connect(self._update_instrument)
        model.item_changed.connect(self._update_item)
        model.in_use_changed.connect(self._update_tick)
        for instrument in model.instruments:
            self._add_instrument(instrument)

    # ── Views and filter ─────────────────────────────────────────────────────

    @property
    def view_mode(self) -> str:
        return ViewMode.BY_DEVICE if self.stack.currentWidget() is self.by_device else ViewMode.BY_ROLE

    def set_view(self, mode: str) -> None:
        by_device = mode == ViewMode.BY_DEVICE
        self.stack.setCurrentWidget(self.by_device if by_device else self.by_role)
        (self.by_device_action if by_device else self.by_role_action).setChecked(True)

    def set_filter(self, text: str) -> None:
        """Show only what matches *text*: what matches shows all it holds and its parents (the role headers of the
        by-role view always stay)"""
        if self.filter_edit.text() != text:
            self.filter_edit.setText(text)  # comes back here through textChanged
            return
        text = text.strip().lower()
        for index in range(self.by_device.topLevelItemCount()):
            self._filter(self.by_device.topLevelItem(index), text, False)
        for header in self._role_items.values():
            for index in range(header.childCount()):
                self._filter(header.child(index), text, False)

    def _filter(self, tree_item: QtWidgets.QTreeWidgetItem, text: str, parent_matches: bool) -> bool:
        """Hide *tree_item* unless it, a parent or a child matches; whether it is shown"""
        matches = not text or parent_matches or self._matches(tree_item, text)
        child_shown = False
        for index in range(tree_item.childCount()):
            child_shown |= self._filter(tree_item.child(index), text, matches)
        shown = matches or child_shown
        tree_item.setHidden(not shown)
        return shown

    @staticmethod
    def _matches(tree_item: QtWidgets.QTreeWidgetItem, text: str) -> bool:
        key = tree_item.data(NAME, KEY_ROLE) or ''
        return text in tree_item.text(NAME).lower() or text in str(key).lower()

    # ── Building ─────────────────────────────────────────────────────────────

    def _add_instrument(self, instrument: Instrument) -> None:
        self._updating = True
        try:
            row = QtWidgets.QTreeWidgetItem([instrument.title])
            row.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable)
            self.by_device.addTopLevelItem(row)
            self.by_device.instrument_items[instrument] = row
            if isinstance(instrument, DeviceInstrument):
                # one entry per toolbar: a readback and the merged controls go under their row's head
                for head in instrument.row_heads:
                    head_item = instrument.item(quantity_key(instrument.title, head))
                    by_device = self._add_tree_item(self.by_device, row, head_item, head_item.label)
                    by_role = self._add_tree_item(self.by_role, self._role_items[head_item.role], head_item,
                                                  f'{instrument.title}/{head_item.label}')
                    for name in instrument.channels(head)[1:]:
                        item = instrument.item(quantity_key(instrument.title, name))
                        self._add_tree_item(self.by_device, by_device, item, item.label)
                        self._add_tree_item(self.by_role, by_role, item, item.label)
            else:
                for item in instrument.items:
                    self._add_tree_item(self.by_device, row, item, item.label)
                    self._add_tree_item(self.by_role, self._role_items[item.role], item, item.label)
            self._add_buttons(instrument, row)
            row.setExpanded(True)
        finally:
            self._updating = False
        self._update_instrument(instrument)
        self.set_filter(self.filter_edit.text())

    def _add_tree_item(self, view: _View, parent: QtWidgets.QTreeWidgetItem, item: Item,
                       text: str) -> QtWidgets.QTreeWidgetItem:
        tree_item = self._make_item(item, text)
        parent.addChild(tree_item)
        parent.setExpanded(True)
        view.items[item.key] = tree_item
        return tree_item

    def _make_item(self, item: Item, text: str) -> QtWidgets.QTreeWidgetItem:
        tree_item = QtWidgets.QTreeWidgetItem([text])
        tree_item.setData(NAME, KEY_ROLE, item.key)
        flags = Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable
        if item.tickable:
            flags |= Qt.ItemFlag.ItemIsUserCheckable
            tree_item.setCheckState(NAME, Qt.CheckState.Checked if self.model.is_in_use(item.key)
                                    else Qt.CheckState.Unchecked)
        tree_item.setFlags(flags)
        tree_item.setToolTip(NAME, item.key)
        self._fill_item(tree_item, item)
        return tree_item

    @staticmethod
    def _fill_item(tree_item: QtWidgets.QTreeWidgetItem, item: Item) -> None:
        tree_item.setIcon(STATUS, status_icon(item.status))
        tree_item.setToolTip(STATUS, str(item.status))
        tree_item.setText(OWNER, item.owner or '')

    def _add_buttons(self, instrument: Instrument, row: QtWidgets.QTreeWidgetItem) -> None:
        for column, icon, tip, slot in ((INI, ActionIconNames.INI, 'Open the instrument (uncheck to close it)',
                                         instrument.initialize),
                                        (SETTINGS, 'settings', 'Show or hide its settings',
                                         instrument.show_settings)):
            button = QtWidgets.QToolButton()
            button.setCheckable(True)
            button.setAutoRaise(True)
            button.setIconSize(QtCore.QSize(BUTTON_ICON_SIZE, BUTTON_ICON_SIZE))
            button.setSizePolicy(QtWidgets.QSizePolicy.Policy.Fixed, QtWidgets.QSizePolicy.Policy.Fixed)
            button.setIcon(create_icon(icon))
            button.setToolTip(tip)
            button.clicked.connect(slot)
            self.by_device.setItemWidget(row, column, button)
            self._buttons[(instrument, column)] = button
        instrument.settings_shown_changed.connect(
            lambda shown, instrument=instrument: self._set_checked(instrument, SETTINGS, shown))

    def _set_checked(self, instrument: Instrument, column: int, checked: bool) -> None:
        button = self._buttons.get((instrument, column))
        if button is not None:
            with QtCore.QSignalBlocker(button):
                button.setChecked(checked)

    def _remove_instrument(self, instrument: Instrument) -> None:
        row = self.by_device.instrument_items.pop(instrument, None)
        if row is not None:
            self.by_device.takeTopLevelItem(self.by_device.indexOfTopLevelItem(row))
        for item in instrument.items:
            self.by_device.items.pop(item.key, None)
            role_child = self.by_role.items.pop(item.key, None)
            if role_child is not None and role_child.parent() is not None:
                role_child.parent().removeChild(role_child)
        self._buttons.pop((instrument, INI), None)
        self._buttons.pop((instrument, SETTINGS), None)

    # ── Following the model ──────────────────────────────────────────────────

    def _update_instrument(self, instrument: Instrument) -> None:
        row = self.by_device.instrument_items.get(instrument)
        if row is None:
            return
        row.setIcon(STATUS, status_icon(instrument.status))
        row.setToolTip(STATUS, str(instrument.status))
        self._set_checked(instrument, INI, instrument.initialized)

    def _update_item(self, item: Item) -> None:
        for view in (self.by_device, self.by_role):
            tree_item = view.items.get(item.key)
            if tree_item is not None:
                self._updating = True
                try:
                    self._fill_item(tree_item, item)
                finally:
                    self._updating = False

    def _update_tick(self, key: str, used: bool) -> None:
        state = Qt.CheckState.Checked if used else Qt.CheckState.Unchecked
        self._updating = True
        try:
            for view in (self.by_device, self.by_role):
                tree_item = view.items.get(key)
                if tree_item is not None and tree_item.checkState(NAME) != state:
                    tree_item.setCheckState(NAME, state)
        finally:
            self._updating = False

    def _on_item_changed(self, tree_item: QtWidgets.QTreeWidgetItem, column: int) -> None:
        if self._updating or column != NAME:
            return
        key = tree_item.data(NAME, KEY_ROLE)
        if key is None or not (tree_item.flags() & Qt.ItemFlag.ItemIsUserCheckable):
            return
        self.model.set_in_use(key, tree_item.checkState(NAME) == Qt.CheckState.Checked)

    def settings_button(self, instrument: Instrument) -> QtWidgets.QToolButton:
        return self._buttons[(instrument, SETTINGS)]

    def ini_button(self, instrument: Instrument) -> QtWidgets.QToolButton:
        return self._buttons[(instrument, INI)]

    # ── Placement ────────────────────────────────────────────────────────────

    def placement_actions(self, tree_item: QtWidgets.QTreeWidgetItem) -> list[QtGui.QAction]:
        """The placement entries of the context menu of *tree_item* (none for a legacy instrument)"""
        device, row_key = self._placement_target(tree_item)
        if device is None:
            return []
        actions = []
        for placement, text in ((Placement.COMMON, 'with its role (common docks)'),
                                (Placement.DEVICE, f'in the {device.title} dock')):
            if row_key is None:
                action = QtGui.QAction(f'Place all rows {text}', self)
                action.triggered.connect(lambda _=False, p=placement: self.model.set_device_placement(device, p))
            else:
                action = QtGui.QAction(f'Place this row {text}', self)
                action.setCheckable(True)
                action.setChecked(self.model.placement(row_key) == placement)
                action.triggered.connect(lambda _=False, p=placement: self.model.set_placement(row_key, p))
            actions.append(action)
        return actions

    def _placement_target(self, tree_item) -> tuple[DeviceInstrument | None, str | None]:
        """The device of *tree_item*, and the row it stands for (None for the device's own entry)"""
        if tree_item is None:
            return None, None
        top = tree_item
        while top.parent() is not None:
            top = top.parent()
        instrument = next((instrument for instrument, row in self.by_device.instrument_items.items()
                           if row is top), None)
        if not isinstance(instrument, DeviceInstrument):
            return None, None
        if tree_item is top:
            return instrument, None
        return instrument, instrument.row_key(instrument.item(tree_item.data(NAME, KEY_ROLE)).name)

    def _show_placement_menu(self, position: QtCore.QPoint) -> None:
        actions = self.placement_actions(self.by_device.itemAt(position))
        if actions:
            menu = QtWidgets.QMenu(self)
            menu.addActions(actions)
            menu.exec(self.by_device.viewport().mapToGlobal(position))
