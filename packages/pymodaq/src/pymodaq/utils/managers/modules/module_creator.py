from pymodaq.utils.managers.modules import ModuleType
from pymodaq.utils.managers.modules.loader import ModuleLoader, PluginInfo
from pymodaq_utils.enums import StrEnum, enum_checker
import weakref
from functools import partial
from typing import TYPE_CHECKING, Callable

from qtpy import QtWidgets

from pymodaq_gui.utils import DockArea, Dock

from pymodaq.control_modules.daq_viewer_ui.viewer_selector import SelectedModule
from pymodaq.control_modules.enums import DAQTypesEnum
from pymodaq_utils.config import GlobalConfig as Config


from pymodaq.control_modules.daq_viewer import DAQ_Viewer
from pymodaq.control_modules.daq_move import DAQ_Move
from pymodaq.control_modules.move_utility_classes import UiType
from pymodaq_gui.utils.menu_utils import IterableMenu
from pymodaq.control_modules.instruments import DET_TYPES, ACTUATOR_TYPES, ACTUATOR_NAMES, find_actuator_class_from_name
from pymodaq_utils.logger import get_module_name, set_logger
from pymodaq_gui.utils.styling import ThemeColor


if TYPE_CHECKING:
    from pymodaq.dashboard import DashBoard

config = Config()
logger = set_logger(get_module_name(__file__))


class ModuleTypeInPath(StrEnum):
    ACTUATOR = 'Actuators:'
    DETECTOR = 'Detectors:'


ADD_MENU_TITLES = {ModuleTypeInPath.ACTUATOR: 'Add actuator', ModuleTypeInPath.DETECTOR: 'Add detector'}


def _ask_module_name(suggestion: str) -> str | None:
    name, ok = QtWidgets.QInputDialog.getText(None, 'Add', 'Name of the new module:', text=suggestion)
    return name if ok else None


def _tell(text: str) -> None:
    QtWidgets.QMessageBox.warning(None, 'Add', text)


def _confirm_remove_with_slaves(master: str, slaves: list[str]) -> bool:
    answer = QtWidgets.QMessageBox.question(
        None, 'Remove', f'{master} is the Master of {", ".join(slaves)}: they share its controller and cannot stay '
                        f'without it.\n\nRemove all {len(slaves) + 1}?',
        QtWidgets.QMessageBox.StandardButton.Yes | QtWidgets.QMessageBox.StandardButton.Cancel,
        QtWidgets.QMessageBox.StandardButton.Cancel)
    return answer == QtWidgets.QMessageBox.StandardButton.Yes


