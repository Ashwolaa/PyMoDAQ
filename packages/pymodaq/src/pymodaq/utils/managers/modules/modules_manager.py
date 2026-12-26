from contextlib import contextmanager
from functools import partial
import itertools
import warnings
import numpy as np
from typing import List, Union, TYPE_CHECKING, Optional, Sequence, Callable, Any, Iterator, Mapping, cast

from pymodaq.control_modules.enums import MoveType
from pymodaq.control_modules.viewer_utility_classes import HW_SETTINGS_KEY as DETECTOR_SETTINGS_KEY

from qtpy.QtCore import QObject, Signal, Slot, QThread, QTimer
from qtpy import QtWidgets


from pymodaq.utils.managers.modules.utils import ModuleType
from pymodaq.utils.managers.modules.quantity_modules import QuantityActuator, QuantityDetector, QuantityModule
from pymodaq.utils.managers.modules.channel_hub import ChannelHub, Reading
from pymodaq.utils.managers.modules.sources import LegacyViewerSource, Source
from pymodaq_utils.enums import enum_checker, StrEnum
from pymodaq_utils.logger import set_logger, get_module_name
from pymodaq_utils.config import GlobalConfig as Config

from pymodaq_data.data import DataToExport, DataSource, DataDim, DataWithAxes

from pymodaq_gui.parameter import Parameter
from pymodaq_gui.managers.parameter_manager import ParameterManager
from pymodaq_gui.utils import Dock
from pymodaq_gui.messenger import messagebox

from pymodaq.utils.data import DataActuator, DataToActuators

if TYPE_CHECKING:
    from pymodaq.control_modules.daq_viewer import DAQ_Viewer
    from pymodaq.control_modules.daq_move import DAQ_Move

logger = set_logger(get_module_name(__file__))
config = Config()

NO_ANSWER = 'no answer in time'  # why a channel is missing from a read or write that timed out




class ModulesManagerParam(StrEnum):
    """ Names of the top-level children of ModulesManager.settings

    Use these rather than hardcoding the matching string literal when accessing
    `ModulesManager.settings.child(...)` from outside this class, so a future rename here is
    a type-checkable/greppable break instead of a silent KeyError at runtime (as happened when
    GrabElt was copied in referencing settings children that no longer existed).
    """
    PROBE_DETECTORS = 'probe_detectors'
    PROBE_ACTUATORS = 'probe_actuators'
    DETECTORS = 'detectors'
    ACTUATORS = 'actuators'
    PROBE_DETECTORS_RESULTS = 'probe_detectors_results'
    PROBE_ACTUATORS_RESULTS = 'probe_actuators_results'


