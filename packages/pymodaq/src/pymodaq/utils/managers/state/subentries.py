from dataclasses import dataclass
from pathlib import Path

from pymodaq.control_modules.enums import MoveType
from pymodaq.control_modules.devices.connection import is_connection
from pymodaq.control_modules.devices.controller import Owner
from pymodaq.control_modules.move_utility_classes import HW_SETTINGS_KEY as ACTUATOR_SETTINGS_KEY
import time
from typing import Callable, TYPE_CHECKING, Union, Tuple

from qtpy import QtWidgets, QtCore
from serializall import SerializableFactory

from pymodaq_utils.config import GlobalConfig
from pymodaq_utils.enums import StrEnum
from pymodaq_utils.logger import get_module_name, set_logger
from pymodaq_utils.abstract import abstract_attribute

from pymodaq_data import DataToExport

from pymodaq_gui.utils.widgets import SpinBox
from pymodaq_gui.parameter.utils import Parameter, ParameterWithPath

from pymodaq.utils.data import DataActuator, DataToActuators

from pymodaq.utils.managers.modules.modules_manager import ModuleType
from pymodaq.utils.managers.state.utils import is_device_path
from pymodaq_utils.enums import StrEnum
from pymodaq.utils.managers.modules_manager import ModuleType
from pymodaq.extensions import ExtensionEnum
from pymodaq_gui.managers.settings.subentries import (
    SubEntryError,  # noqa
    SubEntry, SubEntryHandlerFactory,
    SubEntryHandler)


if TYPE_CHECKING:
    from pymodaq.utils.managers.state.utils import StateModel
    from pymodaq.control_modules.daq_move import DAQ_Move
    from pymodaq.control_modules.daq_viewer import DAQ_Viewer
    from pymodaq.dashboard import DashBoard
    from pymodaq.utils.managers.instruments.model import DeviceInstrument


ser_factory = SerializableFactory()
config = GlobalConfig()
logger = set_logger(get_module_name(__file__))

STATE_OWNER = Owner.STATE  # who moves the controls of a state while it is applied


def device_of(dashboard: 'DashBoard', title: str) -> 'DeviceInstrument | None':
    """The Dashboard's device titled *title*, if any"""
    return next((device for device in getattr(dashboard, 'devices', []) if device.title == title), None)


def stop_device(device: 'DeviceInstrument') -> None:
    """Call the ``stop`` action of each of the device's quantities declaring one (always allowed, whoever drives it)"""
    for item in device.items:
        device.controller.stop(item.name)


class StateSubEntryHandlerTypes(StrEnum):
    SETTINGS = 'StateSettings'
    ACTUATOR_VALUE = 'Actuator Value'
    INIT = 'Init. Module'
    WAIT = 'Waiting Time'
    STOP = 'Stop Module'
    STOP_ALL = 'Stop All Control Modules'
    STOP_EXTENSION = 'Stop Extension'
    STATE = 'State'


