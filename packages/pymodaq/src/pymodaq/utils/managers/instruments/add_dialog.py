"""The Add dialog of the Experiment dock: what to add to the experiment, in one form

One searchable list holds everything that can be added, grouped by kind: the installed devices, the legacy actuators
and detectors (by dimension). What is chosen sets the fields below the list: a device's connection settings, an
actuator's axis, a legacy module's Master or Slave, the title, and whether to open it once added (unticked: nothing
connects before its settings are seen).

The dialog only asks: :meth:`AddDialog.choice` says what was chosen, the Dashboard adds it.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable

from qtpy import QtCore, QtWidgets

from pymodaq_gui.parameter import Parameter, ParameterTree
from pymodaq_utils.enums import StrEnum

from pymodaq.control_modules.devices.connection import connection_params as _connection_params

__all__ = ['AddCatalog', 'AddChoice', 'AddDialog', 'Kind']

DET_TITLES = {'DAQ0D': 'Detectors 0D', 'DAQ1D': 'Detectors 1D', 'DAQ2D': 'Detectors 2D', 'DAQND': 'Detectors ND'}
KIND_ROLE = QtCore.Qt.ItemDataRole.UserRole


class Kind(StrEnum):
    DEVICE = 'device'
    ACTUATOR = 'actuator'
    DETECTOR = 'detector'


@dataclass
class AddCatalog:
    """What can be added

    Attributes
    ----------
    devices : list of str
        The installed devices, by discovery name.
    actuators : dict
        The legacy actuator plugins, each with its axes (empty if it has none to choose).
    detectors : dict
        The legacy detector plugins, by dimension (``'DAQ0D'``...).
    masters : dict
        The legacy Masters there are, by title, with their kind: a Slave shares one's controller.
    """
    devices: list[str] = field(default_factory=list)
    actuators: dict[str, list[str]] = field(default_factory=dict)
    detectors: dict[str, list[str]] = field(default_factory=dict)
    masters: dict[str, Kind] = field(default_factory=dict)


@dataclass
class AddChoice:
    """What the user chose to add

    Attributes
    ----------
    kind, plugin, title :
        What, from which plugin (a device's discovery name), and its title in the experiment.
    daq_type : str or None
        A detector's dimension (``'DAQ0D'``...).
    axis : str or None
        An actuator's axis, None for its default one.
    slave_of : str or None
        The title of the Master a legacy module is the Slave of, None for a Master.
    connection_state : dict or None
        A device's connection settings, as a settings tree's ``saveState``.
    open : bool
        Open (a device) or initialise (a legacy module) it once added.
    """
    kind: Kind
    plugin: str
    title: str
    daq_type: str | None = None
    axis: str | None = None
    slave_of: str | None = None
    connection_state: dict | None = None
    open: bool = False


def _no_problem(_name: str) -> str | None:
    return None


class AddDialog(QtWidgets.QDialog):
    """Choose what to add to the experiment

    Parameters
    ----------
    catalog : AddCatalog
        What can be added.
    connection_params : callable(device name) -> list of dict, optional
        A device class's ``params``: its connection settings are shown.
    name_problem : callable(title) -> str or None, optional
        Why a title is refused (taken...), None if it is free.
    slave_of : str, optional
        The title of a Master: only its kind is listed, the choice is its Slave.
    parent : QWidget, optional
    """

    def __init__(self, catalog: AddCatalog, connection_params: Callable[[str], list] = lambda device: [],
                 name_problem: Callable[[str], str | None] = _no_problem, slave_of: str | None = None,
                 parent: QtWidgets.QWidget | None = None) -> None:
        super().__init__(parent)
        self.catalog = catalog
        self._connection_params = connection_params
        self._name_problem = name_problem
        self._slave_of = slave_of if slave_of in catalog.masters else None
        self._suggested = ''  # the title last suggested: replaced while the user has not typed another
        self.connection: Parameter | None = None
        self.setWindowTitle('Add to the experiment' if self._slave_of is None else f'Add a Slave of {slave_of}')

        self.search = QtWidgets.QLineEdit()
        self.search.setPlaceholderText('Search...')
        self.search.setClearButtonEnabled(True)
        self.list = QtWidgets.QTreeWidget()
        self.list.setHeaderHidden(True)
        self.list.setMinimumHeight(220)

        self.axis = QtWidgets.QComboBox()
        self.axis.setToolTip("The actuator's axis")
        self.role = QtWidgets.QComboBox()
        self.role.setToolTip('A Slave shares the controller of its Master')
        self.title = QtWidgets.QLineEdit()
        self.title.setToolTip('Its name in the experiment: unique')
        self.connection_tree = ParameterTree(showHeader=False)
        self.connection_tree.setToolTip('Applied when it opens: its port, its address...')
        self.connection_tree.setMinimumHeight(90)
        self.open_box = QtWidgets.QCheckBox('Open after adding')
        self.problem = QtWidgets.QLabel()
        self.problem.setStyleSheet('color: #e06c75')
        self.problem.setWordWrap(True)
        self.problem.hide()

        self.form = QtWidgets.QFormLayout()
        self.form.addRow('Title:', self.title)
        self.form.addRow('Axis:', self.axis)
        self.form.addRow('Role:', self.role)
        self.form.addRow('Connection:', self.connection_tree)
        self.form.addRow('', self.open_box)

        buttons = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.StandardButton.Ok |
                                             QtWidgets.QDialogButtonBox.StandardButton.Cancel)
        self.ok_button = buttons.button(QtWidgets.QDialogButtonBox.StandardButton.Ok)
        self.ok_button.setText('Add')
        buttons.accepted.connect(self._accept_if_free)
        buttons.rejected.connect(self.reject)

        layout = QtWidgets.QVBoxLayout(self)
        layout.addWidget(self.search)
        layout.addWidget(self.list, 1)
        layout.addLayout(self.form)
        layout.addWidget(self.problem)
        layout.addWidget(buttons)

        self._fill()
        self.search.textChanged.connect(self._filter)
        self.list.currentItemChanged.connect(self._on_chosen)
        self.list.itemDoubleClicked.connect(lambda item, _column: self._accept_if_free() if self._entry(item) else None)
        self.title.textChanged.connect(lambda _text: self.problem.hide())
        self._on_chosen(None)
        plugins = [item for group in self._groups() for item in self._children(group)]
        if len(plugins) == 1:
            self.list.setCurrentItem(plugins[0])
        self.search.setFocus()

    # the list
    def _fill(self) -> None:
        kinds = {Kind.DEVICE: [('Devices', None, self.catalog.devices)],
                 Kind.ACTUATOR: [('Actuators', None, list(self.catalog.actuators))],
                 Kind.DETECTOR: [(DET_TITLES.get(daq_type, daq_type), daq_type, plugins)
                                 for daq_type, plugins in self.catalog.detectors.items()]}
        if self._slave_of is not None:  # a Slave shares its Master's controller: a legacy module of its kind
            kinds = {kind: groups for kind, groups in kinds.items() if kind == self.catalog.masters[self._slave_of]}
        for kind, groups in kinds.items():
            for heading, daq_type, plugins in groups:
                if not plugins:
                    continue
                group = QtWidgets.QTreeWidgetItem(self.list, [heading])
                group.setFlags(QtCore.Qt.ItemFlag.ItemIsEnabled)
                font = group.font(0)
                font.setBold(True)
                group.setFont(0, font)
                for plugin in plugins:
                    item = QtWidgets.QTreeWidgetItem(group, [plugin])
                    item.setData(0, KIND_ROLE, (Kind(kind), plugin, daq_type))
                group.setExpanded(True)

    def _groups(self) -> list[QtWidgets.QTreeWidgetItem]:
        return [self.list.topLevelItem(index) for index in range(self.list.topLevelItemCount())]

    @staticmethod
    def _children(group: QtWidgets.QTreeWidgetItem) -> list[QtWidgets.QTreeWidgetItem]:
        return [group.child(index) for index in range(group.childCount())]

    @staticmethod
    def _entry(item: QtWidgets.QTreeWidgetItem | None) -> tuple | None:
        return None if item is None else item.data(0, KIND_ROLE)

    def shown(self) -> dict[str, list[str]]:
        """The plugins the list shows now (the search applied), by heading"""
        return {group.text(0): [item.text(0) for item in self._children(group) if not item.isHidden()]
                for group in self._groups() if not group.isHidden()}

    def _filter(self, text: str) -> None:
        text = text.strip().lower()
        for group in self._groups():
            shown = 0
            for item in self._children(group):
                item.setHidden(text not in item.text(0).lower())
                shown += not item.isHidden()
            group.setHidden(shown == 0)
        current = self.list.currentItem()
        if current is not None and current.isHidden():
            self.list.setCurrentItem(None)

    def select(self, kind: Kind, plugin: str, daq_type: str | None = None) -> None:
        """Choose *plugin* of *kind* (a detector: of dimension *daq_type*), as a click in the list does"""
        for group in self._groups():
            for item in self._children(group):
                if self._entry(item) == (Kind(kind), plugin, daq_type):
                    self.list.setCurrentItem(item)
                    return
        raise ValueError(f'{plugin} ({kind}) is not listed')

    # the fields of what is chosen
    def _on_chosen(self, item: QtWidgets.QTreeWidgetItem | None, _previous=None) -> None:
        entry = self._entry(item)
        kind = None if entry is None else entry[0]
        self.ok_button.setEnabled(entry is not None)
        self.problem.hide()
        self._show_row(self.title, entry is not None)
        self._show_row(self.open_box, entry is not None)
        self.open_box.setChecked(False)
        self.open_box.setText('Open after adding' if kind == Kind.DEVICE else 'Initialise after adding')
        axes = self.catalog.actuators.get(entry[1], []) if kind == Kind.ACTUATOR else []
        self.axis.clear()
        self.axis.addItems(axes)
        self._show_row(self.axis, bool(axes))
        self.role.clear()
        if kind in (Kind.ACTUATOR, Kind.DETECTOR):
            self.role.addItem('Master', None)
            for master in self.catalog.masters:
                self.role.addItem(f'Slave of {master}', master)
            if self._slave_of is not None:
                self.role.setCurrentIndex(self.role.findData(self._slave_of))
        self._show_row(self.role, kind in (Kind.ACTUATOR, Kind.DETECTOR))
        params = _connection_params(self._connection_params(entry[1])) if kind == Kind.DEVICE else []
        self.connection = Parameter.create(name='connection', type='group', children=params) if params else None
        self.connection_tree.setParameters(self.connection, showTop=False) if params else self.connection_tree.clear()
        self._show_row(self.connection_tree, bool(params))
        if entry is not None and self.title.text().strip() in ('', self._suggested):
            self._suggested = self._suggest(entry[1])
            self.title.setText(self._suggested)

    def _show_row(self, field_widget: QtWidgets.QWidget, show: bool) -> None:
        label = self.form.labelForField(field_widget)  # not setRowVisible: Qt 6.4 or later only
        for widget in (label, field_widget):
            if widget is not None:
                widget.setVisible(show)

    def _suggest(self, base: str) -> str:
        suggestion, index = base, 1
        while self._name_problem(suggestion) is not None:
            index += 1
            suggestion = f'{base}_{index}'
        return suggestion

    def _accept_if_free(self) -> None:
        if self._entry(self.list.currentItem()) is None:
            return
        name = self.title.text().strip()
        reason = 'A name is needed' if not name else self._name_problem(name)
        if reason is not None:
            self.problem.setText(reason)
            self.problem.show()
            return
        self.accept()

    def choice(self) -> AddChoice | None:
        """What is chosen now, None if nothing is"""
        entry = self._entry(self.list.currentItem())
        if entry is None:
            return None
        kind, plugin, daq_type = entry
        return AddChoice(kind=kind, plugin=plugin, title=self.title.text().strip(), daq_type=daq_type,
                         axis=self.axis.currentText() if kind == Kind.ACTUATOR and self.axis.count() else None,
                         slave_of=self.role.currentData() if kind != Kind.DEVICE else None,
                         connection_state=self.connection.saveState() if self.connection is not None else None,
                         open=self.open_box.isChecked())

    def ask(self) -> AddChoice | None:
        """Show the dialog: what was chosen, None if cancelled"""
        return self.choice() if self.exec() == QtWidgets.QDialog.DialogCode.Accepted else None
