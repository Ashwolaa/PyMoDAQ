"""What an experiment would load, read from its settings: for the Experiment dock, before loading it

:func:`experiment_summary` reads it, without importing any plugin; :class:`ExperimentPreview` shows it, for the
selected experiment only while it is not the loaded one (the dock's instruments show that one).
"""
from __future__ import annotations

from dataclasses import dataclass, field

from qtpy import QtCore, QtGui, QtWidgets

from pymodaq_gui.parameter import Parameter
from pymodaq_gui.utils.styling import ThemeColor, create_color
from pymodaq_utils.logger import get_module_name, set_logger

from pymodaq.control_modules.thread_commands import ControllerStatus
from pymodaq.utils.managers.experiment.devices import DEVICE_GROUP, ROW_NAMES
from pymodaq.utils.managers.modules.utils import ModuleType

logger = set_logger(get_module_name(__file__))

NOT_INSTALLED = 'plugin not installed'

__all__ = ['ExperimentPreview', 'InstrumentSummary', 'experiment_summary']

MAX_LINES = 12  # shown at once, the others by scrolling


@dataclass
class InstrumentSummary:
    """One instrument of an experiment, as its preview shows it"""

    title: str
    plugin: str  # 'DAQ_Move / Mock', 'DAQ2D / Mock', or a device's name
    controller_id: int | None = None
    opens: bool = True  # initialised when the experiment is loaded
    slave: bool = False
    master: str | None = None  # the title of the Master of a Slave, None if the experiment has none
    problem: str = ''  # why it cannot be loaded, if known
    rows: list[str] = field(default_factory=list)  # the rows a device shows


def _child_names(param: Parameter) -> list[str]:
    return [child.name() for child in param.children()]


def _legacy_summary(entry: Parameter, group: str) -> InstrumentSummary:
    from pymodaq.control_modules.instruments import ACTUATOR_NAMES, DET_TYPES

    name = entry['info', 'type']
    if group == ModuleType.Actuator.value:
        kind, installed = 'DAQ_Move', name in ACTUATOR_NAMES
    else:
        kind = entry['info', 'dim']
        installed = name in [plugin['name'] for plugin in DET_TYPES.get(kind, [])]
    return InstrumentSummary(title=entry['name'], plugin=f'{kind} / {name}', problem='' if installed else NOT_INSTALLED,
                             controller_id=entry['controller', 'controller_ID'], opens=entry['info', 'init'],
                             slave=entry['controller', 'controller_status'] != ControllerStatus.MASTER.value)


def _device_summary(entry: Parameter) -> InstrumentSummary:
    from pymodaq.control_modules.devices import discovery

    names = {row.name(): row.value() for row in entry.child(ROW_NAMES).children()} \
        if ROW_NAMES in _child_names(entry) else {}
    rows = [names.get(row.name()) or row.title() for row in entry.child('quantities').children() if row.value()]
    installed = entry['info', 'type'] in discovery.get_device_names()
    return InstrumentSummary(title=entry['name'], plugin=entry['info', 'type'], rows=rows,
                             problem='' if installed else NOT_INSTALLED,
                             controller_id=entry['info', 'controller_ID'], opens=entry['info', 'init'])


def experiment_summary(settings: Parameter) -> list[InstrumentSummary]:
    """The instruments of the experiment *settings*: its devices, then its legacy modules, each Master followed by
    its Slaves

    No plugin is imported: a plugin which is not installed is told so. An entry that cannot be read (made by hand,
    or by another version) is listed with the little that is known of it.
    """
    groups = _child_names(settings)
    devices, legacy = [], []
    for group, found in ((DEVICE_GROUP, devices), (ModuleType.Actuator.value, legacy),
                         (ModuleType.Detector.value, legacy)):
        if group not in groups:
            continue
        for entry in settings.child(group).children():
            try:
                found.append(_device_summary(entry) if group == DEVICE_GROUP else _legacy_summary(entry, group))
            except Exception as error:  # noqa: BLE001: a preview shows what it can
                logger.debug(f'{entry.name()} cannot be read: {error}')
                found.append(InstrumentSummary(title=entry.title(), plugin='', problem='cannot be read'))

    masters: dict[int | None, InstrumentSummary] = {}
    for module in legacy:
        if not module.slave:
            masters.setdefault(module.controller_id, module)
    ordered = []
    for module in legacy:
        if module.slave and module.controller_id in masters:
            continue  # listed after its Master
        ordered.append(module)
        if masters.get(module.controller_id) is module:
            for slave in legacy:
                if slave.slave and slave.controller_id == module.controller_id:
                    slave.master = module.title
                    ordered.append(slave)
    return devices + ordered