class StateSubEntryHandler(SubEntryHandler):

    write_ended = QtCore.Signal()  # a move it started is over, done or failed: the state may release its controls
    writing = False  # whether a move it started is under way, see write_ended

    def __init__(self,
                 model: 'StateModel',
                 settings: Parameter,
                 ind_subentry: int = None,
                 actuators: list[str] = None,
                 detectors: list[str] = None,
                 extensions: list[str] = None,
                 devices: list[str] = None,
                 dashboard: 'DashBoard' = None,
                 blocking: bool = True,
                 entry_folder: Path = None,
                 state_stack: tuple[str, ...] = (),
                 owner: str = STATE_OWNER,
                 **kwargs,
                 ):

        super().__init__(model, settings, ind_subentry=ind_subentry, **kwargs)
        # if True, ``executed_signal`` is emitted once the module has done what is asked (an actuator reached its
        # target, a module is initialized), otherwise right after having started it
        self.blocking = blocking
        self.actuators: list[str] = actuators if actuators is not None else []
        self.detectors: list[str] = detectors if detectors is not None else []
        self.extensions: list[str] = extensions if extensions is not None else []
        self.devices: list[str] = devices if devices is not None else []  # the titles of the Dashboard's devices
        self.dashboard = dashboard
        # folder of the state files and names of the states being applied (from the outermost one), for the
        # sub-entries referring to other states
        self.entry_folder = entry_folder
        self.state_stack = tuple(state_stack)
        self.owner = owner  # who moves the controls: the state, or the run applying it (a sequence)

    @property
    def modules_and_devices(self) -> list[str]:
        """What one opens, closes or stops: the legacy modules and the devices (a device's quantities go with it)"""
        quantities = {name for name in self.actuators + self.detectors if name.partition('/')[0] in self.devices}
        return [name for name in self.actuators + self.detectors if name not in quantities] + self.devices

    @staticmethod
    def get_module(entry: SubEntry, dashboard: 'DashBoard') -> Union['DAQ_Move', 'DAQ_Viewer']:
        """ Get the Module on which the settings will be applied

        To be reimplemented
        """
        return dashboard.modules_manager.get_mod_from_name(entry.module_name, ModuleType.Control)



@SubEntryHandlerFactory.register_handler()
class StateSettingsEntryHandler(StateSubEntryHandler):

    handler_name = StateSubEntryHandlerTypes.SETTINGS
    use_dialog = False

    def execute_subentry(self, entry: SubEntry, dashboard: 'DashBoard'):
        """ Execute the given subentry

        In general, should get first the module on which the settings will be applied
        Then apply the Settings subentry to this module

        Examples
        --------
        module = self.get_module(entry, *args, **kwargs)
        module.settings.child(*entry.setting.path).setValue(entry.setting.value())
        """
        if is_device_path(entry.setting.path):  # a device's settings: its controller's
            device = device_of(dashboard, entry.module_name)
            if device is None:
                raise SubEntryError(f'No device {entry.module_name} in the Dashboard')
            settings = device.controller.settings
            setting = settings.child(*entry.setting.path[3:])
            if is_connection(setting):  # an older state: a connection setting is the experiment's now
                logger.warning(f'The state sets {"/".join(entry.setting.path[3:])} of {entry.module_name}, a '
                               f'connection setting: left as the experiment has it')
                self.executed_signal.emit(self._ind_subentry)
                return
        else:
            settings = self.get_module(entry, dashboard).settings
        settings.child(*entry.setting.path[3:]).setValue(entry.setting.value())
        self.executed_signal.emit(self._ind_subentry)