class ModulesManager(QObject, ParameterManager):
    """Class to manage DAQ_Viewers and DAQ_Moves with UI to select some

    Easier to connect control modules signals to slots, test, ...

    Parameters
    ----------
    detectors: list of DAQ_Viewer
    actuators: list of DAQ_Move
    selected_detectors: list of DAQ_Viewer
        sublist of detectors
    selected_actuators: list of DAQ_Move
        sublist of actuators
    """
    settings_name = 'ModulesManagerSettings'
    modules_added_signal = Signal()
    modules_removed_signal = Signal()
    detectors_changed = Signal(list)
    actuators_changed = Signal(list)
    det_done_signal = Signal(DataToExport)  # dte here contains DataWithAxes
    move_done_signal = Signal(DataToExport)  # dte here contains DataActuators
    move_failed_signal = Signal(str, str)  # title of the actuator whose move failed (exception of its plugin), message
    ownership_lost = Signal(list, str, str)  # (keys, previous owner, new owner): a forced takeover of a claim
    timeout_signal = Signal(list)  # list of titles of the modules whose origin wasn't found among
                                    # the received responses (see grab_data/move_actuators)

    params = [
        {'title': "Probe detectors", 'name': ModulesManagerParam.PROBE_DETECTORS.value,
         'type': 'action_led', 'value': False},
        {'title': "Probe actuators", 'name': ModulesManagerParam.PROBE_ACTUATORS.value,
         'type': 'action_led', 'value': False},

        {'title': 'Detectors', 'name': ModulesManagerParam.DETECTORS.value, 'type': 'itemselect', 'checkbox': True},
        {'title': 'Actuators', 'name': ModulesManagerParam.ACTUATORS.value, 'type': 'itemselect', 'checkbox': True},

        # Probe results live in their own group, not nested under the probe buttons above,
        # so they render below the selection lists instead of pushing them out of view.
        {'title': 'Probed detector data', 'name': ModulesManagerParam.PROBE_DETECTORS_RESULTS.value,
         'type': 'group', 'children': []},
        {'title': 'Probed actuator positions', 'name': ModulesManagerParam.PROBE_ACTUATORS_RESULTS.value,
         'type': 'group', 'children': []},
    ]

    def __init__(self,
                 detectors: Optional[Sequence['DAQ_Viewer']] = None,
                 actuators: Optional[Sequence['DAQ_Move']] = None,
                 selected_detectors: Optional[Sequence['DAQ_Viewer']] = None,
                 selected_actuators: Optional[Sequence['DAQ_Move']] = None,
                 parent_name: str = '',
                 hub: Optional[ChannelHub] = None,
                 **kwargs: Any) -> None:
        self.parent_name = parent_name
        self.hub = hub if hub is not None else ChannelHub.get()  # the readings and sources, shared in the process
        self._followed_sources: set[int] = set()  # the sources whose ownership_lost this manager relays
        # the self-detaching callback waiting for its move/grab (one per type of module), see _auto_forgetting:
        # module type -> (wrapper, disconnect_modules)
        self._pending_auto_forgetting: dict[ModuleType, tuple[Callable[..., Any], bool]] = {}
        QObject.__init__(self)
        ParameterManager.__init__(self)
        if detectors is None:
            detectors = []
        if actuators is None:
            actuators = []
        if selected_detectors is None:
            selected_detectors = []
        if selected_actuators is None:
            selected_actuators = []


        for mod in selected_actuators:
            assert mod in actuators
        for mod in selected_detectors:
            assert mod in detectors

        # None until the first grab / move, which sets them before they are used
        self.det_done_datas: DataToExport = None  # type: ignore[assignment]
        self.det_done_flag = False
        self.move_done_positions: DataToExport = None  # type: ignore[assignment]
        self.move_done_flag = False
        self.move_failed = False  # True when a move of the selected actuators failed (see move_failed_signal)

        # sigActivated emits the param itself (ActionLedParameter.activate()), but neither
        # handler takes any argument, so Qt drops it -- same as any other zero-arg slot.
        self.settings.child(ModulesManagerParam.PROBE_DETECTORS).sigActivated.connect(self.probe_detectors)
        self.settings.child(ModulesManagerParam.PROBE_ACTUATORS).sigActivated.connect(self.probe_actuators)

        self._detectors: list['DAQ_Viewer'] = []
        self._actuators: list['DAQ_Move'] = []

        self._requests: dict[int, '_Request'] = {}  # pending reads and writes, by token
        self._grab_token: Optional[int] = None  # the pending grab of the old API (grab_data...), None if none
        self._move_token: Optional[int] = None  # the pending move of the old API (move_actuators...), None if none
        self._tokens = itertools.count(1)

        self.actuators_connected = False
        self.detectors_connected = False

        self.set_actuators(list(actuators), list(selected_actuators))
        self.set_detectors(list(detectors), list(selected_detectors))

        self.detectors_timeout_timer = QTimer()
        self.detectors_timeout_timer.setSingleShot(True)
        self.detectors_timeout_timer.timeout.connect(self._on_detectors_timeout)

        self.actuators_timeout_timer = QTimer()
        self.actuators_timeout_timer.setSingleShot(True)
        self.actuators_timeout_timer.timeout.connect(self._on_actuators_timeout)

    def on_hardware_initialization(self, do_init: bool, module: Union['DAQ_Move', 'DAQ_Viewer']) -> None:
        """ Bypass method during initialization to assert whether a Master of some slave module already exists

        If a master module with the same id is already initialized, the slave module shares its controller and
        thread. The module is then initialized (or closed) according to *do_init*.

        Parameters
        ----------
        do_init: bool
            True to initialize the hardware of the module, False to close it
        module: DAQ_Move or DAQ_Viewer
            The control module whose hardware is about to be initialized
        """
        if not module.master:
            for other_module in self.modules_all:
                if other_module.initialized_state and other_module.id == module.id and other_module.master:
                    # the controller_and_thread of a control module is always set by its constructor
                    module.controller_and_thread.controller = other_module.controller_and_thread.controller  # type: ignore[union-attr]
                    module.controller_and_thread.thread = other_module.controller_and_thread.thread  # type: ignore[union-attr]
                    break
        module.init_hardware(do_init)

    def get_random_id(self) -> int:
        """ get a random *id* not already used by a module"""
        ids = [mod.id for mod in self.modules_all]
        id = np.random.randint(1, 1000)
        while id in ids:
            id = np.random.randint(1, 1000)
        return id

    @property
    def actuator_timeout(self) -> float:
        """Timeout (in seconds) while waiting for the actuators to reach their target positions (from the config)"""
        return config('pymodaq', 'actuator', 'polling_timeout_s')

    @property
    def detector_timeout(self) -> float:
        """Timeout (in milliseconds) while waiting for the detectors to send their data (from the config)"""
        return config('pymodaq', 'viewer', 'timeout')

    def enable_modules(self, enable: bool = True) -> None:
        """Enable or disable the controls of all the control modules

        The status LED, the module name, the current value and the status bar stay enabled, as they only
        display information. The previous enabled state of the other actions is restored on enabling.
        """
        for module in self.modules_all:
            if module.ui is not None:
                module.ui.lock_user_actions(not enable)

    def __repr__(self) -> str:
        try:
            return f'ModulesManager of "{self.parent_name}" with control modules: {self.get_names(self.modules_all)}'
        except AttributeError:
            return f'ModulesManager of "{self.parent_name}"'

    def show_only_control_modules(self, show: bool) -> None:
        """Hide (True) or show (False) the probing actions and results of the settings"""
        self.settings.child(ModulesManagerParam.PROBE_DETECTORS.value).show(not show)
        self.settings.child(ModulesManagerParam.PROBE_ACTUATORS.value).show(not show)
        self.settings.child(ModulesManagerParam.PROBE_DETECTORS_RESULTS.value).show(not show)
        self.settings.child(ModulesManagerParam.PROBE_ACTUATORS_RESULTS.value).show(not show)

    @classmethod
    def get_names(cls, modules: Union[Sequence[Union['DAQ_Move', 'DAQ_Viewer']], 'DAQ_Move', 'DAQ_Viewer']
                  ) -> list[str]:
        """Get the titles of a list of Control Modules

        Parameters
        ----------
        modules: list of DAQ_Move and/or DAQ_Viewer
            A single module is also accepted

        Returns
        -------
        list of str
            The title of each module
        """
        if not hasattr(modules, '__iter__'):
            modules = [modules]  # type: ignore[list-item]
        return [mod.title for mod in modules]  # type: ignore[union-attr]

    def get_mods_from_names(self, names: Sequence[str], mod: Union[ModuleType, str] = ModuleType.Detector
                            ) -> List[Union['DAQ_Move', 'DAQ_Viewer']]:
        """Getter of a list of given modules from their name (title)

        The names that do not match any module are ignored.

        Parameters
        ----------
        names: list of str
        mod: ModuleType or str
            either ModuleType.Detector for DAQ_Viewer modules or ModuleType.Actuator for DAQ_Move modules
            (the 'det' and 'act' strings are also accepted, for backward compatibility)
        """
        mods = []
        for name in names:
            d = self.get_mod_from_name(name, mod)
            if d is not None:
                mods.append(d)
        return mods

    def get_mod_from_name(self, name: str, mod: Union[ModuleType, str] = ModuleType.Detector
                          ) -> Union['DAQ_Move', 'DAQ_Viewer', None]:
        """Getter of a given module from its name (title)

        Returns None is no control module with this name exists

        Parameters
        ----------
        name: str
        mod: ModuleType or str
            either ModuleType.Detector for DAQ_Viewer modules or ModuleType.Actuator for DAQ_Move modules
            (the 'det' and 'act' strings are also accepted, for backward compatibility)
        """
        if mod == ModuleType.Detector or mod == 'det':  #backcompat when comparing to 'det'
            modules = self._detectors
        elif mod == ModuleType.Actuator or mod == 'act':
            modules = self._actuators
        elif mod == ModuleType.Control:
            modules = self._actuators + self._detectors
        else:
            return None

        if name in self.get_names(modules):
            return modules[self.get_names(modules).index(name)]
        else:
            logger.warning(f'No detector with this name: {name}')
            return None

    def add_modules(self, modules: list[Union['DAQ_Move', 'DAQ_Viewer', QuantityActuator, QuantityDetector]]
                    ) -> None:
        """ Add new modules to the manager keeping the initial set of selected actuators or detectors

        A device's quantities (see :mod:`.quantity_modules`) are added as the control modules are: a control among
        the actuators, a measurement among the detectors.
        """
        actuators = [act for act in modules
                     if act.__class__.__name__ == 'DAQ_Move' or isinstance(act, QuantityActuator)]
        detectors = [det for det in modules
                     if det.__class__.__name__ == 'DAQ_Viewer' or isinstance(det, QuantityDetector)]

        self.set_actuators(self.actuators_all + actuators, self.actuators)
        self.set_detectors(self.detectors_all + detectors, self.detectors)
        logger.debug(f"New modules added to the ModulesManager: {modules}"
                     f"Total list is: {self.modules_name}")
        self.modules_added_signal.emit()


    def remove_modules(self, modules: Sequence[Any]) -> None:
        """Remove these modules from the manager (from the selection too), keeping the other selected ones"""
        gone = {id(mod) for mod in modules}
        self.set_actuators([mod for mod in self.actuators_all if id(mod) not in gone],
                           [mod for mod in self.actuators if id(mod) not in gone])
        self.set_detectors([mod for mod in self.detectors_all if id(mod) not in gone],
                           [mod for mod in self.detectors if id(mod) not in gone])
        self.modules_removed_signal.emit()

    def set_actuators(self, actuators: list['DAQ_Move'], selected_actuators: list['DAQ_Move']) -> None:
        """Populates actuators and the subset to be selected in the UI"""
        self._actuators = actuators
        self.settings.child(ModulesManagerParam.ACTUATORS).setValue(dict(all_items=self.get_names(actuators),
                                                       selected=self.get_names(selected_actuators)))
    def set_actuators_from_names(self, actuators: list[str], selected_actuators: list[str]) -> None:
        """Populates actuators and the subset to be selected in the UI from their names"""
        for act in actuators:
            assert act in self.actuators_name
        for act in selected_actuators:
            assert act in self.actuators_name
        self.settings.child(ModulesManagerParam.ACTUATORS).setValue(dict(all_items=actuators,
                                                       selected=selected_actuators))

    def set_detectors(self, detectors: list['DAQ_Viewer'], selected_detectors: list['DAQ_Viewer']) -> None:
        """Populates detectors and the subset to be selected in the UI"""
        self._detectors = detectors
        self.settings.child(ModulesManagerParam.DETECTORS).setValue(dict(all_items=self.get_names(detectors),
                                                       selected=self.get_names(selected_detectors)))

    def set_detectors_from_names(self, detectors: list[str], selected_detectors: list[str]) -> None:
        """Populates detectors and the subset to be selected in the UI from their names"""
        for det in detectors:
            assert det in self.detectors_name
        for det in selected_detectors:
            assert det in self.detectors_name
        self.settings.child(ModulesManagerParam.DETECTORS).setValue(dict(all_items=detectors,
                                                       selected=selected_detectors))

    @property
    def detectors(self) -> List['DAQ_Viewer']:
        """Get the list of selected detectors"""
        return self.get_mods_from_names(self.selected_detectors_name)

    @property
    def detectors_all(self)  -> List['DAQ_Viewer']:
        """Get/Set the list of all detectors"""
        return self._detectors

    @detectors_all.setter
    def detectors_all(self, detectors: List['DAQ_Viewer']) -> None:
        self.set_detectors(detectors, [])

    @property
    def actuators(self) -> List['DAQ_Move']:
        """Get the list of selected actuators"""
        return self.get_mods_from_names(self.selected_actuators_name, mod=ModuleType.Actuator)

    @property
    def actuators_all(self) -> list['DAQ_Move']:
        """Get the list of all actuators"""
        return self._actuators

    @actuators_all.setter
    def actuators_all(self, actuators: List['DAQ_Move']) -> None:
        self.set_actuators(actuators, [])

    @property
    def modules(self) -> List[Union['DAQ_Move', 'DAQ_Viewer']]:
        """Get the list of detectors and actuators"""
        return self.detectors + self.actuators

    @property
    def modules_all(self) -> List[Union['DAQ_Move', 'DAQ_Viewer']]:
        """Get the list of all detectors and actuators"""
        return self.detectors_all + self.actuators_all

    @property
    def modules_name(self) -> list[str]:
        return [mod.title for mod in self.modules_all]

    @property
    def Ndetectors(self) -> int:
        """Get the number of selected detectors"""
        return len(self.detectors)

    @property
    def Nactuators(self) -> int:
        """Get the number of selected actuators"""
        return len(self.actuators)

    @property
    def detectors_name(self) -> List[str]:
        """Get all the names of the detectors"""
        return self.settings.child(ModulesManagerParam.DETECTORS).value()['all_items']

    @property
    def selected_detectors_name(self) -> List[str]:
        """Get/Set the names of the selected detectors"""
        return self.settings.child(ModulesManagerParam.DETECTORS).value()['selected']

    @selected_detectors_name.setter
    def selected_detectors_name(self, detectors: Sequence[str]) -> None:
        if set(detectors).issubset(self.detectors_name):
            self.settings.child(ModulesManagerParam.DETECTORS).setValue(dict(all_items=self.detectors_name,
                                                           selected=detectors))

    @property
    def actuators_name(self) -> List[str]:
        """Get all the names of the actuators"""
        return self.settings.child(ModulesManagerParam.ACTUATORS).value()['all_items']

    @property
    def selected_actuators_name(self) -> List[str]:
        """Get/Set the names of the selected actuators"""
        return self.settings.child(ModulesManagerParam.ACTUATORS).value()['selected']

    @selected_actuators_name.setter
    def selected_actuators_name(self, actuators: Sequence[str]) -> None:
        if set(actuators).issubset(self.actuators_name):
            self.settings.child(ModulesManagerParam.ACTUATORS).setValue(dict(all_items=self.actuators_name,
                                                           selected=actuators))

    def value_changed(self, param: Parameter) -> None:
        """Clear the probed results and emit detectors_changed / actuators_changed when a selection changes"""
        if param.name() == 'detectors':
            # Previously probed channels no longer reflect the current selection
            self.settings.child(ModulesManagerParam.PROBE_DETECTORS_RESULTS).clearChildren()
            self.detectors_changed.emit(param.value()['selected'])

        elif param.name() == 'actuators':
            self.settings.child(ModulesManagerParam.PROBE_ACTUATORS_RESULTS).clearChildren()
            self.actuators_changed.emit(param.value()['selected'])

    @contextmanager
    def _probing(self, connect: Callable[..., Any], timeout_handler: Callable[[List[str]], Any]) -> Iterator[None]:
        """Shared connect/timeout-watch/disconnect scaffold around a probe action.

        Both get_det_data_list (grab_data) and probe_actuators (move_actuators) bracket
        their actual hardware call the same way: connect modules, watch timeout_signal for
        a reply, always disconnect both afterwards. Only what happens *inside* differs.

        Parameters
        ----------
        connect: Callable[[bool], Any]
            connect_detectors or connect_actuators
        timeout_handler: Callable[[List[str]], Any]
            _on_detector_probe_timeout or _on_actuator_probe_timeout
        """
        connect()
        self.timeout_signal.connect(timeout_handler)
        try:
            yield
        finally:
            self.timeout_signal.disconnect(timeout_handler)
            connect(False)

    def probe_detectors(self) -> DataToExport:
        """Do a snap of selected detectors, to populate the Detectors panel's result tree
        (probe_detectors_results) and return the data"""

        if len(self.detectors) == 0:
            return DataToExport(name=__class__.__name__, control_module='DAQ_Viewer')  # type: ignore[name-defined]

        with self._probing(self.connect_detectors, self._on_detector_probe_timeout):
            datas: DataToExport = self.grab_data(Naverage=1)
            logger.debug(f'Acquired: {datas.get_full_names()}')

            results = self.settings.child(ModulesManagerParam.PROBE_DETECTORS_RESULTS)
            results.clearChildren()

            data_children = []
            for data_dim in DataDim.names():
                data_from_dim = datas.get_data_from_dim(data_dim)
                if len(data_from_dim) != 0:
                    data_children.append(
                        {'title': data_dim, 'name': data_dim, 'type': 'group', 'children':[
                            {'title': dwa.origin, 'name': dwa.get_full_name(), 'type': 'str',
                             'value': dwa.name, 'readonly': True} for dwa in data_from_dim
                        ]})
            results.addChildren(data_children)
        return datas

    def get_det_data_list(self) -> DataToExport:
        """Deprecated alias for probe_detectors(), kept for backward compatibility."""
        warnings.warn(
            "get_det_data_list() is deprecated, use probe_detectors() instead",
            DeprecationWarning, stacklevel=2,
        )
        return self.probe_detectors()

    def _report_probe_timeout(self, probe_param_name: str, kind: str, missing_modules: List[str]) -> None:
        """ Reset the probe button's LED and report which modules failed to answer, by name """
        self.settings.child(probe_param_name).setValue(False)
        messagebox(text=f"The following {kind}(s) did not respond in time:\n"
                        + "\n".join(missing_modules))

    def _on_detector_probe_timeout(self, missing_modules: List[str]) -> None:
        self._report_probe_timeout('probe_detectors', 'detector', missing_modules)

    def _on_actuator_probe_timeout(self, missing_modules: List[str]) -> None:
        self._report_probe_timeout('probe_actuators', 'actuator', missing_modules)

    def get_probed_data_full_names(self, dim: Optional[Union[DataDim, str]] = None) -> List[str]:
        """Return full names (origin/name) of probed data, optionally filtered by dim.

        Parameters
        ----------
        dim: str, optional
            One of 'Data0D', 'Data1D', 'Data2D', 'DataND'. If None, all dims are returned.

        Returns
        -------
        list of str
        """
        names = []
        dim_enum = enum_checker(DataDim, dim) if dim is not None else None
        for det_param in self.settings.child(ModulesManagerParam.PROBE_DETECTORS_RESULTS.value).children():
            if dim_enum is None or det_param.name() == dim_enum.name:
                names.extend([child.name() for child in det_param.children()])
        return names

    def _grab_data(self, check_do_override: bool = True, Naverage: Optional[int] = None, **kwargs: Any) -> None:
        """One grab of the selected detectors, through :meth:`read`: ``det_done_signal`` follows
        (:meth:`_on_grabbed`), or ``timeout_signal`` with the detectors that did not answer"""
        self.det_done_datas = None  # type: ignore[assignment]  # the det_done slot steps aside while this grab answers (see det_done)
        self._received_data = 0
        self.det_done_flag = False
        self.settings.child(ModulesManagerParam.PROBE_DETECTORS).setValue(self.det_done_flag)
        self._grab_token = -1  # pending until _on_grabbed, which may run before read() returns
        token = self.read(self.selected_detectors_name, self._on_grabbed,
                          check_do_override=check_do_override, naverage=Naverage, grab_kwargs=kwargs)
        if self._grab_token == -1:
            self._grab_token = token

    def _on_grabbed(self, data: DataToExport, missing: dict) -> None:
        self._grab_token = None
        self.det_done_datas = DataToExport(name=__class__.__name__, control_module='DAQ_Viewer',  # type: ignore[name-defined]
                                           data=list(data))
        if missing:  # refused or not in time: reported as missing, as a detector that did not answer
            self.timeout_signal.emit(list(missing))
            logger.error('Timeout Fired during waiting for data to be acquired from: '
                         + ', '.join(f'{key} ({why})' for key, why in missing.items()))
            self._forget_pending_callback(ModuleType.Detector)
            return
        self.det_done_flag = True
        self.settings.child(ModulesManagerParam.PROBE_DETECTORS).setValue(self.det_done_flag)
        self.det_done_signal.emit(self.det_done_datas)

    def overridden_detectors(self, selected: Sequence[str]) -> list[str]:
        """The detectors a selected DataMixer triggers itself: grabbing them would grab them twice, and a run must
        not claim them (the DataMixer's own read would then wait for the run, which waits for the DataMixer)"""
        if 'DataMixer' not in selected:
            return []
        return cast('DAQ_Viewer', self.get_mod_from_name('DataMixer', ModuleType.Detector)).settings.child(
            DETECTOR_SETTINGS_KEY, 'overridden_detectors').opts['limits']

    def _arm_callback(self, timeout_timer: QTimer, interval_ms: float, done_signal: Signal,
                      callback: Callable, connect_modules: Callable[[bool], Any],
                      do_connect_modules: bool):
        """ Shared preamble: watch `done_signal` for `callback`, connecting the underlying modules first if asked.
        The request (read/write) times out by itself: `timeout_timer` is not started any more. """
        done_signal.connect(callback)
        if do_connect_modules:
            connect_modules(True)

    def _auto_forgetting(self, callback: Callable[[DataToExport], Any], module_type: ModuleType,
                         disconnect_modules: bool) -> Callable[[DataToExport], Any]:
        """ Wrap `callback` so forget_callback is called on its behalf, right before it runs.

        The wrapper, not `callback`, is what is connected to the done signal. It calls forget_callback with its own
        reference (the connected one), so it disconnects itself right before running `callback`.
        If the move/grab times out the wrapper never runs: the manager then forgets it itself (see
        _forget_pending_callback).
        """
        def _wrapped(dte: DataToExport):
            self._pending_auto_forgetting.pop(module_type, None)
            self.forget_callback(_wrapped, module_type=module_type,
                                 disconnect_modules=disconnect_modules)
            callback(dte)
        self._pending_auto_forgetting[module_type] = (_wrapped, disconnect_modules)
        return _wrapped

    def grab_data_with_callback(self,
                                check_do_override: bool = True,
                                Naverage: Optional[int] = None,
                                callback: Optional[Callable[[DataToExport], Any]] = None,
                                do_connect_modules: bool = True,
                                detach_after_callback: bool = True,
                                **kwargs: Any) -> None:
        """Do a single grab of the selected detectors and return immediately

        The callback is called with a DataToExport holding the data of all the selected detectors when the last one
        has answered. If a detector does not answer in time (config viewer/timeout), the callback is not called and
        the timeout_signal is emitted.

        Parameters
        ----------
        check_do_override: bool
            See grab_data
        Naverage: int, optional
            If provided, overrides each detector's own Naverage setting
        callback: callable, optional
            Connected to det_done_signal, it stays connected unless detach_after_callback is True: call
            forget_callback yourself when it has been called (or on a timeout)
        do_connect_modules: bool
            If True the selected detectors are connected to the manager (see connect_detectors), forget_callback
            disconnects them
        detach_after_callback: bool
            If True (default), forget_callback is called on your behalf right before callback runs

        See Also
        --------
        forget_callback, grab_data
        """
        if callback is not None:
            if detach_after_callback:
                callback = self._auto_forgetting(callback, ModuleType.Detector, do_connect_modules)
            self._arm_callback(self.detectors_timeout_timer, self.detector_timeout,
                               self.det_done_signal, callback, self.connect_detectors,
                               do_connect_modules)
        self._grab_data(check_do_override, Naverage, **kwargs)

    def _forget_pending_callback(self, module_type: ModuleType) -> None:
        """ After a timeout, the self-detaching callback (detach_after_callback=True) waiting for this type of
        modules will never run: disconnect it (and the modules) so that it does not fire on a later grab/move """
        pending = self._pending_auto_forgetting.pop(module_type, None)
        if pending is not None:
            self.forget_callback(pending[0], module_type=module_type, disconnect_modules=pending[1])

    def _on_detectors_timeout(self) -> None:
        missing_detectors = self.get_missing_detectors()
        self.timeout_signal.emit(missing_detectors)
        logger.error('Timeout Fired during waiting for data to be acquired from: '
                     f'{", ".join(missing_detectors)}')
        self._forget_pending_callback(ModuleType.Detector)

    def _on_actuators_timeout(self) -> None:
        missing_actuators = self.get_missing_actuators()
        self.timeout_signal.emit(missing_actuators)
        logger.error('Timeout Fired during waiting for data to be acquired from: '
                     f'{", ".join(missing_actuators)}')
        self._forget_pending_callback(ModuleType.Actuator)

    def grab_data(self, check_do_override: bool = True, Naverage: Optional[int] = None,
                  **kwargs: Any) -> DataToExport:
        """Do a single grab of connected and selected detectors, and wait for it (deprecated: prefer
        grab_data_with_callback, or read: this waits in a processEvents loop)

        Parameter
        ---------
        check_do_override: bool
            If this is True the signal emission to the DAQ_Viewers will be conditionned to the status of their internal
            override_grab_from_extension attribute
        Naverage: int, optional
            If provided, overrides each detector's own Naverage setting. Useful for probing data shape without averaging.
        """

        self._grab_data(check_do_override=check_do_override, Naverage=Naverage, **kwargs)
        while self._grab_token is not None:  # the request answers, or times out, by itself
            QtWidgets.QApplication.processEvents()
            QThread.msleep(10)
        return self.det_done_datas

    # ── Channels: the interface extensions use, by key (see sources.py) ──────────────────────────────

    def source_of(self, key: str) -> tuple[Source, str]:
        """The source answering for the channel *key* (the hub's, shared), and the channel's name in it. Raises
        KeyError for a key that is not one of this manager's modules' titles"""
        module = next((mod for mod in self.modules_all if mod.title == key), None)
        if module is None:
            raise KeyError(f'No channel {key}')
        source = self.hub.source(module, actuator=any(module is act for act in self._actuators))
        if id(source) not in self._followed_sources:
            self._followed_sources.add(id(source))
            source.ownership_lost.connect(self.ownership_lost)
        return source, module.name if isinstance(module, QuantityModule) else module.title

    def _by_source(self, keys: Sequence[str]) -> tuple[dict[Source, list[str]], list[str]]:
        """*keys* grouped by source (names in it), and the unknown ones"""
        grouped: dict[Source, list[str]] = {}
        unknown = []
        for key in keys:
            try:
                source, name = self.source_of(key)
            except KeyError:
                unknown.append(key)
                continue
            grouped.setdefault(source, []).append(name)
        return grouped, unknown

    def position_keys(self, keys: Sequence[str]) -> list[str]:
        """The channels to :meth:`read` to know where the actuators *keys* are: its readback for a device's control
        that has one (its plugin may not answer for the control itself), the actuator's own key otherwise"""
        return [source.position_key(name) for source, name in map(self.source_of, keys)]

    def read(self, keys: Sequence[str], on_done: Callable[[DataToExport, dict], Any],
             owner: Optional[str] = None, timeout_s: Optional[float] = None, check_do_override: bool = True,
             policy: str = 'next', naverage: Optional[int] = None, grab_kwargs: Optional[dict] = None) -> int:
        """Read the channels *keys* once: each source is asked once, for all its channels (one plugin read per
        device, one grab per legacy detector). Returns the request's token.

        *on_done(data, missing)* is called exactly once: *data* holds every reading (a legacy detector's: all its
        data), *missing* maps each key that did not answer to why - refused, failed, or not in time
        (:data:`NO_ANSWER`, after *timeout_s*, by default the detectors' timeout). A late answer completes nothing.

        A channel driven by someone else (claimed by another owner) is read passively: nothing is triggered, the
        owner's next reading answers (see :class:`~.channel_hub.ChannelHub`). With *check_do_override*, so are the
        detectors a selected DataMixer triggers itself.

        With *policy* ``'latest'``, nothing is triggered nor waited for: each channel answers at once with the
        hub's latest reading of it, missing if it has none.

        *naverage* overrides the legacy detectors' own Naverage; *grab_kwargs* go with their grab command.
        """
        request = self._start_request(on_done, DataToExport('read', control_module='DAQ_Viewer'),
                                      timeout_s if timeout_s is not None else self.detector_timeout / 1000)
        grouped, unknown = self._by_source(keys)
        request.failed.update({key: 'unknown channel' for key in unknown})
        request.waiting = {source.key(name) for source, names in grouped.items() for name in names}
        if policy == 'latest':
            for key in list(request.waiting):
                reading = self.hub.latest(key)
                if reading is None:
                    self._on_missing(request.token, key, 'no reading yet')
                else:
                    self._on_reading(request.token, key, reading)
            self._finish_if_done(request)
            return request.token
        overridden = set(self.overridden_detectors(keys)) if check_do_override else set()
        for source, names in grouped.items():
            passive = [name for name in names
                       if source.owner_of(name) not in (None, owner) or source.title in overridden]
            for name in passive:  # someone else triggers it: its next reading answers
                key = source.key(name)
                request.cancel.append(self.hub.wait_next(key, partial(self._on_reading, request.token, key)))
            triggered = [name for name in names if name not in passive]
            if not triggered:
                continue

            def answered(readings: dict, missing: dict, source=source, token=request.token) -> None:
                self._on_read(token, source, readings, missing)
            if isinstance(source, LegacyViewerSource):
                request.cancel.append(partial(source.forget, answered))
                source.read_step(triggered, answered, owner=owner, naverage=naverage, **(grab_kwargs or {}))
            else:
                source.read_step(triggered, answered, owner=owner)
        self._finish_if_done(request)
        return request.token

    def _on_reading(self, token: int, key: str, reading: Reading) -> None:
        """A passive read's (or a latest read's) answer, from the hub"""
        request = self._requests.get(token)
        if request is None or key not in request.waiting:
            return
        request.data.append(reading.data)
        request.waiting.discard(key)
        self._finish_if_done(request)

    def _on_missing(self, token: int, key: str, why: str) -> None:
        request = self._requests.get(token)
        if request is None or key not in request.waiting:
            return
        request.failed[key] = why
        request.waiting.discard(key)
        self._finish_if_done(request)

    def _on_read(self, token: int, source: Source, readings: dict, missing: dict) -> None:
        request = self._requests.get(token)
        if request is None:
            return  # timed out: a late answer completes nothing
        for name, data in readings.items():
            request.data.append(data)
            request.waiting.discard(source.key(name))
        for name, message in missing.items():
            request.failed[source.key(name)] = message
            request.waiting.discard(source.key(name))
        self._finish_if_done(request)

    def write(self, positions: DataToExport, on_done: Callable[[DataToExport, dict], Any],
              mode: Union[MoveType, str] = MoveType.ABS, owner: Optional[str] = None,
              timeout_s: Optional[float] = None, from_reading: bool = False) -> int:
        """Write each position of *positions* to the control named by its ``name`` (its key). Returns the
        request's token.

        *on_done(positions, failed)* is called exactly once, when every control is done - settled for a device,
        ``move_done_signal`` for a ``DAQ_Move`` - or failed: *positions* holds where each one ended, *failed* maps
        each key that did not get there to why (refused, failed, or not in time: *timeout_s*, by default the
        actuators' timeout: :data:`NO_ANSWER`).

        With *from_reading*, a relative position starts from the last reading of the control's readback, if it has one,
        rather than from its target (see :meth:`~pymodaq.control_modules.devices.data_device.DataDevice.target`).
        """
        request = self._start_request(on_done, DataToExport('write', control_module='DAQ_Move'),
                                      timeout_s if timeout_s is not None else self.actuator_timeout)
        targets = []
        for dact in positions:
            try:
                targets.append((dact.name, dact, *self.source_of(dact.name)))
            except KeyError:
                request.failed[dact.name] = 'unknown channel'
        request.waiting = {key for key, *_ in targets}  # all of them before any answers, even synchronously
        for key, dact, source, name in targets:
            def done(position: DataActuator, key=key, token=request.token) -> None:
                self._on_write(token, key, position=position)

            def failed(message: str, key=key, token=request.token) -> None:
                self._on_write(token, key, message=message)
            try:
                source.write(name, dact, done, failed, mode=MoveType(mode), owner=owner, from_reading=from_reading)
            except Exception as e:  # a source raising is a failed write, not one escaping mid-group
                self._on_write(request.token, key, message=str(e))
        self._finish_if_done(request)
        return request.token

    def _on_write(self, token: int, key: str, position: Optional[DataActuator] = None,
                  message: Optional[str] = None) -> None:
        request = self._requests.get(token)
        if request is None or key not in request.waiting:
            return
        request.waiting.discard(key)
        if position is not None:
            request.data.append(position)
        else:
            request.failed[key] = message or 'failed'
        self._finish_if_done(request)

    def _start_request(self, on_done: Callable, data: DataToExport, timeout_s: float) -> '_Request':
        request = _Request(next(self._tokens), on_done, data)
        request.timer = QTimer(self)
        request.timer.setSingleShot(True)
        request.timer.timeout.connect(lambda token=request.token: self._on_request_timeout(token))
        request.timer.start(int(timeout_s * 1000))
        self._requests[request.token] = request
        return request

    def _on_request_timeout(self, token: int) -> None:
        request = self._requests.get(token)
        if request is None:
            return
        for key in request.waiting:
            request.failed[key] = NO_ANSWER
        request.waiting.clear()
        for cancel in request.cancel:  # passive reads still waiting, legacy grabs still expected
            cancel()
        self._finish_if_done(request)

    def _finish_if_done(self, request: '_Request') -> None:
        if request.waiting or request.token not in self._requests:
            return
        del self._requests[request.token]
        request.timer.stop()
        request.timer.deleteLater()  # one timer per request, gone with it
        request.on_done(request.data, request.failed)

    def claim(self, keys: Sequence[str], owner: str, force: bool = False) -> 'Claim':
        """Make *owner* the one triggering the channels *keys* during a run; returns the :class:`Claim` to release
        (a context manager, releasing even when the run raises).

        All or nothing. A device refuses a channel another owner holds (OwnershipError naming it) unless *force*,
        which takes it over: the previous owner gets ``ownership_lost``. A legacy module is only warned about.
        Raises KeyError for an unknown key.
        """
        grouped, unknown = self._by_source(keys)
        if unknown:
            raise KeyError(f'No channel {", ".join(unknown)}')
        claimed: list[tuple[Source, list[str]]] = []
        try:
            for source, names in grouped.items():
                source.claim(names, owner, force=force)
                claimed.append((source, names))
        except Exception:
            for source, names in claimed:
                source.release(names, owner)
            raise
        return Claim(claimed, owner)

    def owner_of(self, key: str) -> Optional[str]:
        """Who triggers the channel *key* now, None if nobody claimed it"""
        source, name = self.source_of(key)
        return source.owner_of(name)

    def start_acquisition(self, keys: Sequence[str], owner: Optional[str] = None,
                          period_ms: Optional[Mapping[str, Optional[float]]] = None) -> dict[str, str]:
        """Acquire each channel of *keys* continuously, until :meth:`stop_acquisition`: a device's quantity is polled
        by *owner* every *period_ms[key]* ms (from the end of a reading to the next; by default the config's
        ``device_window/grab_period_ms``), and stops with *owner*'s claim; a legacy detector grabs with its own
        settings. Readings reach :meth:`listen`'s callbacks. Returns {key: why} for the channels not started (unknown,
        refused: driven or acquired by another owner)"""
        default = float(config('pymodaq', 'device_window', 'grab_period_ms'))
        periods = period_ms or {}

        def period_of(key: str) -> float:
            period = periods.get(key)
            return default if period is None else period
        return self._each_channel(keys, lambda source, name, key: source.start_acquisition(
            name, period_of(key), owner=owner))

    def stop_acquisition(self, keys: Sequence[str], owner: Optional[str] = None) -> dict[str, str]:
        """Stop acquiring each channel of *keys* (see :meth:`start_acquisition`). Returns {key: why} for the channels
        not stopped (unknown, refused: another owner's acquisition)"""
        return self._each_channel(keys, lambda source, name, key: source.stop_acquisition(name, owner=owner))

    def _each_channel(self, keys: Sequence[str], do: Callable[[Source, str, str], Any]) -> dict[str, str]:
        failed: dict[str, str] = {}
        for key in keys:
            try:
                source, name = self.source_of(key)
                do(source, name, key)
            except Exception as e:  # reported, not raised: the others go on
                failed[key] = str(e)
        return failed

    def listen(self, key: str, callback: Callable[[Any], Any], whole: bool = False) -> Callable[[], None]:
        """Call *callback(data)* with every reading of the channel *key*, whoever triggered it (passive: it triggers
        nothing), once per data (a legacy detector's reading holds several), or, if *whole*, once per reading with a
        DataToExport holding all its data. The data is shared: read-only. Returns the function that stops it."""
        self.source_of(key)  # an unknown key raises; the source feeds the hub from now on

        def receive(reading: Reading) -> None:
            data = reading.data.data if isinstance(reading.data, DataToExport) else [reading.data]
            if whole:
                callback(DataToExport(key, data=list(data)))
                return
            for dwa in data:
                callback(dwa)
        return self.hub.listen(key, receive)

    def module_title_of(self, dwa: DataWithAxes) -> str:
        """The title of the module that sent *dwa*

        A control module stamps its title as the ``origin`` of its data (a detector sends one data per channel, each
        named differently). A device's quantity sends data from ``origin`` the device, ``name`` the quantity: its
        title is the data's full name.
        """
        full_name = dwa.get_full_name()
        if full_name in self._quantity_titles():
            return full_name
        return dwa.origin

    @property
    def legacy_actuators_all(self) -> list:
        """The control modules (DAQ_Move) among the actuators, a device's quantities left out"""
        return [mod for mod in self.actuators_all if not isinstance(mod, QuantityModule)]

    @property
    def legacy_detectors_all(self) -> list:
        """The control modules (DAQ_Viewer) among the detectors, a device's quantities left out"""
        return [mod for mod in self.detectors_all if not isinstance(mod, QuantityModule)]

    def _quantity_titles(self) -> set[str]:
        return {mod.title for mod in self.modules_all if isinstance(mod, (QuantityActuator, QuantityDetector))}

    def get_missing_detectors(self) -> list[str]:
        """The selected detectors that did not answer, matched on the title of the module that sent each data
        (see :meth:`module_title_of`)"""
        received = {self.module_title_of(dwa) for dwa in self.det_done_datas}
        return [det_title for det_title in self.selected_detectors_name if det_title not in received]

    def get_missing_actuators(self) -> list[str]:
        """The selected actuators that did not answer, matched on the title of the module that sent each
        position (see :meth:`module_title_of`)"""
        received = {self.module_title_of(dwa) for dwa in self.move_done_positions}
        return [act_title for act_title in self.selected_actuators_name if act_title not in received]

    def grab_datas(self, **kwargs: Any) -> DataToExport:
        """ For back compatibility but use self.grab_data"""
        return self.grab_data(**kwargs)

    def connect_actuators(self, connect: bool = True, slot: Optional[Callable[..., Any]] = None,
                          signal: str = 'move_done') -> None:
        """Connect the selected actuators signal to a given or default slot

        Parameters
        ----------
        connect: bool
            if True, connect the selected actuators, if False disconnect the selected actuators (the ones that are
            not selected anymore are not touched: disconnect before changing the selection)
        slot: builtin_function_or_method
            method or function the chosen signal will be connected to
            if None, then the default move_done slot is used
        signal: str
            What kind of signal is to be used:

            * 'move_done' will connect the `move_done_signal` to the slot
            * 'current_value' will connect the 'current_value_signal' to the slot

        See Also
        --------
        :meth:`move_done`
        """
        default_slot = slot is None
        if default_slot:
            slot = self.move_done
        if connect:
            for sig in [mod.move_done_signal if signal == 'move_done' else mod.current_value_signal
                        for mod in self.actuators]:
                sig.connect(slot)
            if default_slot and signal == 'move_done':
                for mod in self.actuators:
                    if hasattr(mod, 'move_failed_signal'):
                        mod.move_failed_signal.connect(self._on_module_move_failed)

        else:

            for sig in [mod.move_done_signal if signal == 'move_done' else mod.current_value_signal
                        for mod in self.actuators]:
                try:
                    sig.disconnect(slot)
                except TypeError as e:
                    logger.error(str(e))
            if default_slot and signal == 'move_done':
                for mod in self.actuators:
                    try:
                        mod.move_failed_signal.disconnect(self._on_module_move_failed)
                    except (TypeError, AttributeError):
                        pass  # was not connected

        self.actuators_connected = connect

    def connect_detectors(self, connect: bool = True, slot: Optional[Callable[..., Any]] = None) -> None:
        """
        Connect selected DAQ_Viewers's grab_done_signal to the given slot

        Parameters
        ----------
        connect: bool
            if True, connect the selected detectors to the given slot (or default slot)
            if False, disconnect the selected detectors from it. The detectors that are not selected
            anymore are not touched: if the selection changed since they were connected, they stay connected.
            Disconnect before changing the selection.
        slot: method
            A method that should be connected, if None self.det_done is connected by default
        """

        if slot is None:
            slot = self.det_done

        if connect:
            for sig in [mod.grab_done_signal for mod in self.detectors]:
                sig.connect(slot)
        else:

            for sig in [mod.grab_done_signal for mod in self.detectors]:
                try:
                    sig.disconnect(slot)
                except TypeError as e:
                    # means the slot was not previously connected
                    logger.info(f'Could not disconnect grab signal from the {slot} slot', stacklevel=2)

        self.detectors_connected = connect

    def probe_actuators(self) -> None:
        """Open a single dialog to set target positions for all selected actuators, move them,
        then populate the Actuators panel's result tree (probe_actuators_results)"""
        actuators = self.actuators
        if not actuators:
            return

        dialog = QtWidgets.QDialog()
        dialog.setWindowTitle('Move actuators to target position')
        layout = QtWidgets.QVBoxLayout()
        form = QtWidgets.QFormLayout()

        spinboxes: dict[str, QtWidgets.QDoubleSpinBox] = {}
        for mod in actuators:
            spinbox = QtWidgets.QDoubleSpinBox()
            spinbox.setRange(-1e9, 1e9)
            spinbox.setDecimals(4)
            spinbox.setValue(mod._current_value.value())
            form.addRow(mod.title, spinbox)
            spinboxes[mod.title] = spinbox

        layout.addLayout(form)
        buttons = QtWidgets.QDialogButtonBox(
            QtWidgets.QDialogButtonBox.StandardButton.Ok |
            QtWidgets.QDialogButtonBox.StandardButton.Cancel,
        )
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        layout.addWidget(buttons)
        dialog.setLayout(layout)

        if dialog.exec() != QtWidgets.QDialog.DialogCode.Accepted:
            return

        dte_act = DataToExport('Actuators', control_module='DAQ_MOVE')
        for mod in actuators:
            dte_act.append(DataActuator(mod.title, data=spinboxes[mod.title].value()))

        with self._probing(self.connect_actuators, self._on_actuator_probe_timeout):
            self.move_actuators(dte_act)

        results = self.settings.child(ModulesManagerParam.PROBE_ACTUATORS_RESULTS)
        results.clearChildren()
        for dact in self.move_done_positions:
            results.addChild(
                {'title': dact.name, 'name': dact.name.replace(' ', '_'),
                 'type': 'float', 'value': dact.value(), 'readonly': True},
            )

    def test_move_actuators(self) -> None:
        """Deprecated alias for probe_actuators(), kept for backward compatibility."""
        warnings.warn(
            "test_move_actuators() is deprecated, use probe_actuators() instead",
            DeprecationWarning, stacklevel=2,
        )
        return self.probe_actuators()

    def connect_and_move_actuators(self, dte_act: DataToExport,
                                   mode: Union[MoveType, str] = MoveType.ABS,
                                   polling: bool = True,
                                   slot: Optional[Callable] = None,
                                   signal: str = 'move_done') -> DataToExport:
        """ Connect Actuators specified in the dte object and move them either absolute or relative to the
        given value

        Parameters
        ----------
        dte_act: DataToExport
            One DataActuator per actuator, named like the actuator. The actuators named in it become the selected ones
        mode: MoveType or str
            Absolute (default) or relative positioning
        polling: bool
            See move_actuators
        slot: callable, optional
            See connect_actuators
        signal: str
            See connect_actuators

        Returns
        -------
        DataToExport
            The positions reported by the actuators once the moves are done
        """
        self.selected_actuators_name = [dwa.name for dwa in dte_act]
        self.connect_actuators(True, slot=slot, signal=signal)

        dte = self.move_actuators(dte_act, mode=mode, polling=polling)
        self.connect_actuators(False)
        return dte

    def move_actuators_with_callback(self, dte_act: DataToExport | DataToActuators,
                                     mode: Union[MoveType, str] = MoveType.ABS,
                                     callback: Optional[Callable[[DataToExport], Any]] = None,
                                     do_connect_modules: bool = True,
                                     detach_after_callback: bool = True) -> None:
        """ Move actuators defined within a DataToExport to the value included in the DatActuators within

        The actuators named in dte_act become the selected ones. This method returns immediately and the callback is
        called with a DataToExport containing DataActuators when all the moves are done. If an actuator does not answer
        in time (config actuator/polling_timeout_s), the callback is not called and the timeout_signal is emitted.

        Parameters
        ----------
        dte_act: DataToExport or DataToActuators
            One DataActuator per actuator, named like the actuator. For a DataToActuators, its own mode is used.
        mode: MoveType or str
            Absolute (default) or relative positioning
        callback: callable, optional
            Connected to move_done_signal, it stays connected unless detach_after_callback is True: call
            forget_callback yourself when it has been called (or on a timeout)
        do_connect_modules: bool
            If True the selected actuators are connected to the manager (see connect_actuators), forget_callback
            disconnects them
        detach_after_callback: bool
            If True (default), forget_callback is called on your behalf right before callback runs

        See Also
        --------
        forget_callback, move_actuators
        """

        if isinstance(dte_act, DataToActuators):
            mode = dte_act.mode

        self.selected_actuators_name = [dwa.name for dwa in dte_act]
        if callback is not None:
            if detach_after_callback:
                callback = self._auto_forgetting(callback, ModuleType.Actuator, do_connect_modules)
            self._arm_callback(self.actuators_timeout_timer, self.actuator_timeout * 1000,
                               self.move_done_signal, callback, self.connect_actuators,
                               do_connect_modules)
        self._move_actuators(dte_act, mode=mode,)

    def forget_callback(self,
                        callback: Callable[..., Any],
                        module_type: ModuleType = ModuleType.Detector,
                        disconnect_modules: bool = True) -> None:
        """ to be called by the caller of self.move_actuators_with_callback or self.grab_data_with_callback
        in order to disconnect properly the callback


        Optionaly also disconnect each selected actuaor and/or detector to the inner method checking when each move/grab
        is done
        """
        if module_type == ModuleType.Detector or module_type==ModuleType.Control:
            if disconnect_modules:
                self.connect_detectors(False)
            try:
                self.det_done_signal.disconnect(callback)
            except TypeError:
                pass

        if module_type == ModuleType.Actuator or module_type == ModuleType.Control:
            if disconnect_modules:
                self.connect_actuators(False)
            try:
                self.move_done_signal.disconnect(callback)
            except TypeError:
                pass


    def _move_actuators(self, dte_act: DataToExport | DataToActuators,
                        mode: Union[MoveType, str] = MoveType.ABS) -> DataToExport:
        """Move the selected actuators through :meth:`write`: ``move_done_signal`` follows (:meth:`_on_moved`), or
        ``move_failed_signal`` per failed actuator, or ``timeout_signal`` with the ones that did not answer"""
        self.move_done_positions = DataToExport(name=__class__.__name__, control_module='DAQ_Move')  # type: ignore[name-defined]
        self.move_done_flag = False
        self.move_failed = False
        self.settings.child(ModulesManagerParam.PROBE_ACTUATORS).setValue(self.move_done_flag)

        if mode not in (MoveType.ABS, MoveType.REL):
            logger.error(f'Invalid positioning mode: {mode}')
            return self.move_done_positions
        if len(dte_act) != self.Nactuators:
            logger.error('Invalid number of positions compared to selected actuators')
            self.timeout_signal.emit(self.selected_actuators_name)  # none will move: reported at once
            self._forget_pending_callback(ModuleType.Actuator)
            return self.move_done_positions
        self._move_token = -1  # pending until _on_moved, which may run before write() returns
        token = self.write(dte_act, self._on_moved, mode=mode)
        if self._move_token == -1:
            self._move_token = token
        return self.move_done_positions

    def _on_moved(self, positions: DataToExport, failed: dict) -> None:
        self._move_token = None
        for position in positions:
            self.move_done_positions.append(position)
        refused = {key: why for key, why in failed.items() if why != NO_ANSWER}
        if refused:
            for key, why in refused.items():
                self._on_move_failed(key, why)
            return
        if failed:
            self.timeout_signal.emit(list(failed))
            logger.error(f'Timeout Fired during waiting for actuators to be moved: {", ".join(failed)}')
            self._forget_pending_callback(ModuleType.Actuator)
            return
        self.move_done_flag = True
        self.settings.child(ModulesManagerParam.PROBE_ACTUATORS).setValue(self.move_done_flag)
        self.move_done_signal.emit(self.move_done_positions)

    def move_actuators(self, dte_act: DataToExport,
                       mode: Union[MoveType, str] = MoveType.ABS,
                       polling: bool = True,
                       ) -> DataToExport:
        """Apply positions to each currently selected actuator. By default the mode is absolute.

        Deprecated with polling, you should use move_actuators_with_callback (or write) to avoid using a polling
        mechanism which uses Qt event loop processevents in a while loop. Without polling, ``move_done_signal`` follows
        once every actuator is done, without having to connect them (connect_actuators).

        Parameters
        ----------
        dte_act: DataToExport
            the DataToExport of position to apply. Its length must be equal to the number of selected actuators
        mode: MoveType or str
            either MoveType.ABS ('abs') for absolute positioning or MoveType.REL ('rel') for relative
        polling: bool (should not be used, prefer the callback version)
            if True will wait for the selected actuators to reach their target positions (they have to be
            connected to a method checking for the position and letting the programm know the move is done (default
            connection is the ``move_done`` method of this object)

        Returns
        -------
        DataToExport with the selected actuators's name as key and current actuators's value as value
        """

        self._move_actuators(dte_act, mode)

        if polling:
            while self._move_token is not None:  # the request answers, or times out, by itself
                QtWidgets.QApplication.processEvents()
                QThread.msleep(10)
        return self.move_done_positions

    def raise_actuator_timeout(self, module_name: str) -> None:
        """Placeholder, does nothing (to be overridden if needed)"""

    def reset_signals(self) -> None:
        """Set the move and grab done flags, and end the polling loops of move_actuators and grab_data (the pending
        requests still answer, unseen)"""
        self._grab_token = self._move_token = None
        self.move_done_flag = True
        self.det_done_flag = True

    def order_positions(self, positions: DataToExport) -> DataToExport:
        """ Reorder the content of the DataToExport given the order of the selected actuators"""
        by_title = {self.module_title_of(dwa): dwa for dwa in positions}
        pos = DataToExport('actuators')
        for act in self.selected_actuators_name:
            pos.append(by_title[act] if act in by_title else positions.get_data_from_name(act))
        return pos

    @Slot(str, str)
    def _on_module_move_failed(self, title: str, message: str) -> None:
        """Slot connected to the move_failed_signal of the selected actuators (connect_actuators): steps aside while
        a move of this manager is pending, its request reporting the failure (_on_moved)"""
        if self._move_token is None:
            self._on_move_failed(title, message)

    def _on_move_failed(self, title: str, message: str) -> None:
        """Slot connected to the move_failed_signal of the selected actuators

        The move is not waited for anymore (no timeout will follow, the callback of a move with callback is forgotten)
        and move_failed_signal is emitted.
        """
        self.actuators_timeout_timer.stop()
        self.move_failed = True
        logger.error(f'The move of {title} failed: {message}')
        self._forget_pending_callback(ModuleType.Actuator)
        self.move_failed_signal.emit(title, message)

    def move_done(self, data_act: DataActuator) -> None:
        """Default slot connected to the move_done_signal of the selected actuators

        Store the position of an actuator and emit move_done_signal once all the selected actuators have answered.
        """
        if self._move_token is not None:
            return  # a move of this manager is pending: its request answers (_on_moved)
        try:
            # match on the module, not the name (see module_title_of)
            title = self.module_title_of(data_act)
            if title not in {self.module_title_of(dact) for dact in self.move_done_positions}:
                self.move_done_positions.append(data_act)

            if len(self.move_done_positions) == len(self.actuators):
                self.actuators_timeout_timer.stop()
                self.move_done_flag = True
                self.settings.child(ModulesManagerParam.PROBE_ACTUATORS).setValue(self.move_done_flag)
                self.move_done_signal.emit(self.move_done_positions)

        except Exception as e:
            logger.exception(str(e))

    def det_done(self, data: DataToExport) -> None:
        """Default slot connected to the grab_done_signal of the selected detectors

        Store the data of a detector and emit det_done_signal once all the selected detectors have answered.
        """
        if self._grab_token is not None:
            return  # a grab of this manager is pending: its request answers (_on_grabbed)
        if self.det_done_datas is not None:  # means that somehow data are not initialized so no further processing
            self._received_data += 1
            if len(data) != 0:
                self.det_done_datas.append(data)

            if self._received_data == len(self.detectors):
                self.detectors_timeout_timer.stop()
                self.det_done_flag = True
                self.settings.child(ModulesManagerParam.PROBE_DETECTORS).setValue(self.det_done_flag)
                self.det_done_signal.emit(self.det_done_datas)