class ExperimentPreview(QtWidgets.QWidget):
    """The instruments of an experiment, read-only: see :meth:`show_experiment`"""

    def __init__(self, parent: QtWidgets.QWidget | None = None) -> None:
        super().__init__(parent)
        self.heading = QtWidgets.QLabel()
        self.heading.setWordWrap(True)
        self.tree = QtWidgets.QTreeWidget()
        self.tree.setHeaderLabels(['Instrument', 'Plugin', 'Controller', 'At load'])
        self.tree.setEditTriggers(QtWidgets.QAbstractItemView.EditTrigger.NoEditTriggers)
        self.tree.setSelectionMode(QtWidgets.QAbstractItemView.SelectionMode.NoSelection)
        self.tree.setFocusPolicy(QtCore.Qt.FocusPolicy.NoFocus)
        self.tree.setItemsExpandable(False)
        self.tree.setRootIsDecorated(False)
        self.tree.setSizePolicy(QtWidgets.QSizePolicy.Policy.Expanding, QtWidgets.QSizePolicy.Policy.Fixed)
        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(4, 0, 4, 4)
        layout.addWidget(self.heading)
        layout.addWidget(self.tree)

    def show_experiment(self, name: str, settings: Parameter) -> None:
        """Show what loading the experiment *name* would bring"""
        summary = experiment_summary(settings)
        self.tree.clear()
        for instrument in summary:
            self._add(instrument)
        problems = sum(bool(instrument.problem) for instrument in summary)
        if not summary:
            text = f'{name} is empty: it would load no instrument'
        elif problems:
            text = f'{name} would load ({problems} with a problem):'
        else:
            text = f'{name} would load:'
        self.heading.setText(text)
        self.tree.setVisible(bool(summary))
        for column in range(self.tree.columnCount()):
            self.tree.resizeColumnToContents(column)
        self._fit_height()

    def _add(self, instrument: InstrumentSummary) -> None:
        at_load = instrument.problem or ('opened' if instrument.opens else 'left closed')
        controller = '' if instrument.controller_id is None else str(instrument.controller_id)
        if instrument.slave:
            controller += f', Slave of {instrument.master}' if instrument.master else ', Slave without a Master'
        item = QtWidgets.QTreeWidgetItem([instrument.title, instrument.plugin, controller, at_load])
        if instrument.problem or (instrument.slave and not instrument.master):
            brush = QtGui.QBrush(create_color(ThemeColor.ORANGE))
            for column in range(self.tree.columnCount()):
                item.setForeground(column, brush)
        self.tree.addTopLevelItem(item)
        if instrument.rows:
            rows = QtWidgets.QTreeWidgetItem([f'Rows: {", ".join(instrument.rows)}'])
            item.addChild(rows)
            rows.setFirstColumnSpanned(True)
            item.setExpanded(True)

    def _fit_height(self) -> None:
        """As high as its lines, up to :data:`MAX_LINES`: the instruments below keep the room"""
        lines = sum(1 + self.tree.topLevelItem(index).childCount() for index in range(self.tree.topLevelItemCount()))
        line = max(self.tree.sizeHintForRow(0), self.fontMetrics().height() + 2)
        self.tree.setFixedHeight(self.tree.header().sizeHint().height() + line * min(lines, MAX_LINES)
                                 + 2 * self.tree.frameWidth() + 4)