@SubEntryHandlerFactory.register_handler()
class ActuatorValueSubEntryHandler(StateSubEntryHandler):

    handler_name = StateSubEntryHandlerTypes.ACTUATOR_VALUE

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

        self.position: DataActuator | None = None  # where the actuator ended, once written

    def setup_widgets(self):
        self.actuator_cb = QtWidgets.QComboBox()
        self.actuator_cb.addItems(self.actuators)
        self.value_sb = SpinBox(suffix=self.get_units_from_module_name(self.actuators[0]),
                                siPrefix=True)
        self.actuator_cb.currentTextChanged.connect(self.update_suffix_in_dialog)

        self.widget.layout().addWidget(self.actuator_cb)
        self.widget.layout().addWidget(self.value_sb)

    def get_units_from_module_name(self, actuator_name: str):

        module = self.dashboard.modules_manager.get_mod_from_name(actuator_name, ModuleType.Actuator)
        if module is not None:
            units = module.get_unit_to_display(module.units)
        else:
            mods_settings = [group.child('name').value() for
                             group in self.settings.child(ModuleType.Actuator).children()]
            actuator_settings = self.settings.child(ModuleType.Actuator).children()[
                mods_settings.index(actuator_name)]
            units = actuator_settings.child(ACTUATOR_SETTINGS_KEY, 'units').value()
        return units

    def update_suffix_in_dialog(self, actuator_name: str):
        self.value_sb.setOpts(suffix=self.get_units_from_module_name(actuator_name))

    def get_subentry_from_dialog(self) -> SubEntry:
        return SubEntry(
            self.handler_name,
            self.actuator_cb.currentText(),
            setting=ParameterWithPath(
                parameter=Parameter.create(
                    title='Actuator Value',
                    name=''.join(self.handler_name.split(' ')),
                    type='float',
                    value=self.value_sb.value(),
                    suffix=self.value_sb.opts['suffix'],
                    siPrefix=True),
            path=()))

    def execute_subentry(self, entry: SubEntry, dashboard: 'DashBoard'):
        """ Move the actuator (a legacy module, or a device's control by its key) through the ModulesManager's
        channel interface, as the state's owner: done once it settled (``move_done_signal`` for a legacy module).
        A discrete control's value is the index of its target in its values."""
        manager = dashboard.modules_manager
        module = manager.get_mod_from_name(entry.module_name, ModuleType.Actuator)
        if module is None:
            raise SubEntryError(f'No actuator {entry.module_name} in the Dashboard')
        if not module.initialized_state:
            raise SubEntryError('Could not move an actuator that is not initialized')
        units = entry.setting.parameter.opts.get('suffix', None) or module.units
        dwa = DataActuator(entry.module_name, data=entry.setting.parameter.value(), units=units)
        self.writing = True
        self._reported = False  # whether the state was told this sub-entry is over (executed or failed)
        manager.write(DataToExport('state', data=[dwa]), self._on_written, owner=self.owner,
                      timeout_s=config('pymodaq', 'actuator', 'polling_timeout_s'))
        if not self.blocking and not self._reported:  # started: the state goes on
            self._report()

    def _report(self, error: SubEntryError | None = None) -> None:
        self._reported = True
        if error is None:
            self.executed_signal.emit(self._ind_subentry)
        else:
            self.execution_failed.emit(error)

    def _on_written(self, positions: DataToExport, failed: dict) -> None:
        self.writing = False
        if len(positions) > 0:
            self.position = positions[0]
        message = '; '.join(f'{key}: {reason}' for key, reason in failed.items())
        if not self._reported:  # the state waits for this move (blocking), or it failed at once
            self._report(SubEntryError(f'Could not move {message}', self._ind_subentry) if failed else None)
        elif failed:  # the state went on without it
            logger.warning(f'Could not move {message}')
        self.write_ended.emit()