class ModuleCreator:

    def __init__(self, dashboard: 'DashBoard'):
        self.dashboard = dashboard
        self.module_loader: ModuleLoader = None
        self._loaders: list[ModuleLoader] = []  # all the loaders currently creating modules
        self.ask_name = _ask_module_name  # callable(suggestion) -> str | None (cancelled), replaceable (tests)
        self.tell = _tell  # callable(text), replaceable (tests)
        # callable(master title, slave titles) -> bool: remove them all, replaceable (tests)
        self.confirm_remove_with_slaves = _confirm_remove_with_slaves

    def _get_masters(self):
        return [mod.title for mod in self.dashboard.modules_manager.modules_all if mod.master]

    def build_add_menus(self, parent: QtWidgets.QWidget = None) -> list[IterableMenu]:
        """The menus adding an actuator and a detector (legacy modules), as Slaves of the Masters there are now:
        built again when the Masters change"""
        tree = build_menu_for_module_creation(self._get_masters())
        return [IterableMenu(title, tree[kind.value], parent=parent,
                             # looked up when triggered (not bound now): the path starts at the module type
                             callable=lambda _name, path, kind=kind: self._add_module((kind.value,) + tuple(path)))
                for kind, title in ADD_MENU_TITLES.items()]

    def create_menu_to_add_modules(self) -> dict:
        return build_menu_for_module_creation(self._get_masters())

    def _add_module(self, path: tuple[str]):
        path = list(path)
        if path[0] == ModuleTypeInPath.ACTUATOR.value:
            self._add_actuator(path[1:])
        else:
            self._add_detector(path[1:])

    def suggest_name(self, base: str) -> str:
        """*base*, numbered if a row or an instrument already has that name"""
        taken = self.dashboard.instruments_model.is_name_taken
        suggestion, index = base, 1
        while taken(suggestion):
            index += 1
            suggestion = f'{base}_{index}'
        return suggestion

    def name_problem(self, name: str) -> str | None:
        """Why *name* cannot be a new instrument's (a module's or a device's), None if it can"""
        name = name.strip()
        if not name:
            return 'A name is needed'
        if self.dashboard.instruments_model.is_name_taken(name):
            return f'{name!r} is already the name of a module or a row: a name must be unique'
        if '/' in name:
            return "A name cannot hold a '/'"
        return None

    def choose_name(self, base: str, refused: Callable[[str], str | None] = lambda name: None) -> str | None:
        """The name of an instrument the user adds: asked, with *base* as a suggestion (numbered if taken); a name
        already taken by a row or an instrument is refused, and so is one for which *refused* gives a reason. None
        if the user cancels."""
        taken = self.dashboard.instruments_model.is_name_taken
        suggestion = self.suggest_name(base)
        while True:
            name = self.ask_name(suggestion)
            if name is None:
                return None
            name = name.strip()
            reason = ('A name is needed' if not name else
                      f'{name!r} is already the name of a module or a row: a name must be unique' if taken(name) else
                      refused(name))
            if reason is None:
                return name
            self.tell(reason)
            suggestion = name or suggestion

    def _write_added(self, info: PluginInfo, modules: list) -> None:
        """A module the user added was created: an unsaved change of the loaded experiment"""
        if modules and self.dashboard.experiment_manager is not None:
            self.dashboard.experiment_manager.add_legacy_entry(info)

    def _controller_of(self, slave_of: str | None) -> tuple[object, int]:
        """The controller and ID a new module gets: its Master's if it is a Slave, none and a free ID otherwise"""
        if slave_of is None:
            return None, self.dashboard.modules_manager.get_random_id()
        master: DAQ_Move | DAQ_Viewer = self.dashboard.modules_manager.get_mod_from_name(
            slave_of, mod=ModuleType.Control)
        return master.controller_and_thread, master.id

    def add_legacy_actuator(self, class_name: str, title: str, axis: str | None = None, slave_of: str | None = None,
                     do_init: bool = True) -> None:
        """Add a legacy actuator of plugin *class_name*, titled *title* (free: see :meth:`name_problem`), on
        *axis*, the Slave of the Master titled *slave_of* if given; initialised if *do_init*. Written in the loaded
        experiment once created."""
        controller, id = self._controller_of(slave_of)
        info = PluginInfo(id=id, name=title, class_name=class_name, type=ModuleType.Actuator, settings=None,
                          is_master=slave_of is None, do_init=do_init, ui=None, daq_type=None,
                          controller=controller, axis_name=axis)
        self.load_created_modules([[info]], callback=partial(self._write_added, info))

    def add_legacy_detector(self, daq_type: str | DAQTypesEnum, class_name: str, title: str, slave_of: str | None = None,
                     do_init: bool = True) -> None:
        """Add a legacy detector of dimension *daq_type* (``'DAQ0D'``...) and plugin *class_name*, titled *title*,
        the Slave of the Master titled *slave_of* if given; initialised if *do_init*. Written in the loaded
        experiment once created."""
        controller, id = self._controller_of(slave_of)
        info = PluginInfo(id=id, name=title, class_name=class_name, type=ModuleType.Detector, settings=None,
                          is_master=slave_of is None, do_init=do_init, ui=None,
                          daq_type=enum_checker(DAQTypesEnum, daq_type), controller=controller)
        self.load_created_modules([[info]], callback=partial(self._write_added, info))

    def _add_actuator(self, path: list[str]):
        """From the old Add actuator menu's path: plugin, axis, Master or Slave of, its Master"""
        name = self.choose_name(path[0])
        if name is not None:
            self.add_legacy_actuator(path[0], name, axis=path[1] if path[1] != 'default_axis' else None,
                              slave_of=None if path[2] == 'Master' else path[3])

    def _add_detector(self, path: list[str]):
        """From the old Add detector menu's path: dimension, plugin, Master or Slave of, its Master"""
        name = self.choose_name(path[1])
        if name is not None:
            self.add_legacy_detector(path[0], path[1], name, slave_of=None if path[2] == 'Master' else path[3])

    def load_created_modules(self, modules_info: list[list[PluginInfo]],
                             callback: Callable = None, ):
        """ Load a list of a list of one Master + its Slaves using the ModuleLoader"""

        self.module_loader = ModuleLoader(self, modules_info)
        self.module_loader.all_instruments_added.connect(self.dashboard.modules_manager.add_modules)
        if callback is not None:
            self.module_loader.all_instruments_added.connect(callback)
        self.module_loader.start()

    def register_loader(self, loader: ModuleLoader):
        """Keep track of a loader creating modules (called by the loader itself)"""
        if loader not in self._loaders:
            self._loaders.append(loader)

    def unregister_loader(self, loader: ModuleLoader):
        """Forget a loader once it has handed over its modules (called by the loader itself)"""
        if loader in self._loaders:
            self._loaders.remove(loader)

    def stop_loading(self) -> list[DAQ_Move | DAQ_Viewer]:
        """Stop all ongoing loadings of modules

        Returns
        -------
        list of DAQ_Move or DAQ_Viewer: the modules created by the loaders but not yet added to the
        ModulesManager
        """
        modules = []
        for loader in self._loaders[:]:
            modules.extend(loader.stop())
            self.unregister_loader(loader)
        return modules

    def forget_callback(self, callback : Callable):
        try:
            self.module_loader.all_instruments_added.disconnect(callback)
        except TypeError:
            pass

    def create_actuator(self, name: str, class_name: str, ui_identifier: str) -> DAQ_Move:
        actuator_class = find_actuator_class_from_name(class_name)
        forced_ui = actuator_class.ui_type
        ui_identifier = forced_ui if forced_ui != UiType.NONE else ui_identifier

        if ui_identifier is None:
            ui_identifier = config("pymodaq", "actuator", "ui")[0]
        actuator = DAQ_Move(QtWidgets.QWidget(),
                            name,
                            ui_identifier=ui_identifier,
                            settings_dock=self.dashboard.settings_dock,
                            controls_dock=self.dashboard.controls_dock,
                            )
        actuator.bounds_signal[bool].connect(self.dashboard.do_stuff_from_out_bounds)
        try:
            # disconnect the usual route, to add an extra step at init to check around for existing Masters in
            # case one add a Slave after Experiment is set
            actuator.do_init_hardware_signal.disconnect()
        except TypeError:
            pass
        actuator.do_init_hardware_signal.connect(
            lambda do_init: self.dashboard.modules_manager.on_hardware_initialization(do_init, actuator))

        actuator.ui.add_action('remove', 'Remove this actuator', 'remove', icon_color=ThemeColor.BLUE,
                               auto_toolbar=False)  # in the menu of its source button
        actuator.ui.connect_action('remove', lambda: self.remove_by_user(actuator))
        self._show_source_on_click(actuator)
        actuator.instrument_changed.connect(lambda: self._plugin_changed(actuator))

        return actuator

    def set_actuator_type(self, actuator: DAQ_Move, class_name: str):
        actuator.actuator = class_name  # will fire instrument_changed when done

    def add_actuator(self, actuator: DAQ_Move):
        compact = self.dashboard.compact_manager(actuators=True)  # created if needed

        compact.add_module(actuator)
        return actuator

    def add_det_from_extension(
            self, *args,
            modules: list[PluginInfo] = None,
            callback: Callable = None,
            **kwargs,
    ):
        """Specific method to add a DAQ_Viewer within the Dashboard. This Particular detector
        should be defined in the plugin of the extension and is used to mimic a grab while data
        are actually coming from the extension which loaded it

        For an exemple, see the pymodaq_plugins_datamixer plugin and its DataMixer extension
        or the DAQ_PID extension

        Parameters
        ----------
        modules: list[PluginInfo]
        callback: a callable method (slot like) that will receive the *list of added modules* when done

        Deprecated:
        -----------
        name: str
            The name to print on the UI title
        daq_type: str
            either DAQ0D, DAQ1D, DAQ2D or DAQND depending the type of the instrument
        instrument_name: str
            The name of the instrument class, for instance DataMixer for the daq_0Dviewer_DataMixer
            module and the DAQ_0DViewer_DataMixer instrument class
        instrument_controller: ControllerAndThread
            whatever object is used to communicate between the instrument module and the extension
            which created it
        """
        if modules is None:
            modules = [
                PluginInfo(
                    id=0,
                    name=args[0],
                    class_name=args[2],
                    type=ModuleType.Detector,
                    settings=None,
                    is_master=False,
                    do_init=True,
                    ui=None,
                    daq_type=DAQTypesEnum[args[1]] ,
                    controller=args[3]
                ),
            ]
        self.load_created_modules([[mod] for mod in modules], callback=callback)

    def add_move_from_extension(
            self,
            *args,
            modules: list[PluginInfo] = None,
            callback: Callable = None,
            **kwargs,
    ):
        """Specific method to add DAQ_Moves within the Dashboard. This Particular actuator
        should be defined in the plugin of the extension and is used to mimic an actuator while
        move_abs is actually triggering an action on the extension which loaded it

        For an exemple, see the PyMoDAQ builtin PID extension

        Parameters
        ----------
        modules: list[PluginInfo]


        Deprecated:
        name: str
            The name to print on the UI title
        instrument_name: str
            The name of the instrument class, for instance PID for the daq_move_PID
            module and the DAQ_Move_PID instrument class
        instrument_controller: ControllerAndThread
            whatever object is used to communicate between the instrument module and the extension
            which created it
        ui_identifier: str
            One of the possible registered UI
        kwargs: named arguments to be passed to add_move
        """
        if modules is None:
            modules = [
                PluginInfo(
                    id=0,
                    name=args[0],
                    class_name=args[1],
                    type=ModuleType.Actuator,
                    settings=None,
                    is_master=False,
                    do_init=True,
                    ui=None,
                    daq_type=None,
                    controller=args[2]
                ),
            ]
        self.load_created_modules([[mod] for mod in modules], callback=callback)

    def add_detector(self, detector: DAQ_Viewer):

        self.dashboard.compact_manager(actuators=False)  # created if needed

        # Create individual detector dock
        self.dashboard.docks_viewer.append(Dock(detector.title, size=(350, 350)))
        if self.dashboard.n_docks_viewer == 1:
            self.dashboard.dockarea.addDock(self.dashboard.docks_viewer[-1], "bottom")
            self.dashboard.dockarea.moveDock(self.dashboard.settings_dock, 'right', None)
            self.dashboard.settings_dock.setVisible(False)
            self.dashboard.dockarea.moveDock(self.dashboard.rois_dock, 'right', None)
            self.dashboard.rois_dock.setVisible(False)
            self.dashboard.dockarea.moveDock(self.dashboard.controls_dock, 'right', None)
            self.dashboard.controls_dock.setVisible(False)
        else:
            self.dashboard.dockarea.addDock(self.dashboard.docks_viewer[-1], "right", self.dashboard.docks_viewer[-2])

        self.dashboard.compact_detector_manager.add_module(detector)
        self.dashboard.docks_viewer[-1].addWidget(detector.parent)
        return detector

    def create_detector(self, name: str, daq_type: DAQTypesEnum) -> DAQ_Viewer:
        widget = QtWidgets.QWidget()

        detector = DAQ_Viewer(
            widget,
            title=name,
            daq_type=daq_type.name,
            settings_dock=self.dashboard.settings_dock,
            rois_dock=self.dashboard.rois_dock,
        )
        try:
            # disconnect the usual route, to add an extra step at init to check around for existing Masters in
            # case one add a Slave after Experiment is set
            detector.do_init_hardware_signal.disconnect()
        except TypeError:
            pass
        detector.do_init_hardware_signal.connect(
            lambda do_init: self.dashboard.modules_manager.on_hardware_initialization(do_init, detector))
        detector.ui.add_action('remove', 'Remove this detector', 'remove', icon_color=ThemeColor.BLUE,
                               auto_toolbar=False)  # in the menu of its source button
        detector.ui.connect_action('remove', lambda: self.remove_by_user(detector))
        self._show_source_on_click(detector)
        detector.instrument_changed.connect(lambda: self._plugin_changed(detector))
        return detector

    def _show_source_on_click(self, module: DAQ_Move | DAQ_Viewer) -> None:
        """The source button of *module* shows where it comes from. The slot holds the Dashboard and the module weakly:
        PySide6 hides what a slot holds from the garbage collector, so a quit Dashboard would never be freed"""
        dashboard, module_ref = weakref.ref(self.dashboard), weakref.ref(module)
        module.ui.source_clicked.connect(lambda: dashboard().show_source(module_ref().title))

    def set_detector_type(self, detector: DAQ_Viewer,
                          daq_type: DAQTypesEnum, class_name: str):
        detector.detector = SelectedModule(daq_type, class_name)  # will fire instrument_changed when done

    def _remove_module_list(self, modules: list[DAQ_Move | DAQ_Viewer],
                            module_list: list[DAQ_Move | DAQ_Viewer],
                            compact_manager_attr,
                            remove_dock_widgets=False):
        """Remove a list of control modules, clean up compact manager and docks.

        Parameters
        ----------
        modules: list
            Modules to remove.
        module_list: list
            The dashboard-level list (self.actuators_modules or self.detector_modules) holding them: the ones in it are
            removed from the modules manager.
        compact_manager_attr: str
            Name of the compact manager attribute on self.
        remove_dock_widgets: bool
            Whether to call dock.removeWidgets() before dock.close() (needed for actuators).
        """
        # through the modules manager: the dashboard's lists are copies (the devices' quantities left out)
        self.dashboard.modules_manager.remove_modules([module for module in modules if module in module_list])
        for module in modules[:]:
            try:
                compact_manager = getattr(self.dashboard, compact_manager_attr)
                if compact_manager:
                    if compact_manager.remove_module(module):
                        compact_manager.close()
                        setattr(self.dashboard, compact_manager_attr, None)
                module.quit_fun()
                self.dashboard.modules_manager.hub.forget(module)  # its pending requests fail, its readings go
                dock = self.dashboard.dockarea.docks.get(module.title, None)
                if dock:
                    self.dashboard.docks_viewer.remove(dock)  # dereference the dock
                    if remove_dock_widgets:
                        dock.removeWidgets()
                    dock.close()
                # its signals are connected to slots referencing the dashboard (and the module itself): left alive,
                # the module would keep the whole dashboard alive
                module.deleteLater()
            except Exception as e:
                logger.exception(str(e))
        self.dashboard.update_instruments()

    def _plugin_changed(self, module: DAQ_Move | DAQ_Viewer) -> None:
        """The user chose another plugin in *module*'s selector: its entry in the loaded experiment follows. Not
        while modules are being created: the experiment is what sets their plugins then."""
        if self._loaders or self.dashboard.experiment_manager is None:
            return
        if isinstance(module, DAQ_Move):
            self.dashboard.experiment_manager.set_legacy_plugin(module.title, module.actuator)
        else:
            self.dashboard.experiment_manager.set_legacy_plugin(module.title, module.detector.module_name,
                                                                module.daq_type)

    def remove_by_user(self, module: DAQ_Move | DAQ_Viewer, confirmed: bool = False) -> None:
        """Remove *module*, as the user asked with its own Remove button: from the loaded experiment too (an
        unsaved change). Loading another experiment removes modules through :meth:`remove_modules`, which leaves
        the experiment alone. A Master's Slaves share its controller: they go with it, once confirmed - unless
        *confirmed* says the user was asked already (the Instruments panel names them in its own question)."""
        slaves = [other for other in self.dashboard.actuators_modules + self.dashboard.detector_modules
                  if module.master and other is not module and not other.master and other.id == module.id]
        if slaves and not confirmed and \
                not self.confirm_remove_with_slaves(module.title, [slave.title for slave in slaves]):
            return  # a Master's Slaves go with it: they share its controller
        for removed in [module] + slaves:
            if self.dashboard.experiment_manager is not None:
                self.dashboard.experiment_manager.remove_legacy_entry(removed.title)
        self.remove_modules([module] + slaves)

    def remove_detectors(self, detector_modules: list[DAQ_Viewer] = None):
        """
        Remove the given list of detectors from the dashboard.
        Parameters
        ----------
        detector_modules: List[DAQ_Viewer]
            List of DAQ_Viewer instances to be removed.
        """
        if detector_modules is None:
            detector_modules = []
        self._remove_module_list(detector_modules, self.dashboard.detector_modules,
                                 'compact_detector_manager')

    def remove_actuators(self, actuator_modules: list[DAQ_Move] = None):
        """
        Remove the given list of actuators from the dashboard.
        Parameters
        ----------
        actuator_modules: List[DAQ_Move]
            List of DAQ_Move instances to be removed.
        """
        if actuator_modules is None:
            actuator_modules = []
        self._remove_module_list(actuator_modules, self.dashboard.actuators_modules,
                                 'compact_actuator_manager', remove_dock_widgets=True)

    def remove_modules(
            self, modules: list[DAQ_Move | DAQ_Viewer | str] = None,
    ):
        """
        Remove the given list of actuators/detectors from the dashboard.

        Parameters
        ----------
        modules: List[DAQ_Move/DAQ_Viewer]
            List of DAQ_Move/DAQ_Viewer instances to be removed.
        """
        if modules is None:
            modules = []
        try:
            actuators_modules = []
            detector_modules = []
            for module in modules:
                if isinstance(module, DAQ_Move):  # Test if module is an instance of DAQ_Move
                    actuators_modules.append(module)
                elif isinstance(module, DAQ_Viewer):  # Test if module is an instance of DAQ_Viewer
                    detector_modules.append(module)
                if isinstance(module, str):  # Test if module is a string (name of the module)
                    actuators_modules.extend(
                        self.dashboard.modules_manager.get_mods_from_names([module], "act"))  # For actuators

                    detector_modules.extend(
                        self.dashboard.modules_manager.get_mods_from_names([module], "det"),  # For detectors
                    )
            if (hasattr(self.dashboard, "actuators_modules")) & (
                    self.dashboard.actuators_modules is not None
            ):  # Remove actuators
                self.remove_actuators(actuators_modules)
            if (hasattr(self.dashboard, "detector_modules")) & (
                    self.dashboard.detector_modules is not None
            ):  # Remove detectors
                self.remove_detectors(detector_modules)
        except Exception as e:
            logger.exception(str(e))


def build_menu_for_module_creation(masters: list[str]) -> dict:
    master_slave = ['Master', {'Slave of:': masters}]
    actuator_dict = {}
    for act_name in ACTUATOR_NAMES:
        actuator_class = find_actuator_class_from_name(act_name)
        if actuator_class.get_class_axis_names() is not None and actuator_class.get_class_axis_names() != ['']:
            axis_dict = {axis: master_slave for axis in actuator_class.get_class_axis_names()}
        else:
            axis_dict = {'default_axis': master_slave}
        actuator_dict[act_name] = axis_dict

    detector_options = {
        'DAQ0D': [{name: master_slave} for name in [plugin['name'] for plugin in DET_TYPES['DAQ0D']]],
        'DAQ1D': [{name: master_slave} for name in [plugin['name'] for plugin in DET_TYPES['DAQ1D']]],
        'DAQ2D': [{name: master_slave} for name in [plugin['name'] for plugin in DET_TYPES['DAQ2D']]],
        'DAQND': [{name: master_slave} for name in [plugin['name'] for plugin in DET_TYPES['DAQND']]],
    }

    return {ModuleTypeInPath.ACTUATOR.value: actuator_dict,
            ModuleTypeInPath.DETECTOR.value: detector_options, }

