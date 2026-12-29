"""The window setting what the rows of a compact dock show: the extras pinned on all rows of a kind, the columns

The dock itself is the preview: it follows each click, and goes back to what it was when the window is cancelled. The
window does not block the others, so an actuator can still be stopped.
"""
from __future__ import annotations

from dataclasses import dataclass

from qtpy import QtCore, QtWidgets

from pymodaq_gui.managers.toolbar_extras import ToolbarExtras

from pymodaq.control_modules.row_preferences import (
    RowKind, kind_pins, save_hidden_columns, save_kind_pins, show_kind_pins)

__all__ = ['COLUMNS', 'FIXED_COLUMNS', 'DockLayoutWindow', 'LayoutRow']

# the columns of the rows, in their order, by the names their `alignment` gives them
COLUMNS = {'name': 'Name', 'source': 'Source', 'connect': 'Connect', 'settings': 'Settings', 'value': 'Value',
           'setpoint': 'Setpoint', 'slider': 'Slider', 'stop': 'Stop', 'acquire': 'Snap / Grab', 'graph': 'Show Graph'}
FIXED_COLUMNS = {'name', 'stop'}  # never hidden: which row it is, and what stops it


@dataclass(frozen=True)
class LayoutRow:
    """A row of the dock, for this window"""
    name: str
    kind: RowKind
    extras: ToolbarExtras