@SubEntryHandlerFactory.register_handler()
class InitSubEntryHandler(StateSubEntryHandler):
    handler_name = StateSubEntryHandlerTypes.INIT

    def setup_widgets(self):
        self.control_module_cb = QtWidgets.QComboBox()
        self.control_module_cb.addItems(self.modules_and_devices)
        self.init_cb = QtWidgets.QCheckBox()

        self.widget.layout().addWidget(self.control_module_cb)
        self.widget.layout().addWidget(self.init_cb)

    def get_subentry_from_dialog(self) -> SubEntry:

        module_name = self.control_module_cb.currentText()
        module_type = ModuleType.Actuator if module_name in self.actuators else ModuleType.Detector
        return SubEntry(
            self.handler_name,
            module_name,
            setting=ParameterWithPath(
                parameter=Parameter.create(title='Control Module Init Value',
                                           name=''.join(self.handler_name.split(' ')),
                                           type='bool',
                                           value=True if self.init_cb.checkState() ==
                                                         QtCore.Qt.CheckState.Checked else False,
                                                   )))

    def execute_subentry(self, entry: SubEntry, dashboard: 'DashBoard'):
        """ Execute the given subentry """
        self._entry = entry
        self._dashboard = dashboard
        device = device_of(dashboard, entry.module_name)
        if device is not None:
            return self._init_device(device, entry.setting.value())
        module = self.get_module(entry, dashboard)
        if module.initialized_state == entry.setting.value():
            raise SubEntryError(
                f'The {entry.module_name} module is already '
                f'{"initialized" if module.initialized_state else "uninitialized"}')
        try:
            if self.blocking:
                module.init_signal.connect(self._on_module_initialization)
            module.init_hardware_ui(entry.setting.value())
            if not self.blocking:
                self.executed_signal.emit(self._ind_subentry)
        except Exception as e:
            self.execution_failed.emit(SubEntryError(str(e),
                              self._ind_subentry))

    def _init_device(self, device: 'DeviceInstrument', do_init: bool) -> None:
        """Open or close a device, done on its controller's ``device_status``"""
        if device.initialized == do_init:
            raise SubEntryError(f'The {device.title} device is already {"open" if do_init else "closed"}')
        if self.blocking:
            def on_status(connected: bool, _info: str) -> None:
                device.controller.device_status.disconnect(on_status)
                if connected == do_init:
                    self.executed_signal.emit(self._ind_subentry)
                else:
                    self.execution_failed.emit(SubEntryError(f'Could not {"open" if do_init else "close"} '
                                                             f'{device.title}', self._ind_subentry))
            device.controller.device_status.connect(on_status)
        device.initialize(do_init)
        if not self.blocking:
            self.executed_signal.emit(self._ind_subentry)

    def _on_module_initialization(self, initialized: bool):
        module = self.get_module(self._entry, self._dashboard)
        module.init_signal.disconnect(self._on_module_initialization)
        if initialized != self._entry.setting.value():
            self.execution_failed.emit(SubEntryError('Could not initialize the module',
                              self._ind_subentry))
        else:
            self.executed_signal.emit(self._ind_subentry)


@SubEntryHandlerFactory.register_handler()
class WaitSubEntryHandler(StateSubEntryHandler):
    handler_name = StateSubEntryHandlerTypes.WAIT

    def setup_widgets(self):
        label = QtWidgets.QLabel('Waiting Time:')
        self.wait_time_sb = SpinBox(suffix='s', siPrefix=True)
        self.wait_time_sb.setValue(0.1)

        self.widget.layout().addWidget(label)
        self.widget.layout().addWidget(self.wait_time_sb)

    def get_subentry_from_dialog(self) -> SubEntry:

        return SubEntry(
            self.handler_name,
            str(ModuleType.NONE),
            setting=ParameterWithPath(
                parameter=Parameter.create(title='Waiting Time',
                                           name=''.join(self.handler_name.split(' ')),
                                           type='float',
                                           value=self.wait_time_sb.value(),
                                           suffix='s',
                                           siPrefix=True,
                                           )))

    def execute_subentry(self, entry: SubEntry, dashboard: 'DashBoard'):
        """ Execute the given subentry """
        QtCore.QTimer.singleShot(int(entry.setting.value() * 1000),
                                 self._on_wait_time_done)

    def _on_wait_time_done(self):
        self.executed_signal.emit(self._ind_subentry)


@SubEntryHandlerFactory.register_handler()
class StopSubEntryHandler(StateSubEntryHandler):
    handler_name = StateSubEntryHandlerTypes.STOP

    def setup_widgets(self):
        label = QtWidgets.QLabel('Stop Module:')
        self.module_cb = QtWidgets.QComboBox()
        self.module_cb.addItems(self.modules_and_devices)
        self.stop_bool = QtWidgets.QCheckBox()
        self.stop_bool.setChecked(True)
        self.widget.layout().addWidget(label)
        self.widget.layout().addWidget(self.module_cb)
        self.widget.layout().addWidget(self.stop_bool)

    def get_subentry_from_dialog(self) -> SubEntry:
        return SubEntry(
            self.handler_name,
            self.module_cb.currentText(),
            setting=ParameterWithPath(
                parameter=Parameter.create(
                    title='Stop Module',
                    name=''.join(self.handler_name.split(' ')),
                    type='bool',
                    value=self.stop_bool.checkState() == QtCore.Qt.CheckState.Checked),
            path=()))

    def execute_subentry(self, entry: SubEntry,
                         dashboard: 'DashBoard'):
        """ Stop a legacy module, or every quantity of a device (its declared ``stop`` actions) """
        device = device_of(dashboard, entry.module_name)
        module = device if device is not None else self.get_module(entry, dashboard)
        if module is None or not (device.initialized if device is not None else module.initialized_state):
            self.execution_failed.emit(SubEntryError(f'Could not stop {entry.module_name}: not initialized',
                                                     self._ind_subentry))
            return
        try:
            if device is not None:
                stop_device(device)
            else:
                module.stop_module()
            self.executed_signal.emit(self._ind_subentry)
        except Exception as e:
            self.execution_failed.emit(SubEntryError(str(e),
                                       self._ind_subentry
                                       ))