class _Request:
    """A pending read or write of the ModulesManager"""

    def __init__(self, token: int, on_done: Callable, data: DataToExport) -> None:
        self.token = token
        self.on_done = on_done
        self.data = data
        self.waiting: set[str] = set()  # the keys still expected
        self.failed: dict[str, str] = {}  # key: why it did not answer
        self.cancel: list[Callable[[], None]] = []  # to call on a timeout: what still waits for this request
        self.timer: QTimer = None  # type: ignore[assignment]


class Claim:
    """What :meth:`ModulesManager.claim` returns: :meth:`release` it when the run ends or aborts, or use it as a
    context manager"""

    def __init__(self, claimed: list[tuple[Source, list[str]]], owner: str) -> None:
        self._claimed = claimed
        self.owner = owner

    @property
    def keys(self) -> list[str]:
        return [source.key(name) for source, names in self._claimed for name in names]

    def release(self) -> None:
        """Release what the owner still holds (harmless after a forced takeover, or twice)"""
        for source, names in self._claimed:
            source.release(names, self.owner)

    def __enter__(self) -> 'Claim':
        return self

    def __exit__(self, *_exc) -> None:
        self.release()


if __name__ == '__main__':
    import sys

    from pymodaq_gui.qt_utils import mkQApp

    from pymodaq.dashboard import create_load_dashboard


    app = mkQApp('ModulesManager')

    win, dashboard = create_load_dashboard()
    win.show()

    dashboard.experiment_manager.execute_entry()

    dashboard.modules_manager.settings_tree.show()

    dashboard.modules_manager.get_det_data_list()

    print(dashboard.modules_manager.get_probed_data_full_names())

    sys.exit(app.exec())