class DockLayoutWindow(QtWidgets.QDialog):
    """Set what the rows of *dock* show, see the module's documentation

    Parameters
    ----------
    dock: _InstrumentsDock
        What is set, and shows it. Its ``rows_changed`` signal tells when it has other rows, ``rows_updated`` when one may have
        other pins.
    config: GlobalConfig
        Where the layout is saved once accepted.
    kind: str
        The name of the kind of rows selected first; by default the first one.
    """

    def __init__(self, dock, config, kind: str = '', parent: QtWidgets.QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle(f'Layout of the {dock.KIND}')
        self.setModal(False)
        self.setAttribute(QtCore.Qt.WidgetAttribute.WA_DeleteOnClose)
        self._dock = dock
        self._config = config
        self._hidden_before = set(dock.hidden_columns)
        self._pins: dict[str, dict[str, bool]] = {}  # of each kind of rows seen, as set here
        self._reset: dict[ToolbarExtras, dict[str, bool]] = {}  # rows following their kind again, and what they had
        self._extra_boxes: dict[str, QtWidgets.QCheckBox] = {}
        self._column_boxes: dict[str, QtWidgets.QCheckBox] = {}
        self._reset_buttons: dict[str, QtWidgets.QPushButton] = {}

        self.kinds = QtWidgets.QListWidget()
        self.kinds.setMaximumWidth(220)
        self._extras_box = QtWidgets.QGroupBox('Pinned on the row')
        self._extras_box.setLayout(QtWidgets.QVBoxLayout())
        self._own_box = QtWidgets.QGroupBox('Rows with pins of their own')
        self._own_box.setToolTip('Pinned in the ⋯ menu of the row itself: it keeps them, whatever is set here')
        self._own_box.setLayout(QtWidgets.QVBoxLayout())
        self._columns_box = QtWidgets.QGroupBox(f'Columns, for all {dock.KIND}')
        self._columns_box.setLayout(QtWidgets.QVBoxLayout())

        buttons = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.StandardButton.Ok
                                             | QtWidgets.QDialogButtonBox.StandardButton.Cancel
                                             | QtWidgets.QDialogButtonBox.StandardButton.RestoreDefaults)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        self.defaults_button = buttons.button(QtWidgets.QDialogButtonBox.StandardButton.RestoreDefaults)
        self.defaults_button.setToolTip('Pin what the authors of the instruments chose, for all kinds of rows, and show '
                                        'all columns')
        self.defaults_button.clicked.connect(self.restore_defaults)

        right = QtWidgets.QVBoxLayout()
        right.addWidget(self._extras_box)
        right.addWidget(self._own_box)
        right.addStretch(1)
        layout = QtWidgets.QGridLayout(self)
        layout.addWidget(QtWidgets.QLabel('Kinds of rows'), 0, 0)
        layout.addWidget(self.kinds, 1, 0)
        layout.addLayout(right, 0, 1, 2, 1)
        layout.addWidget(self._columns_box, 0, 2, 2, 1)
        layout.addWidget(buttons, 2, 0, 1, 3)
        layout.setColumnStretch(1, 1)

        self.refresh()
        self.kinds.currentRowChanged.connect(self._show_kind)
        self.select_kind(kind)
        dock.rows_changed.connect(self.refresh)
        dock.rows_updated.connect(self._show_own_pins)

    # ── What there is ────────────────────────────────────────────────────────

    def select_kind(self, name: str) -> None:
        for index in range(self.kinds.count()):
            if self.kinds.item(index).data(QtCore.Qt.ItemDataRole.UserRole) == name:
                self.kinds.setCurrentRow(index)

    @property
    def kind(self) -> str:
        """The name of the kind selected, '' without any"""
        item = self.kinds.currentItem()
        return '' if item is None else item.data(QtCore.Qt.ItemDataRole.UserRole)

    @QtCore.Slot()
    def refresh(self) -> None:
        """Show the rows the dock has now"""
        selected = self.kind
        kinds: dict[str, list[LayoutRow]] = {}
        for row in self._dock.layout_rows():
            kinds.setdefault(row.kind.name, []).append(row)
        with QtCore.QSignalBlocker(self.kinds):
            self.kinds.clear()
            for name, rows in kinds.items():
                item = QtWidgets.QListWidgetItem(f'{rows[0].kind.title} ({len(rows)})')
                item.setData(QtCore.Qt.ItemDataRole.UserRole, name)
                item.setToolTip('\n'.join(row.name for row in rows))
                self.kinds.addItem(item)
            self.kinds.setCurrentRow(0)
            self.select_kind(selected)
        for name in kinds:
            if name in self._pins:
                show_kind_pins(name, self._pins[name])  # a row added since then has the saved ones
            else:
                self._pins[name] = kind_pins(self._config, name)
        self._show_kind()
        self._show_columns()

    def _rows(self) -> list[LayoutRow]:
        """The rows of the kind selected"""
        return [row for row in self._dock.layout_rows() if row.kind.name == self.kind]

    @staticmethod
    def _clear(box: QtWidgets.QGroupBox) -> None:
        while box.layout().count():
            widget = box.layout().takeAt(0).widget()
            widget.hide()
            widget.deleteLater()

    @QtCore.Slot()
    def _show_kind(self, *_) -> None:
        self._clear(self._extras_box)
        self._extra_boxes = {}
        rows = self._rows()
        for row in rows:  # not all have the same: a DAQ_Move's depend on its type of UI
            for key in row.extras.keys():
                if key not in self._extra_boxes:
                    action = row.extras.get_action(key)
                    box = QtWidgets.QCheckBox(action.text())
                    box.setIcon(action.icon())
                    box.setToolTip('Not pinned, it is in the ⋯ menu of the row')
                    box.setChecked(self._pins[self.kind].get(key, row.extras.is_pinned_by_author(key)))
                    box.toggled.connect(lambda pinned, key=key: self._pin(key, pinned))
                    self._extras_box.layout().addWidget(box)
                    self._extra_boxes[key] = box
        if not self._extra_boxes:
            self._extras_box.layout().addWidget(QtWidgets.QLabel('Nothing to pin'))
        self._show_own_pins()

    @QtCore.Slot()
    def _show_own_pins(self) -> None:
        self._clear(self._own_box)
        self._reset_buttons = {}
        for row in self._rows():
            own = [(row.extras.get_action(key).text(), pinned) for key, pinned in row.extras.own_pins().items()
                   if key in row.extras.keys()]
            if not own:
                continue
            line = QtWidgets.QWidget()
            line.setToolTip('\n'.join(f'{text}: {"pinned" if pinned else "not pinned"}' for text, pinned in own))
            line.setLayout(QtWidgets.QHBoxLayout())
            line.layout().setContentsMargins(0, 0, 0, 0)
            line.layout().addWidget(QtWidgets.QLabel(row.name), 1)
            button = QtWidgets.QPushButton()
            button.setText('Reset to global')
            button.setToolTip('Forget them: the row follows what is set here')
            button.clicked.connect(lambda *_, extras=row.extras: self._reset_row(extras))
            line.layout().addWidget(button)
            self._own_box.layout().addWidget(line)
            self._reset_buttons[row.name] = button
        self._own_box.setVisible(bool(self._reset_buttons))

    def _show_columns(self) -> None:
        self._clear(self._columns_box)
        self._column_boxes = {}
        used = self._dock.used_columns()
        for name, title in COLUMNS.items():
            if name not in used:
                continue
            box = QtWidgets.QCheckBox(title)
            box.setChecked(name not in self._dock.hidden_columns)
            if name in FIXED_COLUMNS:
                box.setEnabled(False)
                box.setToolTip('Always shown')
            box.toggled.connect(lambda shown, name=name: self._show_column(name, shown))
            self._columns_box.layout().addWidget(box)
            self._column_boxes[name] = box

    # ── What the user sets, shown at once ────────────────────────────────────

    def _pin(self, key: str, pinned: bool) -> None:
        self._pins[self.kind][key] = pinned
        show_kind_pins(self.kind, self._pins[self.kind])

    def _show_column(self, name: str, shown: bool) -> None:
        self._dock.set_hidden_columns(self._dock.hidden_columns - {name} if shown
                                      else self._dock.hidden_columns | {name})

    def _reset_row(self, extras: ToolbarExtras) -> None:
        self._reset.setdefault(extras, extras.own_pins())
        extras.restore_pins({})
        self._show_own_pins()

    @QtCore.Slot()
    def restore_defaults(self) -> None:
        """What the authors chose; the rows with pins of their own keep them"""
        for name in self._pins:
            self._pins[name] = {}
            show_kind_pins(name, {})
        self._dock.set_hidden_columns(set())
        self._show_kind()
        self._show_columns()

    # ── The end ──────────────────────────────────────────────────────────────

    def accept(self) -> None:
        for name, pins in self._pins.items():
            if pins != kind_pins(self._config, name):
                save_kind_pins(self._config, name, pins)
        if self._dock.hidden_columns != self._hidden_before:
            save_hidden_columns(self._config, self._dock.KIND, self._dock.hidden_columns)
        for extras in self._reset:
            self._if_there(lambda extras=extras: self._forget_pins(extras))
        super().accept()

    @staticmethod
    def _forget_pins(extras: ToolbarExtras) -> None:
        since = extras.own_pins()  # chosen after the reset
        extras.reset_pins()
        extras.restore_pins(since)
        for key, pinned in since.items():
            extras.pin_changed.emit(key, pinned)

    def reject(self) -> None:
        """Also when the window is closed otherwise"""
        for name in self._pins:
            show_kind_pins(name, kind_pins(self._config, name))
        for extras, pins in self._reset.items():
            self._if_there(lambda extras=extras, pins=pins: extras.restore_pins({**pins, **extras.own_pins()}))
        self._dock.set_hidden_columns(self._hidden_before)
        super().reject()

    @staticmethod
    def _if_there(change) -> None:
        try:
            change()
        except RuntimeError:  # the row was removed in the meantime
            pass