@SubEntryHandlerFactory.register_handler()
class StopAllSubEntryHandler(StateSubEntryHandler):
    handler_name = StateSubEntryHandlerTypes.STOP_ALL

    def setup_widgets(self):
        label = QtWidgets.QLabel('Stop All Modules:')
        self.stop_bool = QtWidgets.QCheckBox()
        self.stop_bool.setChecked(True)
        self.widget.layout().addWidget(label)
        self.widget.layout().addWidget(self.stop_bool)

    def get_subentry_from_dialog(self) -> SubEntry:
        return SubEntry(
            self.handler_name,
            ModuleType.NONE.value,
            setting=ParameterWithPath(
                parameter=Parameter.create(
                    title='Stop All Control Modules',
                    name=''.join(self.handler_name.split(' ')),
                    type='bool',
                    value=self.stop_bool.checkState() == QtCore.Qt.CheckState.Checked),
            path=()))

    def execute_subentry(self, entry: SubEntry,
                         dashboard: 'DashBoard'):
        """ Execute the given subentry """
        try:
            for module in dashboard.actuators_modules + dashboard.detector_modules:  # the legacy ones
                if module.initialized_state:
                    module.stop_module()
            for device in dashboard.devices:
                if device.initialized:
                    stop_device(device)
            self.executed_signal.emit(self._ind_subentry)
        except Exception as e:
            self.execution_failed.emit(SubEntryError(str(e),
                                                     self._ind_subentry))


@SubEntryHandlerFactory.register_handler()
class StopExtensionSubEntryHandler(StateSubEntryHandler):
    handler_name = StateSubEntryHandlerTypes.STOP_EXTENSION

    def setup_widgets(self):
        label = QtWidgets.QLabel('Stop Extension:')
        self.extension_cb = QtWidgets.QComboBox()
        self.extension_cb.addItems(self.extensions)
        self.stop_bool = QtWidgets.QCheckBox()
        self.stop_bool.setChecked(True)
        self.widget.layout().addWidget(label)
        self.widget.layout().addWidget(self.extension_cb)
        self.widget.layout().addWidget(self.stop_bool)

    def get_subentry_from_dialog(self) -> SubEntry:
        return SubEntry(
            self.handler_name,
            self.extension_cb.currentText(),
            setting=ParameterWithPath(
                parameter=Parameter.create(
                    title='Stop Extension',
                    name=''.join(self.handler_name.split(' ')),
                    type='bool',
                    value=self.stop_bool.checkState() == QtCore.Qt.CheckState.Checked),
            path=()))

    def execute_subentry(self, entry: SubEntry,
                         dashboard: 'DashBoard'):
        """ Execute the given subentry """
        try:
            if ExtensionEnum(entry.module_name) in dashboard.extensions:
                dashboard.extensions[ExtensionEnum(entry.module_name)].stop()
            self.executed_signal.emit(self._ind_subentry)
        except Exception as e:
            self.execution_failed.emit(SubEntryError(str(e),
                              self._ind_subentry))


@SubEntryHandlerFactory.register_handler()
class StateEntryHandler(StateSubEntryHandler):
    """ Apply another state of the same experiment: the state including it is a composite one

    The included state is applied as it is saved (its own sequential/parallel and blocking options), by a
    :class:`~pymodaq.utils.managers.state.state_runner.StateRunner`. The sub-entry is over when the included state
    is (waiting for its modules or not, as it is saved), and failed if one of the sub-entries of the included state
    did.
    """

    handler_name = StateSubEntryHandlerTypes.STATE

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._runner = None

    @property
    def writing(self) -> bool:
        return self._runner is not None and self._runner.writing

    def available_states(self) -> list[str]:
        """ The states that can be included: all the ones of the experiment, but the ones being applied"""
        if self.entry_folder is None:
            return []
        return [path.stem for path in sorted(Path(self.entry_folder).glob('*.state'))
                if path.stem not in self.state_stack]

    def setup_widgets(self):
        label = QtWidgets.QLabel('Include the state:')
        self.state_cb = QtWidgets.QComboBox()
        self.state_cb.addItems(self.available_states())

        self.widget.layout().addWidget(label)
        self.widget.layout().addWidget(self.state_cb)

    def get_subentry_from_dialog(self) -> SubEntry:
        return SubEntry(
            self.handler_name,
            str(ModuleType.NONE),
            setting=ParameterWithPath(
                parameter=Parameter.create(title='State',
                                           name=''.join(self.handler_name.split(' ')),
                                           type='str',
                                           value=self.state_cb.currentText())))

    def execute_subentry(self, entry: SubEntry, dashboard: 'DashBoard'):
        """ Execute the given subentry """
        from pymodaq.utils.managers.state.state_runner import StateRunner, read_state_file

        name = entry.setting.value()
        if name in self.state_stack:
            raise SubEntryError(f'The state {name} includes itself: '
                                f'{" > ".join(self.state_stack + (name,))}')
        if self.entry_folder is None:
            raise SubEntryError(f'Cannot find the state {name}: the folder of the states is unknown')
        folder = Path(self.entry_folder)
        path = folder.joinpath(f'{name}.state')
        if path.parent.resolve() != folder.resolve():  # a state of the experiment, not a file from elsewhere
            raise SubEntryError(f'The included state {name} is not a state of the experiment')
        if not path.is_file():
            raise SubEntryError(f'The included state {name} does not exist')
        try:
            parallel, blocking, subentries = read_state_file(path)
        except Exception as e:  # unreadable file: a failure of this sub-entry, not an exception of the caller
            raise SubEntryError(f'Could not read the included state {name}: {e}')

        # The sub-entry is over when the included state is, whatever the way the state including it waits for its
        # modules: the included state has its own options, and its sub-entries are not started yet when this one is.
        self._runner = StateRunner(
            subentries, SubEntryHandlerFactory(), self.model, self.settings,
            actuators=self.actuators, detectors=self.detectors, extensions=self.extensions,
            devices=self.devices, dashboard=dashboard, blocking=blocking, parallel=parallel,
            state_name=name, entry_folder=self.entry_folder, state_stack=self.state_stack, owner=self.owner)
        self._runner.finished.connect(self._on_state_applied)
        self._runner.write_ended.connect(self.write_ended)
        self._runner.start()

    def _on_state_applied(self):
        failures = self._runner.failures
        if failures:
            name = self._runner.state_name
            self.execution_failed.emit(SubEntryError(
                f'{len(failures)} sub-entries of the included state {name} failed', self._ind_subentry))
        else:
            self.executed_signal.emit(self._ind_subentry)


if __name__ == '__main__':
    import sys
    from pymodaq_gui.qt_utils import mkQApp

    class MockModel:
        def add_data(self, index, data: SubEntry):
            print(data)

        def rowCount(self):
            return 1

    factory = SubEntryHandlerFactory()

    app = mkQApp('SpecialEntry')

    special_entry = factory.get_subentry_handler('wait_time')(MockModel(), None)
    special_entry.show_dialog()

    # Run application
    sys.exit(app.exec())


