#!/usr/bin/env python
# -*- coding: utf-8 -*-
import itertools
import sys
import datetime
import subprocess
from pathlib import Path

from typing import Union, List, TYPE_CHECKING, Sequence, Callable, Any
import argparse

from qtpy import QtWidgets, QtCore
from qtpy.QtCore import Qt, Signal, QSize
from qtpy.QtWidgets import (
    QTableWidget,
    QTableWidgetItem,
    QDialogButtonBox,
    QMessageBox,
)

from pymodaq.utils.managers.modules.module_creator import ModuleCreator
from pymodaq.utils.managers.modules.loader import PluginInfo
from pymodaq.control_modules.enums import DAQTypesEnum
from pymodaq.utils.managers.roi_manager.roi_manager import ROIManager

from pymodaq_utils.logger import set_logger, get_module_name
from pymodaq_utils import utils
from pymodaq_utils.utils import ThreadCommand
from pymodaq_utils.config import GlobalConfig as Config
from pymodaq_utils.enums import BaseEnum
from pymodaq_utils.warnings import deprecation_msg

from pymodaq_gui.parameter import ParameterTree, Parameter
from pymodaq_gui.utils import DockArea, Dock
import pymodaq_gui.utils.layout as layout_mod
from pymodaq_gui.utils.notes_manager import NotesManager
from pymodaq_gui.parameter import utils as putils
from pymodaq_gui.utils.custom_app import CustomApp
from pymodaq_gui.utils.enums import MenuToolbarNames
from pymodaq_gui.config import get_set_layout_path
from pymodaq_gui.utils.widgets.window import make_window
from pymodaq_gui.utils.widgets.widget_with_label_title import WidgetWithLabelTitle
from pymodaq_gui.plotting.utils.plot_utils import DetachablePanel

from pymodaq.utils.managers.modules.modules_manager import ModulesManager
from pymodaq.utils.managers.experiment.experiment_manager import ExperimentManager
from pymodaq.utils.managers.overshoot.overshooter import Overshooter
from pymodaq.utils.compact_dock_manager import ActuatorCompactDock, DetectorCompactDock
from pymodaq.utils.daq_utils import get_instrument_plugins

from pymodaq.control_modules.daq_move import DAQ_Move
from pymodaq.control_modules.daq_viewer import DAQ_Viewer
from pymodaq.control_modules.daq_viewer_ui.viewer_selector import SelectedModule
from pymodaq.utils.gui_utils.loader_utils import create_extension
from pymodaq.utils.leco.pymodaq_listener import LECODashboardCommands, DashboardActorListener, LECOComponentMixin
from pymodaq.utils.managers.extension.extension_manager import ExtensionManager

from pymodaq.extensions.utils import get_extensions
from pymodaq.extensions import ExtensionEnum
from pymodaq.utils.shared_ui import SharedUI
from pymodaq.utils.managers.state.state_manager import StateManager
from pymodaq.utils.managers.extra_managers import get_extra_managers, show_toolbar_in_dashboard
from pymodaq.utils.managers.experiment.devices import DeviceInfo
from pymodaq_gui.utils.styling import ThemeColor
from pymodaq.utils.managers.instruments.host import DashboardCommonDocks, DeviceHost
from pymodaq.utils.managers.instruments.model import DeviceInstrument, Instrument, InstrumentsModel, LegacyInstrument
from pymodaq.utils.managers.experiment.experiment_bar import ExperimentBar
from pymodaq.utils.managers.instruments.panel import InstrumentsPanel
from pymodaq.utils.managers.modules.quantity_modules import (
    QuantityActuator, QuantityDetector, QuantityModule, quantity_modules)

from pymodaq_gui.managers.manager_base import ManagerActions, ManagerBase # should be imported afterwards



if TYPE_CHECKING:
    from pymodaq.utils.custom_ext import CustomExt
    from pymodaq.utils.managers.instruments.add_dialog import AddCatalog, AddChoice

logger = set_logger(get_module_name(__file__))

config = Config()


get_instrument_plugins()
extensions = get_extensions()


DEVICE_PLACEMENT_KEY = 'device_placement'  # in a layout file: {row key: 'common' or 'device'}
INSTRUMENTS_DOCK_SIZE = (600, 300)  # wide enough for the columns of its tree
INSTRUMENTS_DOCK_SHARE = 1 / 3  # of the width of the window at most: the toolbars and viewers need the rest


class ManagerEnums(BaseEnum):
    experiment = 0
    remote = 1
    overshoot = 2
    roi = 3
    configuration = 4
    

class PymodaqUpdateTableWidget(QTableWidget):
    """
    A class to represent PyMoDAQ and its subpackages'
    available updates as a table.
    """

    def __init__(self):
        super().__init__()
        self._row = 0

    def setHorizontalHeaderLabels(self, labels):
        super().setHorizontalHeaderLabels(labels)
        self.setColumnCount(len(labels))

    def append_row(self, package, current_version, available_version):
        # Add labels
        self.setItem(self._row, 0, QTableWidgetItem(str(package)))
        self.setItem(self._row, 1, QTableWidgetItem(str(current_version)))
        self.setItem(self._row, 2, QTableWidgetItem(str(available_version)))

        self._row += 1

    def sizeHint(self):
        self.resizeColumnsToContents()
        self.resizeRowsToContents()

        # Compute the size to adapt the window (header + borders + sum of all the elements)
        width = (
            self.verticalHeader().width()
            + self.frameWidth() * 2
            + sum([self.columnWidth(i) for i in range(self.columnCount())])
        )

        height = (
            self.horizontalHeader().height()
            + self.frameWidth() * 2
            + sum([self.rowHeight(i) for i in range(self.rowCount())])
        )

        return QSize(width, height)


class DashBoard(CustomApp, LECOComponentMixin):
    """
    Main class initializing a DashBoard interface to display det and move modules and logger"""
    status_signal = Signal(str)
    config_changed = QtCore.Signal()
    # will be emitted when the user changed anything in the configuration files (emitted from SharedUI)
    # included in CustomExt by default but Dashboard is special with that respect

    settings_name = "dashboard_settings"
    _splash_sc = None

    params = [
        {"title": "Log level", "name": "log_level", "type": "list",
         "value": config("utils", "general", "debug_level")[0],
         "limits": config("utils", "general", "debug_level")},
        {"title": "Loaded experiments", "name": "loaded_files", "type": "group",
         "children": [
             {"title": "Overshoot file", "name": "overshoot_file", "type": "str", "value": "", "readonly": True,},
             {"title": "Layout file", "name": "layout_file", "type": "str", "value": "", "readonly": True},
             {"title": "ROI file", "name": "roi_file", "type": "str", "value": "", "readonly": True},
             {"title": "Remote file", "name": "remote_file", "type": "str", "value": "", "readonly": True},
         ],
         },
        {"title": "Actuators Init.", "name": "actuators", "type": "group","children": []},
        {"title": "Detectors Init.", "name": "detectors", "type": "group", "children": []},
    ]

    def __init__(self, parent: Union[DockArea]):
        """

        Parameters
        ----------
        """

        CustomApp.__init__(self, parent, create_app_toolbar=False)
        LECOComponentMixin.__init__(self, DashboardActorListener)

        logger.info("Initializing Dashboard")
        self.extra_params = []
        self._docks_viewer: list[Dock] = []
        self.wait_time = 1000

        self.experiment_manager: ExperimentManager = None  # instantiation in do_things_after_ui_setup
        # callable(AddCatalog, title of a Master or None) -> AddChoice or None (cancelled), replaceable (tests)
        self.ask_add = self._ask_add
        self.state_manager: StateManager = None  # instantiation in do_things_after_ui_setup
        self.overshooter: Overshooter = None  # instantiation in do_things_after_ui_setup
        self.roi_manager: ROIManager = None  # instantiation in do_things_after_ui_setup
        # managers installed by other packages (entry point group 'pymodaq.managers')
        self.extra_manager_classes = get_extra_managers()
        self.extra_managers: dict[str, ManagerBase] = {}  # instantiation in do_things_after_ui_setup
        # the preference to add the toolbar of each extra manager to the dashboard (menus are always added)
        self._extra_manager_qtoolbars: dict[str, QtWidgets.QToolBar] = {}
        self.extra_manager_toolbars = {name: show_toolbar_in_dashboard(name) for name in self.extra_manager_classes}

        self.title = ""

        self.remote_timer = QtCore.QTimer(self)
        self.remote_manager = None
        self.shortcuts = dict([])
        self.joysticks = dict([])
        self.ispygame_init = False

        self.modules_manager = ModulesManager()
        self.module_creator = ModuleCreator(self)
        self.instruments_model = InstrumentsModel()  # every instrument, shown in the Instruments panel
        self._device_keys: dict[str, object] = {}  # a device's registry key, by title
        self._quantity_modules: dict[str, list[QuantityModule]] = {}  # a device's quantity modules, by title
        self._connection_slots: dict[str, tuple] = {}  # (settings, slot) writing a device's connection back
        self.modules_manager.modules_added_signal.connect(self.update_instruments)

        self.actuators_modules: list[DAQ_Move] = []
        self.detector_modules: list[DAQ_Viewer] = []

        self.compact_actuator_manager: ActuatorCompactDock = None
        self.compact_detector_manager: DetectorCompactDock = None

        self._scripted_experiment_load = False

        self.setup_ui()

        logger.info("Dashboard Initialized")

    # The modules manager holds the control modules and the devices' quantities (see quantity_modules): the
    # extensions see both. These two lists are the control modules only, what the Dashboard itself handles.

    @property
    def actuators_modules(self) -> list[DAQ_Move]:
        return self.modules_manager.legacy_actuators_all

    @actuators_modules.setter
    def actuators_modules(self, modules: list[DAQ_Move]):
        self.modules_manager.actuators_all = list(modules) + self.quantity_actuators

    @property
    def detector_modules(self) -> list[DAQ_Viewer]:
        return self.modules_manager.legacy_detectors_all

    @detector_modules.setter
    def detector_modules(self, modules: list[DAQ_Viewer]):
        self.modules_manager.detectors_all = list(modules) + self.quantity_detectors

    @property
    def quantity_actuators(self) -> list[QuantityActuator]:
        """The devices' continuous controls, among the modules manager's actuators"""
        return [mod for mods in self._quantity_modules.values() for mod in mods if isinstance(mod, QuantityActuator)]

    @property
    def quantity_detectors(self) -> list[QuantityDetector]:
        """The devices' continuous measurements, among the modules manager's detectors"""
        return [mod for mods in self._quantity_modules.values() for mod in mods if isinstance(mod, QuantityDetector)]

    def do_things_after_ui_setup(self):
        self.experiment_manager = ExperimentManager(dashboard=self)
        self.experiment_manager.update_entry()
        self.experiment_manager.entry = 'default'
        self.experiment_manager.applied_entry.connect(self.do_things_after_experiment_set)
        # the Experiment dock: the loaded experiment and the one to load, above the instruments, each bar named
        self.experiment_bar = ExperimentBar(self.experiment_manager)
        layout = self.instruments_panel.widget.layout()
        layout.insertWidget(0, self._dock_heading('Experiment'))
        layout.insertWidget(1, self.experiment_bar.toolbar)
        layout.insertWidget(2, self.experiment_bar.preview)
        layout.insertWidget(3, self._dock_heading('Instruments'))
        # the Experiment button's arrow: the experiment's own actions (adding is the dock's)
        group = self.get_action_group('show_instruments')
        for key, action in (('save', self.experiment_bar.save_action), ('reload', self.experiment_bar.reload_action),
                            ('new', self.experiment_bar.new_action)):
            group.add_entry(key, action, f'experiment_{key}')
        self.set_action_group_submenu('show_instruments', 'load', self.experiment_bar.load_list_menu)
        self.experiment_manager.loaded_changed.connect(self.show_loaded_experiment)
        self.experiment_manager.loaded_renamed.connect(self._loaded_experiment_renamed)
        self.show_loaded_experiment()
        self.state_manager = StateManager(dashboard=self)
        # the Experiment dock shows, edits and loads the experiment: the Experiment Manager window (in the Launcher)
        # and its list and Execute are not in the Dashboard; its menu still loads one
        self.experiment_manager.update_menu(self.get_menu('experiment'))
        self.get_menu('experiment').removeAction(self.experiment_manager.get_action(ManagerActions.OPEN))
        self.state_manager.get_external_toolbar_menu(toolbar=self.get_toolbar('state'),
                                                     menu=self.get_menu('state'))
        self.state_manager.update_menu(self.get_menu('state'))
        self.roi_manager = ROIManager(dashboard=self)
        self.roi_manager.get_external_toolbar_menu(toolbar=self.get_toolbar('rois'),
                                                   menu=self.get_menu('rois'))
        self.overshooter = Overshooter(dashboard=self)
        self.overshooter.get_external_toolbar_menu(toolbar=self.get_toolbar('overshooter'),
                                                   menu=self.get_menu('overshooter'))

        self.affect_to(self.experiment_manager.get_action(ManagerActions.NEW), self.get_menu(MenuToolbarNames.FILE))
        self.extension_manager = ExtensionManager(dashboard=self)
        self.extension_manager.get_external_toolbar_menu(toolbar=self.get_toolbar('extension'))


        for name, manager_class in self.extra_manager_classes.items():
            manager = manager_class(dashboard=self)
            self.extra_managers[name] = manager
            toolbar, _menu = manager.get_external_toolbar_menu(
                toolbar=self.get_toolbar(f'manager_{name}') if self.extra_manager_toolbars[name] else None,
                menu=self.get_menu(f'manager_{name}'))
            self._extra_manager_qtoolbars[name] = toolbar  # keeps the toolbar (and its widgets) alive when not in the dashboard
            self.get_menu(f'manager_{name}').setEnabled(False)
            toolbar.setEnabled(False)

        self.get_toolbar('state').setEnabled(False)
        self.get_toolbar('overshooter').setEnabled(False)
        self.experiment_manager.enable_actions(True)

    def do_things_after_experiment_set(self, experiment_name: str):

        self.state_manager.update_menu(self.get_menu('state'))
        self.get_menu('state').setEnabled(True)
        self.get_toolbar('state').setEnabled(True)

        self.get_menu('rois').setEnabled(True)
        self.get_toolbar('rois').setEnabled(True)

        self.get_menu('overshooter').setEnabled(True)
        self.get_toolbar('overshooter').setEnabled(True)

        self.get_menu('extensions').setEnabled(True)

        for name, manager in self.extra_managers.items():
            self.get_menu(f'manager_{name}').setEnabled(True)
            if self.extra_manager_toolbars[name]:
                self.get_toolbar(f'manager_{name}').setEnabled(True)
            manager.enable_actions(True)

        self.state_manager.enable_actions(True)
        self.roi_manager.enable_actions(True)
        self.overshooter.enable_actions(True)
        self.state_manager.execute_entry(self.state_manager.entry_filepath)

        self.extension_manager.enable_actions(True)

        # only a layout saved on purpose is restored. The experiment is loaded whatever happens to the layouts folder
        try:
            if self.experiment_layout_file.is_file():
                self.load_layout_state(self.experiment_layout_file)
            else:
                self._place_instruments_dock()
        except Exception as e:
            logger.exception(f'The layout of the experiment could not be loaded: {e}')

        if self._scripted_experiment_load:
            self._scripted_experiment_load = False
            self._leco_commands_signal.emit(ThreadCommand(LECODashboardCommands.APPLIED_EXPERIMENT_DONE, True))
        for device in itertools.chain(self.actuators_modules, self.detector_modules):
            self._connect_leco_request.connect(device.connect_leco)
        self._connect_leco_request.emit(self._connected)

    def get_leco_name(self) -> str:
        return "dashboard"

    def get_leco_host_port(self) -> tuple[str, int]:
        host = config("utils", "network", "leco-server", "host")
        port = config("utils", "network", "leco-server", "port")

        return host, port

    def process_leco_commands(self, status: ThreadCommand) -> None:
        if status.command == LECODashboardCommands.GET_DEVICES:
            devices = {
                'actuators': [ actuator.get_leco_name() for actuator in self.actuators_modules],
                'detectors': [ detector.get_leco_name() for detector in self.detector_modules],
            }
            self._leco_commands_signal.emit(ThreadCommand(LECODashboardCommands.SEND_DEVICES, devices))
        elif status.command == LECODashboardCommands.GET_STATES:
            entries = self.state_manager.entries if self.state_manager.is_action_enabled(ManagerActions.LIST) else []
            self._leco_commands_signal.emit(ThreadCommand(LECODashboardCommands.SEND_STATES, entries))
        elif status.command == LECODashboardCommands.APPLY_STATE:
            configuration = status.attribute
            loaded = False
            if (configuration in self.state_manager.entries and
                self.state_manager.is_action_enabled(ManagerActions.EXECUTE)
            ):

                self.state_manager.entry = configuration
                self.state_manager.execute_entry(self.state_manager.entry_filepath)
                loaded = True

            self._leco_commands_signal.emit(ThreadCommand(LECODashboardCommands.APPLIED_STATE_DONE, loaded))
        elif status.command == LECODashboardCommands.GET_EXPERIMENTS:
            self._leco_commands_signal.emit(ThreadCommand(LECODashboardCommands.SEND_EXPERIMENTS, self.experiment_manager.entries))
        elif status.command == LECODashboardCommands.APPLY_EXPERIMENT:
            experiment = status.attribute
            if experiment not in self.experiment_manager.entries:
                self._leco_commands_signal.emit(ThreadCommand(LECODashboardCommands.APPLIED_EXPERIMENT_DONE, False))
            else:
                self._scripted_experiment_load = True
                self.experiment_manager.execute_entry(  # selects it too, without a question
                    self.experiment_manager.entry_path_from_name(experiment), interactive=False)

    def add_status(self, txt):
        """
        Add the QListWisgetItem initialized with txt informations to the User Interface
         logger_list and to the save_parameters.logger array.

        =============== =========== ======================
        **Parameters**    **Type**   **Description**
        *txt*             string     the log info to add.
        =============== =========== ======================
        """
        try:
            now = datetime.datetime.now()
            new_item = QtWidgets.QListWidgetItem(
                now.strftime("%Y/%m/%d %H:%M:%S") + ": " + txt,
            )
            self.logger_list.addItem(new_item)

        except Exception as e:
            logger.exception(str(e))

    def remove_detectors(self, detector_modules: List[DAQ_Viewer] = None):
        self.module_creator.remove_detectors(detector_modules)

    def remove_actuators(self, actuator_modules: List[DAQ_Move] = None):
        self.module_creator.remove_actuators(actuator_modules)

    def remove_modules(
        self, modules: List[Union["DAQ_Move", "DAQ_Viewer", "str"]] = None,
    ):
        self.module_creator.remove_modules(modules)

    def setup_menus_and_toolbars(self, menubar: QtWidgets.QMenuBar = None):
        """
        Create the menubar object looking like :
        """
        self.add_menu(MenuToolbarNames.FILE, 'File', menubar)

        self.add_menu(MenuToolbarNames.VIEW, 'View', menubar)

        self.add_menu('docked', 'Docked', MenuToolbarNames.VIEW)

        self.add_menu(MenuToolbarNames.TOOLS, 'Tools', menubar)
        self.add_menu('experiment', 'Experiment', MenuToolbarNames.TOOLS, icon_name=ExperimentManager.icon_name)
        self.add_menu('state', 'State', MenuToolbarNames.TOOLS, icon_name=StateManager.icon_name)
        self.get_menu('state').setEnabled(False)
        self.add_menu('rois', 'Rois', MenuToolbarNames.TOOLS, icon_name=ROIManager.icon_name)
        self.get_menu('rois').setEnabled(False)
        self.add_menu('overshooter', 'Overshooter', MenuToolbarNames.TOOLS, icon_name=Overshooter.icon_name)
        self.get_menu('overshooter').setEnabled(False)
        for name, manager_class in self.extra_manager_classes.items():
            self.add_menu(f'manager_{name}', manager_class.entry_type.capitalize(), MenuToolbarNames.TOOLS,
                          icon_name=manager_class.icon_name)

        # self.remote_menu = self.add_menu('remote', "Remote/Shortcuts Control")
        # self.update_remote_menu()

        # extensions menu
        self.extensions_menu = self.add_menu('extensions', "Extensions", MenuToolbarNames.TOOLS)
        self.get_menu('extensions').setEnabled(False)

        self.add_toolbar('experiment', 'Experiment', parent=self.mainwindow,
                         add_break=False)
        self.add_toolbar('state', 'State', parent=self.mainwindow,
                         add_break=False)
        self.add_toolbar('rois', 'rois', parent=self.mainwindow,
                         add_break=False)
        self.add_toolbar('overshooter', 'Overshoot', parent=self.mainwindow,
                         add_break=False)
        for name, manager_class in self.extra_manager_classes.items():
            if self.extra_manager_toolbars[name]:
                self.add_toolbar(f'manager_{name}', manager_class.entry_type.capitalize(), parent=self.mainwindow,
                                 add_break=False)
        self.add_toolbar('extension', 'Extension', parent=self.mainwindow, add_break=False)
        self.toolbar.addSeparator()

    def setup_actions(self):
        self.add_action("load_layout", "Load Layout", "",
                        "Load a Docks layout from a file (the layouts folder is proposed)",
                        auto_toolbar=False, menu='docked')
        self.add_action("save_layout", "Save Layout", "",
                        "Save the Docks layout as the one of the current experiment: it is loaded again "
                        "each time this experiment is loaded",
                        auto_toolbar=False, menu='docked')
        self.add_action("save_layout_as", "Save Layout as...", "",
                        "Save the Docks layout in a file of your choice",
                        auto_toolbar=False, menu='docked')
        self.add_action("show_log_widget", "Show/hide log window", "", checkable=True, auto_toolbar=False,
                        menu=MenuToolbarNames.VIEW)

        for ext_name in ExtensionEnum.names():
            self.add_action(ExtensionEnum[ext_name], ExtensionEnum[ext_name].value,
                            auto_toolbar=False, menu='extensions',
                            icon_name=extensions[ExtensionEnum[ext_name]].klass.icon_name)

        self.add_action("state", "State", auto_toolbar=False)

        # the Experiment dock shown or hidden by a click, named after the loaded experiment; the arrow adds an
        # instrument
        self.instruments_button = self.add_action_group(
            'show_instruments', 'Experiment', 'handyman',
            'Show or hide the Experiment dock. The arrow saves, reloads, makes or loads an experiment',
            checkable=True, checked=True, icon_checked_color=ThemeColor.GREEN, toolbar='experiment')
        self.get_menu(MenuToolbarNames.VIEW).addAction(self.get_action('show_instruments'))

    def connect_things(self):
        self.status_signal[str].connect(self.add_status)
        self.connect_action("load_layout", self.load_layout_state)
        self.connect_action("save_layout", self.save_experiment_layout_state)
        self.connect_action("save_layout_as", self.save_layout_state)
        self.connect_action("show_log_widget", self.show_log_widget)
        self.connect_action('show_instruments', self.show_instruments)
        self.instruments_model.remove_requested.connect(self.remove_instrument_by_user)
        self.instruments_panel.on_add = self.add_asking

        # self.connect_action('show_remote', self.show_remote)
        # self.connect_action("new_remote", self.create_remote)
        # self.connect_action("modify_remote", self.modify_remote)
        
        # for file in get_set_remote_path().iterdir():
        #     if file.suffix == ".xml":
        #         self.connect_action(
        #             self.get_action_from_file(file, ManagerEnums.remote),
        #             self.create_menu_slot_remote(get_set_remote_path().joinpath(file)),
        #         )
        for ext_name in ExtensionEnum.names():
            self.connect_action(ExtensionEnum[ext_name],
                                self.create_extension_slot(ExtensionEnum[ext_name]))

    # def update_remote_menu(self):
    #     self.remote_menu.addAction(self.get_action("show_remote"))
    #     self.connect_action('show_remote', self.show_remote)
    #     self.remote_menu.addSeparator()
    #
    #     self.remote_menu.addAction(self.get_action('new_remote'))
    #     self.connect_action('new_remote', self.create_remote)
    #     self.remote_menu.addAction(self.get_action('modify_remote'))
    #     self.connect_action('modify_remote', self.modify_remote)
    #     self.remote_menu.addSeparator()
    #     load_remote_menu = self.remote_menu.addMenu("Load remote config.")
    #
    #     for file in get_set_remote_path().iterdir():
    #         if file.suffix == ".xml":
    #             load_remote_menu.addAction(
    #                 self.get_action(self.get_action_from_file(file, ManagerEnums.remote))
    #             )
    #
    #
    # def modify_remote(self):
    #     try:
    #         path = select_file(
    #             start_path=get_set_remote_path(),
    #             save=False,
    #             ext="xml",
    #         )
    #         if path != "":
    #             self.remote_manager.set_file_remote(path)
    #
    #         else:  # cancel
    #             pass
    #     except Exception as e:
    #         logger.exception(str(e))
    #
    # def show_remote(self, show=True):
    #     self.remote_widget.setVisible(show)
    #     self.remote_widget.closeEvent = lambda event: self.set_action_checked('show_remote', False)

    def show_instruments(self, show: bool = True):
        """Show, in front of the docks sharing its place, or hide the Experiment dock (the experiment's bar above the
        Instruments panel)"""
        self.instruments_dock.setVisible(show)
        container = self.instruments_dock.container()
        if show and hasattr(container, 'raiseDock'):  # tabbed with other docks: its tab brought to the front
            container.raiseDock(self.instruments_dock)
        self.set_action_checked('show_instruments', show)

    @staticmethod
    def _dock_heading(text: str) -> QtWidgets.QLabel:
        """The name of a bar of the Experiment dock"""
        label = QtWidgets.QLabel(text)
        font = label.font()
        font.setBold(True)
        label.setFont(font)
        label.setContentsMargins(4, 4, 4, 0)
        return label

    # adding to the experiment
    def add_catalog(self) -> 'AddCatalog':
        """What the user can add: the installed devices (listed without importing them), the legacy plugins, and
        the legacy Masters a Slave can share a controller with"""
        from pymodaq.control_modules.devices import discovery
        from pymodaq.control_modules.instruments import ACTUATOR_NAMES, DET_TYPES, find_actuator_class_from_name
        from pymodaq.utils.managers.instruments.add_dialog import AddCatalog, Kind

        actuators = {}
        for name in ACTUATOR_NAMES:
            axes = find_actuator_class_from_name(name).get_class_axis_names()
            actuators[name] = [] if axes is None or axes == [''] else list(axes)
        masters = {module.title: Kind.ACTUATOR if isinstance(module, DAQ_Move) else Kind.DETECTOR
                   for module in self.actuators_modules + self.detector_modules if module.master}
        return AddCatalog(devices=discovery.get_device_names(), actuators=actuators,
                          detectors={daq_type: [plugin['name'] for plugin in plugins]
                                     for daq_type, plugins in DET_TYPES.items()},
                          masters=masters)

    def _ask_add(self, catalog: 'AddCatalog', slave_of: str | None) -> 'AddChoice | None':
        from pymodaq.control_modules.devices.discovery import load_device_class
        from pymodaq.utils.managers.instruments.add_dialog import AddDialog
        return AddDialog(catalog, connection_params=lambda name: getattr(load_device_class(name), 'params', []),
                         name_problem=self.module_creator.name_problem, slave_of=slave_of,
                         parent=self.mainwindow).ask()

    def add_asking(self, slave_of: str | None = None) -> None:
        """Ask what to add (a Slave of the Master titled *slave_of* if given), then add it: nothing is opened
        unless chosen"""
        choice = self.ask_add(self.add_catalog(), slave_of)
        if choice is not None:
            self.add_chosen(choice)

    def add_chosen(self, choice: 'AddChoice') -> None:
        """Add what the Add dialog gave"""
        from pymodaq.utils.managers.instruments.add_dialog import Kind
        if choice.kind == Kind.DEVICE:
            self.add_device(choice.plugin, choice.title, open=choice.open, connection_state=choice.connection_state)
        elif choice.kind == Kind.ACTUATOR:
            self.module_creator.add_legacy_actuator(choice.plugin, choice.title, axis=choice.axis,
                                                    slave_of=choice.slave_of, do_init=choice.open)
        else:
            self.module_creator.add_legacy_detector(choice.daq_type, choice.plugin, choice.title,
                                                    slave_of=choice.slave_of, do_init=choice.open)
        self.show_instruments(True)

    def add_device(self, name: str, title: str | None = None, open: bool = True,
                   connection_state: dict | None = None) -> DeviceInstrument | None:
        """Add the device *name* (its discovery name), titled *title* (by default after its name, with a number if
        taken), opened if *open*, its connection settings from *connection_state* (a settings ``saveState``) if
        given; its default rows shown (see ``default_in_use``); and show the Experiment dock to tick others. Its
        experiment entry opens it at load if *open*."""
        from pymodaq.control_modules.devices.connection import state_values
        from pymodaq.utils.managers.experiment.devices import default_in_use
        if title is None:
            title = self.module_creator.suggest_name(name)
        elif self.instruments_model.is_name_taken(title) or '/' in title:
            logger.warning(f'The device {name} is not added: {title!r} is taken, or holds a /')
            return None
        used = {module.id for module in self.modules_manager.modules_all}
        used |= {key.controller_id for key in self._device_keys.values()}
        controller_id = next(i for i in range(1, len(used) + 2) if i not in used)
        added = self.load_devices([DeviceInfo(title=title, device=name, controller_id=controller_id, do_init=open,
                                              settings_state=connection_state)])
        if added:  # an unsaved change of the loaded experiment (a new unnamed one if nothing is loaded)
            shown = default_in_use(added[0].controller.capabilities)
            for item in added[0].items:
                if item.name in shown:
                    self.instruments_model.set_in_use(item.key, True)
            self.experiment_manager.add_device_entry(name, title=title, controller_id=controller_id)
            self.experiment_manager.set_device_info(title, 'init', open)
            for path, value in state_values(connection_state or {}).items():
                self.experiment_manager.set_device_setting(title, path, value)
        self.show_instruments(True)
        return added[0] if added else None

    def remove_instrument_by_user(self, instrument: Instrument) -> None:
        """Remove *instrument*, as the user asked (and confirmed) from the Instruments panel: a device, or a legacy
        controller's modules, its Master's Slaves with it"""
        if isinstance(instrument, DeviceInstrument):
            self.remove_device_by_user(instrument)
        elif isinstance(instrument, LegacyInstrument):
            self.module_creator.remove_by_user(instrument.master, confirmed=True)

    def remove_device_by_user(self, device: DeviceInstrument):
        """Remove *device*, as the user asked from the Instruments panel: removed from the loaded experiment too"""
        self.experiment_manager.remove_device_entry(device.title)
        self.remove_devices([device])

    def show_loaded_experiment(self, *_args) -> None:
        """Name the loaded experiment, marked ``*`` while it has unsaved changes, on the Experiment button and in
        the window's title"""
        manager = self.experiment_manager
        if manager is None or manager.loaded is None:
            self.get_action('show_instruments').setText('Experiment')
            return
        text = self.experiment_bar.loaded_label.text()
        self.get_action('show_instruments').setText(text)
        self.mainwindow.setWindowTitle(f'PyMoDAQ Dashboard: {text}')

    def _loaded_experiment_renamed(self, _former: str, name: str) -> None:
        """The loaded experiment was saved under another name: what is stored by experiment follows. Not
        :meth:`do_things_after_experiment_set`, which applies its state again: it could move actuators."""
        self.title = name
        self.roi_manager.follow_experiment(name)

    def _place_instruments_dock(self) -> None:
        """The Experiment dock in a column of its own on the left, over the whole height and wide enough for its tree:
        the default layout. The docks of the modules go at the top and the bottom of the area: added after it, they
        left it a flat strip between them."""
        shown = not self.instruments_dock.isHidden()
        self.dockarea.moveDock(self.instruments_dock, 'left', None)
        self.instruments_dock.setVisible(shown)
        splitter = self.instruments_dock.container()
        sizes = splitter.sizes() if isinstance(splitter, QtWidgets.QSplitter) else []
        if len(sizes) > 1:
            index = splitter.indexOf(self.instruments_dock)
            total = splitter.width()
            width = int(min(INSTRUMENTS_DOCK_SIZE[0], INSTRUMENTS_DOCK_SHARE * total))
            others = (sum(sizes) - sizes[index]) or 1
            splitter.setSizes([width if place == index else int(size * (total - width) / others)
                               for place, size in enumerate(sizes)])
        self._place_notes_dock()

    def _place_notes_dock(self):
        """Put the Notes back on the far left of the dock area, if they are open (the docks were just moved)"""
        manager = NotesManager.existing()
        if manager is not None:
            manager.place_view(self)

    def show_log_widget(self, show=True):
        self.logger_widget.setVisible(show)
        self.logger_widget.closeEvent = lambda event: self.set_action_checked('show_log_widget', False)

    # def create_menu_slot_remote(self, filename):
    #     return lambda: self.set_remote_configuration(filename)

    def create_extension_slot(self, extenum: ExtensionEnum):
        return lambda: self.extension_manager.load_extension(extenum)


    def quit_fun(self):
        """
        Quit the current instance of DashBoard and close on cascade move and detector modules.

        Returns
        -------
        bool
            True if the DashBoard (and its extensions) has been closed, False if an extension refused to quit or if
            an error occurred.

        See Also
        --------
        quit_fun
        """
        if self.experiment_manager is not None:  # the loaded experiment, then one edited in the manager's window
            if self.experiment_manager.settle_unsaved_loaded('quitting') == 'cancel':
                return False
            if self.experiment_manager.settle_unsaved_shown('quitting') == 'cancel':
                return False
        try:
            for extension in list(self.extensions.values()):  # a list as quitting unregisters the extension
                if hasattr(extension, "quit_fun"):
                    if not extension.quit_fun(external_call=True):
                        return False

            self.connect_leco(connect=False)
            self.remote_timer.stop()

            for mov in self.actuators_modules:
                try:
                    mov.init_signal.disconnect(self.update_init_tree)
                except TypeError:
                    pass
            for det in self.detector_modules:
                try:
                    det.init_signal.disconnect(self.update_init_tree)
                except TypeError:
                    pass

            # Removing control modules, including the ones still being loaded (not yet in the ModulesManager)
            self.remove_modules(self.module_creator.stop_loading())
            self.remove_actuators(self.actuators_modules)
            self.remove_detectors(self.detector_modules)
            self.remove_devices()
            self.instruments_panel.stop_following()  # its widget goes with the Dashboard's

            self.experiment_manager.quit_fun()
            self.state_manager.quit_fun()
            self.overshooter.quit_fun()
            self.roi_manager.quit_fun()
            for manager in self.extra_managers.values():
                manager.quit_fun()
            self.extension_manager.quit_fun()  # and the extensions loaded from its menu

            # Removing dock areas (I don't know what this is for)
            areas = self.dockarea.tempAreas[:]
            for area in areas:
                area.win.close()

            super().quit_fun()
            return True

        except Exception as e:
            logger.exception(str(e))
            return False

    def restart_fun(self, ask=False):
        ret = False
        mssg = QMessageBox()
        if ask:
            mssg.setText(
                "You have to restart the application to take the"
                " modifications into account!",
            )
            mssg.setInformativeText("Do you want to restart?")
            mssg.setStandardButtons(QMessageBox.StandardButton.Ok | QMessageBox.StandardButton.Cancel)
            ret = mssg.exec()

        if ret == QMessageBox.StandardButton.Ok or not ask:
            self.quit_fun()
            subprocess.call([sys.executable, __file__])

    def load_layout_state(self, file=None):
        """
        Load and restore a layout state from the select_file obtained pathname file.

        The rows of the devices are placed first, as the file says (their docks must exist to be arranged).

        See Also
        --------
        utils.select_file
        """
        if isinstance(file, bool):  # the "checked" state sent by a triggered action is not a file
            file = None
        try:
            if file is None:  # asked here, not by layout_mod.load_layout_state: the placements are read first
                file = layout_mod.select_file(start_path=get_set_layout_path(), save=False, ext='dock')
            if file is None:
                return
            placements = layout_mod.read_layout_file(file).get(DEVICE_PLACEMENT_KEY, {})
            self.instruments_model.restore_placements(placements)  # the rows' docks exist before the restoration
            utils_docks = (self.settings_dock, self.rois_dock, self.controls_dock)
            shown = [not dock.isHidden() for dock in utils_docks]
            file = layout_mod.load_layout_state(self.dockarea, file)
            self.settings.child("loaded_files", "layout_file").setValue(file)
            # the utility docks are not in a layout: the restoration put them back at the bottom, shown.
            # They are moved aside again, and are shown only if they were
            self.move_utils_docks()
            for dock, show in zip(utils_docks, shown):
                dock.setVisible(show)
            # a dock that is not part of the layout may have been added to the area by the restoration
            self._place_notes_dock()
        except Exception as e:
            logger.exception(str(e))

    def save_layout_state(self, file=None):
        """
        Save the current layout state in the select_file obtained pathname file.
        The layout is saved as json, with the placement of each device row.

        See Also
        --------
        utils.select_file
        """
        if isinstance(file, bool):  # the "checked" state sent by a triggered action is not a file
            file = None
        try:
            layout_mod.save_layout_state(self.dockarea, file,
                                         extra={DEVICE_PLACEMENT_KEY: self.instruments_model.placements()})
        except Exception as e:
            logger.exception(str(e))

    @property
    def experiment_layout_file(self) -> Path:
        """The layout file of the experiment loaded in the Dashboard: saved on demand, loaded with the experiment"""
        return get_set_layout_path().joinpath((self.loaded_name or self.selected_name) + ".dock")

    def save_experiment_layout_state(self, *args):
        """Save the layout as the one of the loaded experiment, with no file dialog

        Not while an experiment is loading, nor after a failed load: the docks would not be the ones of the
        experiment which names the file. Before any load, the file is the one of the selected experiment.
        """
        manager = self.experiment_manager
        if manager.load_attempted and not manager.is_loaded:
            logger.warning('The layout is not saved: the experiment is not completely loaded')
            return
        self.save_layout_state(self.experiment_layout_file)

    def compact_manager(self, actuators: bool) -> ActuatorCompactDock | DetectorCompactDock:
        """The compact Actuators (or Detectors) dock, created and shown the first time it is needed"""
        if actuators:
            if self.compact_actuator_manager is None:
                self.create_compact_actuator_manager()
                if self.compact_detector_manager is not None:
                    self.compact_actuator_manager.show('bottom', self.compact_detector_manager.dock)
                else:
                    self.compact_actuator_manager.show('top')
                    if self.loaded_name is None:  # a loading places it once done, or its layout does
                        self._place_instruments_dock()
            return self.compact_actuator_manager
        if self.compact_detector_manager is None:
            self.create_compact_detector_manager()
            self.compact_detector_manager.show('top')
            if self.loaded_name is None:  # a loading places it once done, or its layout does
                self._place_instruments_dock()
        return self.compact_detector_manager

    def remove_from_compact_manager(self, actuators: bool, toolbar: QtWidgets.QToolBar):
        """Take a row that is not a module's (a device's) out of a compact dock, closed once empty"""
        compact = self.compact_actuator_manager if actuators else self.compact_detector_manager
        if compact is None:
            return
        if compact.remove_widget(toolbar):
            compact.close()
            if actuators:
                self.compact_actuator_manager = None
            else:
                self.compact_detector_manager = None
        toolbar.setParent(None)

    def create_compact_actuator_manager(self):
        self.compact_actuator_manager = ActuatorCompactDock(
            "Actuators",
            self.dockarea,
            orientation=Qt.Orientation.Vertical,
            layout_config_path=('pymodaq', 'actuator', 'compact_dock_layout'),
        )

    def create_compact_detector_manager(self):
        self.compact_detector_manager = DetectorCompactDock(
            "Detectors",
            self.dockarea,
            orientation=Qt.Orientation.Vertical,
            layout_config_path=('pymodaq', 'viewer', 'compact_dock_layout'),
        )

    def add_move_from_extension(
        self, *args, modules: list[PluginInfo] = None,
        **kwargs,
    ):
        """ For backcompatibility"""
        self.module_creator.add_move_from_extension(*args, modules=modules, **kwargs)

    @property
    def docks_viewer(self):
        return self._docks_viewer

    @property
    def n_docks_viewer(self) -> int:
        return len(self._docks_viewer)

    def add_det(self,
                plug_name,
                plug_type: DAQTypesEnum | str = DAQTypesEnum.DAQ0D,
                plug_subtype: str = None) -> DAQ_Viewer:

        det_mod_tmp = self.create_detector(plug_name, plug_type)

        self.set_detector_type(det_mod_tmp, plug_type, plug_subtype)

        self.add_detector(det_mod_tmp)
        return  det_mod_tmp

    def add_detector(self, detector: DAQ_Viewer):

        # Create compact manager if needed
        if self.compact_detector_manager is None:
            self.compact_detector_manager = DetectorCompactDock(
                "Detectors",
                self.dockarea,
                orientation=Qt.Orientation.Vertical,
                layout_config_path=('pymodaq', 'viewer', 'compact_dock_layout'),
            )
            self.compact_detector_manager.show("top")
            if self.loaded_name is None:  # a loading places it once done, or its layout does
                self._place_instruments_dock()

        # Create individual detector dock
        self.docks_viewer.append(Dock(detector.title, size=(350, 350)))
        if self.n_docks_viewer == 1:
            self.dockarea.addDock(self.docks_viewer[-1], "bottom")
            self.dockarea.moveDock(self.settings_dock, 'right', None)
            self.settings_dock.setVisible(False)
            self.dockarea.moveDock(self.rois_dock, 'right', None)
            self.rois_dock.setVisible(False)
            self.dockarea.moveDock(self.controls_dock, 'right', None)
            self.controls_dock.setVisible(False)
            self._place_notes_dock()
        else:
            self.dockarea.addDock(self._docks_viewer[-1], "right", self._docks_viewer[-2])

        self.compact_detector_manager.add_module(detector)
        self._docks_viewer[-1].addWidget(detector.parent)
        return detector

    def create_detector(self, name: str, daq_type: DAQTypesEnum) -> DAQ_Viewer:
        widget = QtWidgets.QWidget()

        det_mod_tmp = DAQ_Viewer(
            widget,
            title=name,
            daq_type=daq_type.name,
            settings_dock=self.settings_dock,
            rois_dock=self.rois_dock,
        )
        return det_mod_tmp

    def set_detector_type(self, detector: DAQ_Viewer, daq_type: DAQTypesEnum, class_name: str):
        detector.detector = SelectedModule(daq_type, class_name)  # will fire instrument_changed when done

    def move_utils_docks(self, position='right'):
        self.dockarea.moveDock(self.settings_dock, position, None)
        self.settings_dock.setVisible(False)
        self.dockarea.moveDock(self.rois_dock, position, None)
        self.rois_dock.setVisible(False)
        self.dockarea.moveDock(self.controls_dock, position, None)
        self.controls_dock.setVisible(False)
        self._place_notes_dock()

    def override_det_from_extension(self, overriden_grabbers: Sequence[str] = None):
        """(Experimental) If an extension adding detectors within the Dashboard need to,
         it could call this method.

        Then if some other extension trigger a grab from it, the request of a grab won't be done twice

        Parameters
        ----------
        overriden_grabbers: Sequence[str]
            sequence of detector names whose corresponding modules should set their
            attribute override_grab_from_extension to True.
        """
        if overriden_grabbers is not None:
            for mod_name in overriden_grabbers:
                mod = self.modules_manager.get_mod_from_name(mod_name, "det")
                if mod is not None:
                    mod.override_grab_from_extension = True

    def add_det_from_extension(
            self, *args,
            modules: list[PluginInfo] = None,
            callback: Callable = None,
            **kwargs,
    ):
        """ For backcompatibility

        """
        self.module_creator.add_det_from_extension(*args, modules=modules, callback=callback, **kwargs)


    # def set_remote_configuration(self, filename):
    #     if not isinstance(filename, Path):
    #         filename = Path(filename)
    #     ext = filename.suffix
    #     if ext == ".xml":
    #         self.remote_file = filename
    #         self.remote_manager.remote_changed.connect(self.activate_remote)
    #         self.remote_manager.set_file_remote(filename, show=False)
    #         self.settings.child("loaded_files", "remote_file").setValue(filename)
    #         self.remote_manager.set_remote_configuration()
    #         self.remote_widget.layout().addWidget(self.remote_manager.remote_settings_tree)
    #         self.get_action('show_remote').trigger()

    # def activate_remote(self, remote_action, activate_all=False):
    #     """
    #     remote_action = dict(action_type='shortcut' or 'joystick',
    #                         action_name='blabla',
    #                         action_dict= either:
    #                             dict(shortcut=action.child(('shortcut')).value(), activated=True,
    #                              name=f'action{ind:02d}', action=action.child(('action')).value(),
    #                               module_name=module, module_type=module_type)
    #
    #                             or:
    #                              dict(joystickID=action.child(('joystickID')).value(),
    #                                  actionner_type=action.child(('actionner_type')).value(),
    #                                  actionnerID=action.child(('actionnerID')).value(),
    #                                  activated=True, name=f'action{ind:02d}',
    #                                  module_name=module, module_type=module_type)
    #
    #     """
    #     if remote_action["action_type"] == "shortcut":
    #         if remote_action["action_name"] not in self.shortcuts:
    #             self.shortcuts[remote_action["action_name"]] = QtWidgets.QShortcut(
    #                 QtGui.QKeySequence(remote_action["action_dict"]["shortcut"]),
    #                 self.dockarea,
    #             )
    #         self.activate_shortcut(
    #             self.shortcuts[remote_action["action_name"]],
    #             remote_action["action_dict"],
    #             activate=remote_action["action_dict"]["activated"],
    #         )
    #
    #     elif remote_action["action_type"] == "joystick":
    #         if not self.ispygame_init:
    #             self.init_pygame()
    #
    #         if remote_action["action_name"] not in self.joysticks:
    #             self.joysticks[remote_action["action_name"]] = remote_action[
    #                 "action_dict"
    #             ]

    def init_pygame(self):
        try:
            import pygame

            self.pygame = pygame
            pygame.init()
            pygame.joystick.init()
            joystick_count = pygame.joystick.get_count()
            self.joysticks_obj = []
            for ind in range(joystick_count):
                self.joysticks_obj.append(dict(obj=pygame.joystick.Joystick(ind)))
                self.joysticks_obj[-1]["obj"].init()
                self.joysticks_obj[-1]["id"] = self.joysticks_obj[-1]["obj"].get_id()

            self.remote_timer.timeout.connect(self.pygame_loop)
            self.ispygame_init = True
            self.remote_timer.start(10)

        except ImportError as e:
            logger.warning("No pygame module installed. Needed for joystick control")

    def pygame_loop(self):
        """
        check is event correspond to any
         dict(joystickID=action.child(('joystickID')).value(),
             actionner_type=action.child(('actionner_type')).value(),
             actionnerID=action.child(('actionnerID')).value(),
             activated=True, name=f'action{ind:02d}',
             module_name=module, module_type=module_type)
        contained in self.joysticks
        """

        for action_dict in self.joysticks.values():
            if (
                action_dict["activated"]
                and action_dict["actionner_type"].lower() == "axis"
            ):
                if action_dict["module_type"] == "act":
                    joy = utils.find_dict_in_list_from_key_val(
                        self.joysticks_obj, "id", action_dict["joystickID"],
                    )
                    val = joy["obj"].get_axis(action_dict["actionnerID"])
                    if abs(val) > 1e-4:
                        module = self.modules_manager.get_mod_from_name(
                            action_dict["module_name"], mod=action_dict["module_type"],
                        )
                        action = getattr(module, action_dict["action"])
                        if module.move_done_bool:
                            action(
                                val
                                * 1
                                * module.settings.child(
                                    module._hw_settings_name, "epsilon"
                                ).value()
                            )

        # # For other actions use the event loop
        for event in self.pygame.event.get():  # User did something.
            selection = dict([])
            if "joy" in event.dict:
                selection.update(dict(joy=event.joy))
            if event.type == self.pygame.JOYBUTTONDOWN:
                selection.update(dict(button=event.button))
            elif event.type == self.pygame.JOYAXISMOTION:
                selection.update(dict(axis=event.axis, value=event.value))
            elif event.type == self.pygame.JOYHATMOTION:
                selection.update(dict(hat=event.hat, value=event.value))
            if len(selection) > 1:
                for action_dict in self.joysticks.values():
                    if action_dict["activated"]:
                        module = self.modules_manager.get_mod_from_name(
                            action_dict["module_name"], mod=action_dict["module_type"],
                        )
                        if action_dict["module_type"] == "det":
                            action = getattr(module, action_dict["action"])
                        else:
                            action = getattr(module, action_dict["action"])

                        if action_dict["joystickID"] == selection["joy"]:
                            if (
                                action_dict["actionner_type"].lower() == "button"
                                and "button" in selection
                            ):
                                if action_dict["actionnerID"] == selection["button"]:
                                    action()
                            elif (
                                action_dict["actionner_type"].lower() == "hat"
                                and "hat" in selection
                            ):
                                if action_dict["actionnerID"] == selection["hat"]:
                                    action(selection["value"])

        QtWidgets.QApplication.processEvents()

    def activate_shortcut(self, shortcut, action=None, activate=True):
        """
        action = dict(shortcut=action.child(('shortcut')).value(), activated=True,
         name=f'action{ind:02d}',
                             action=action.child(('action')).value(), module_name=module)
        Parameters
        ----------
        shortcut
        action
        activate

        Returns
        -------

        """
        if activate:
            shortcut.activated.connect(self.create_activated_shortcut(action))
        else:
            try:
                shortcut.activated.disconnect()
            except Exception:
                pass

    def create_activated_shortcut(self, action):
        module = self.modules_manager.get_mod_from_name(
            action["module_name"], mod=action["module_type"],
        )
        if action["module_type"] == "det":
            return lambda: getattr(module, action["action"])()
        else:
            return lambda: getattr(module, action["action"])()

    @property
    def move_modules(self):
        """
        for back compatibility
        """
        return self.actuators_modules

    @property
    def selected_name(self) -> str:
        """The experiment selected in the lists (the Experiment dock's, the manager's): selecting one does not
        load it, see :attr:`loaded_name`"""
        return self.experiment_manager.entry

    @property
    def loaded_name(self) -> str | None:
        """The experiment loaded in the Dashboard; None until one is (an unnamed one, once saved)

        Its layouts, states and ROIs are named after it.
        """
        return self.experiment_manager.applied_entry_name

    @property
    def loaded_file(self) -> Path | None:
        """The file of the experiment loaded in the Dashboard (:attr:`loaded_name`); None until one is"""
        name = self.loaded_name
        return None if name is None else self.experiment_manager.entry_path_from_name(name)

    @property
    def experiment_file(self) -> Path:
        """Deprecated: :attr:`loaded_file`, or the selected experiment's file until one is loaded"""
        deprecation_msg('Dashboard.experiment_file is deprecated: use loaded_file (the loaded experiment)')
        return self.experiment_manager.entry_path_from_name(self.loaded_name or self.selected_name)

    @property
    def experiment_name(self) -> str:
        """Deprecated: :attr:`loaded_name`, or :attr:`selected_name` until one is loaded"""
        if self.loaded_name is None:
            deprecation_msg('Dashboard.experiment_name is deprecated: nothing is loaded, this is selected_name')
            return self.selected_name
        deprecation_msg('Dashboard.experiment_name is deprecated: use loaded_name (the loaded experiment)')
        return self.loaded_name

    def _update_init_tree_for(self, modules, settings_key):
        for mod in modules:
            name = "".join(mod.title.split())  # remove empty spaces
            if mod.title not in [
                child.title()
                for child in putils.iter_children_params(
                    self.settings.child(settings_key), []
                )
            ]:
                self.settings.child(settings_key).addChild(
                    {"title": mod.title, "name": name, "type": "led", "value": False}
                )
            self.settings.child(settings_key, name).setValue(mod.initialized_state)

    def update_init_tree(self):
        self._update_init_tree_for(self.actuators_modules, "actuators")
        self._update_init_tree_for(self.detector_modules, "detectors")

    # ── Capabilities devices and the Instruments panel ───────────────────────

    def update_instruments(self):
        """Show the current legacy modules in the Instruments panel, grouped by controller, with what the loaded
        experiment says of them"""
        from pymodaq.utils.managers.experiment.experiment_manager import legacy_detail_params

        loaded = self.experiment_manager.loaded if self.experiment_manager is not None else None
        self.instruments_model.set_legacy_modules(
            self.actuators_modules + self.detector_modules,
            details_of=lambda module: legacy_detail_params(loaded, module.title) if loaded is not None else [])

    @property
    def devices(self) -> list[DeviceInstrument]:
        """The Capabilities devices of the Dashboard"""
        return self.instruments_model.devices

    def load_devices(self, devices: list[DeviceInfo], open_devices: bool = True) -> list[DeviceInstrument]:
        """Add the devices of an experiment, and open the ones to open at load (none if not *open_devices*)

        A device that cannot be loaded (its class is not installed any more, it fails its checks) is reported and
        skipped. A quantity in use in the experiment that the device no longer declares is dropped with a
        warning; one it declares but the experiment does not know is left unticked.
        """
        from pymodaq.control_modules.devices.connection import connection_state
        from pymodaq.control_modules.devices.discovery import load_device_class
        from pymodaq.control_modules.devices.device_registry import DeviceKey, DeviceRegistry

        added = []
        for info in devices:
            if self.instruments_model.has_title(info.title):
                message = f'The device {info.title} is not loaded: an instrument has the same title'
                logger.error(message)
                self.update_status(message, log_type='log')
                continue
            try:
                klass = load_device_class(info.device)
                key = DeviceKey(klass, info.controller_id)
                # the experiment gives the connection settings only: an older entry holds the others too
                state = connection_state(getattr(klass, 'params', []), info.settings_state)
                shared = DeviceRegistry.get().is_known(key)
                controller = DeviceRegistry.get().attach(key, klass, state)
            except Exception as e:
                logger.exception(f'The device {info.title} ({info.device}) could not be loaded: {e}')
                self.update_status(f'The device {info.title} ({info.device}) could not be loaded: {e}',
                                   log_type='log')
                continue
            if shared:
                self._warn_other_connection(info.title, controller, state)
            pending = self._add_setting_quantities(info.title, controller, info.setting_quantities)
            instrument = DeviceInstrument(controller, info.title, controller_id=info.controller_id,
                                          open_at_load=info.do_init, pending_setting_quantities=pending)
            names = {item.name for item in instrument.items}
            vanished = sorted(info.in_use - names)
            if vanished:
                logger.warning(f'{info.title} no longer declares {vanished}: dropped from the quantities in use')
            self._device_keys[info.title] = key
            self._write_back_connection(info.title, controller)
            self.instruments_model.add(instrument, in_use=info.in_use & names,  # the title is free: checked above
                                       names={head: name for head, name in info.names.items() if head in names},
                                       quantity_settings=info.quantity_settings, hidden_parts=info.hidden_parts)
            self._quantity_modules[info.title] = quantity_modules(controller, info.title)
            self.modules_manager.add_modules(self._quantity_modules[info.title])
            if info.do_init and open_devices:
                instrument.initialize(True)
            added.append(instrument)
        return added

    def _add_setting_quantities(self, title: str, controller, setting_quantities: dict[str, str]) -> dict[str, str]:
        """Make the settings entries of the experiment quantities of the device *title*; returns those its settings
        don't hold yet (added by the plugin when it opens: tried again then)"""
        from pymodaq.control_modules.devices.setting_domain import count_param_entries, params_of
        pending = {}
        for name, access in setting_quantities.items():
            if name in [q.name for q in controller.setting_quantities]:
                continue  # the controller is shared, another device made it one already
            if count_param_entries(params_of(controller.settings), name) == 0:
                pending[name] = access
                continue
            try:
                controller.add_setting_quantity(name, access)
            except ValueError as error:
                logger.warning(f'{title}: the setting {name!r} is no longer used as a quantity: {error}')
        return pending

    def _write_back_connection(self, title: str, controller) -> None:
        """Write the connection settings of the device *title* in the loaded experiment when they change

        Devices sharing a controller share its settings tree: each writes its own entry, so they stay equal.
        """
        from pymodaq.control_modules.devices.connection import is_connection

        def slot(_param, changes, title=title, settings=controller.settings):
            for param, change, data in changes:
                if change == 'value' and is_connection(param):
                    self.experiment_manager.set_device_setting(title, tuple(settings.childPath(param)), data)

        controller.settings.sigTreeStateChanged.connect(slot)
        self._connection_slots[title] = (controller.settings, slot)

    def _warn_other_connection(self, title: str, controller, state: dict | None) -> None:
        """Warn when the device *title* shares a controller already attached but has other connection settings:
        the first device's are used"""
        from pymodaq.control_modules.devices.connection import is_connection, state_values

        if state is None:
            return
        used = {}
        stack = list(controller.settings.children())
        while stack:
            param = stack.pop()
            stack.extend(param.children())
            if is_connection(param):
                used[tuple(controller.settings.childPath(param))] = param.value()
        different = {path: (value, used[path]) for path, value in state_values(state).items()
                     if path in used and value != used[path]}
        if different:
            details = ', '.join(f"{'/'.join(path)}: {value!r}, {kept!r} used"
                                for path, (value, kept) in different.items())
            message = (f'The device {title} shares its hardware with a device loaded before it, whose connection '
                       f'settings are used ({details})')
            logger.warning(message)
            self.update_status(message, log_type='log')

    def remove_devices(self, devices: list[DeviceInstrument] = None):
        """Remove these devices (all of them by default): their rows and viewers go, and each lets go of its
        device thread (the last one closes the device)"""
        from pymodaq.control_modules.devices.device_registry import DeviceRegistry

        for instrument in list(self.devices if devices is None else devices):
            self.instruments_model.remove(instrument)
            settings, slot = self._connection_slots.pop(instrument.title, (None, None))
            if settings is not None:
                settings.sigTreeStateChanged.disconnect(slot)
            modules = self._quantity_modules.pop(instrument.title, [])
            self.modules_manager.remove_modules(modules)
            for module in modules:
                module.dispose()
            self.modules_manager.hub.forget(instrument.controller)  # its pending requests fail, its readings go
            key = self._device_keys.pop(instrument.title, None)
            if key is not None:
                DeviceRegistry.get().detach(key)

    def do_stuff_from_out_bounds(self, out_of_bounds: bool):
        if out_of_bounds:
            logger.warning("Some actuators reached their bounds")
            if self.extensions[ExtensionEnum.SCANNER] is not None:
                logger.warning("Stopping the DAQScan for out of bounds")
                self.extensions[ExtensionEnum.SCANNER].stop_scan()

    @property
    def extensions(self) -> dict[ExtensionEnum, 'CustomExt']:
        return self.extension_manager.loaded_extensions

    def stop_moves(self, *args, **kwargs):
        """
        Foreach module of the move module object list, stop motion.

        See Also
        --------
        stop_scan,  DAQ_Move_main.daq_move.stop_motion
        """
        if self.extensions[ExtensionEnum.SCAN] is not None:
            self.extensions[ExtensionEnum.SCAN].stop_scan()

        for mod in self.actuators_modules:
            mod.stop_motion()

    def setup_docks_and_widgets(self):
        # %% create logger dock
        self.logger_widget = QtWidgets.QWidget(windowTitle='Logger')
        self.logger_widget.setLayout(QtWidgets.QVBoxLayout())
        self.logger_widget.setVisible(False)

        self.logger_list = QtWidgets.QListWidget()
        self.logger_list.setMinimumWidth(300)

        splitter = QtWidgets.QSplitter(Qt.Orientation.Vertical)
        splitter.addWidget(self.settings_tree)
        splitter.addWidget(self.logger_list)
        self.logger_widget.layout().addWidget(splitter)

        self.remote_widget = QtWidgets.QWidget(windowTitle='Remote Manager')
        self.remote_widget.setLayout(QtWidgets.QVBoxLayout())
        self.remote_widget.layout().setContentsMargins(0, 0, 0, 0)
        self.remote_widget.setVisible(False)

        self.settings_dock = layout_mod.exclude_dock_from_layout(Dock('Settings', ))
        self.settings_dock.label.setDim(True)
        self.dockarea.addDock(self.settings_dock, position='right')
        self.settings_dock.setVisible(False)

        self.rois_dock = layout_mod.exclude_dock_from_layout(Dock('ROIs', ))
        self.rois_dock.label.setDim(True)
        self.dockarea.addDock(self.rois_dock, position='right')
        self.rois_dock.setParent(self.parent)
        self.rois_dock.setVisible(False)

        self.controls_dock = layout_mod.exclude_dock_from_layout(Dock('Controls', ))
        self.controls_dock.label.setDim(True)
        self.dockarea.addDock(self.controls_dock, position='right')
        self.controls_dock.setParent(self.parent)
        self.controls_dock.setVisible(False)

        self.instruments_panel = InstrumentsPanel(self.instruments_model)
        self.instruments_dock = Dock('Instruments', size=INSTRUMENTS_DOCK_SIZE)  # the name layout files know
        self.instruments_dock.setTitle('Experiment')
        self.instruments_dock.addWidget(self.instruments_panel.widget)
        self.dockarea.addDock(self.instruments_dock, position='left')
        self.device_host = DeviceHost(self.instruments_model, DashboardCommonDocks(self), self.dockarea,
                                      settings_dock=self.settings_dock)
        # bound methods, not lambdas capturing self: PySide6 hides the slots the model holds from the garbage
        # collector, so a lambda made a cycle (dashboard -> model -> lambda -> dashboard) that was never freed
        self.device_host.message.connect(self._log_device_message)
        self.device_host.source_clicked.connect(self.show_source)
        self.instruments_model.in_use_changed.connect(self._device_in_use_changed)
        self.instruments_model.row_name_changed.connect(self._device_row_name_changed)
        self.instruments_model.legacy_detail_changed.connect(self._legacy_detail_changed)
        self.instruments_model.quantity_setting_changed.connect(self._quantity_setting_changed)
        self.instruments_model.part_shown_changed.connect(self._device_part_shown_changed)
        self.instruments_model.quantities_changed.connect(self._device_quantities_changed)
        self.instruments_model.open_at_load_changed.connect(self._device_open_at_load_changed)

    def show_source(self, key: str) -> None:
        """Show where a row of the compact docks comes from: the Experiment dock, at the item *key* (a device's
        quantity, or the title of a module)"""
        self.show_instruments(True)
        container = self.instruments_dock.container()
        if hasattr(container, 'raiseDock'):  # in a group of tabs: its tab to the front (other containers have none)
            container.raiseDock(self.instruments_dock)
        self.instruments_panel.reveal(key)

    def _log_device_message(self, text: str) -> None:
        self.update_status(text, log_type='log')

    def _device_quantities_changed(self, instrument, _added: list, _removed: list) -> None:
        """A settings entry made a quantity of a device, or no longer: written in the loaded experiment (not for a
        device being removed: its choice stays in the experiment)"""
        from pymodaq.utils.managers.instruments.model import quantity_label
        if instrument not in self.instruments_model.instruments:
            return
        self._sync_quantity_modules(instrument)
        if self.experiment_manager is None:
            return
        self.experiment_manager.set_device_setting_quantities(
            instrument.title, {q.name: (q.access.value, quantity_label(q))
                               for q in instrument.controller.setting_quantities})

    def _sync_quantity_modules(self, instrument) -> None:
        """The quantity modules of a device follow its quantities: the extensions see one added or removed (the
        modules manager's signals)"""
        from pymodaq.utils.managers.modules.quantity_modules import QuantityActuator, QuantityDetector
        controller, title = instrument.controller, instrument.title
        modules = self._quantity_modules.get(title, [])
        caps = controller.capabilities
        names = {q.name for q in caps.quantities}
        gone = [module for module in modules if module.name not in names]
        if gone:
            self.modules_manager.remove_modules(gone)
            for module in gone:
                module.dispose()
        kept = [module for module in modules if module.name in names]
        had = {module.name for module in kept}
        new = ([QuantityActuator(controller, title, q) for q in caps.controls if q.name not in had]
               + [QuantityDetector(controller, title, q) for q in caps.measurements if q.name not in had])
        self._quantity_modules[title] = kept + new
        if new:
            self.modules_manager.add_modules(new)

    def _quantity_setting_changed(self, key: str, name: str, value) -> None:
        if self.experiment_manager is not None:
            self.experiment_manager.set_device_quantity_setting(key, name, value)

    def _legacy_detail_changed(self, title: str, path: tuple, value) -> None:
        if self.experiment_manager is not None:
            self.experiment_manager.set_legacy_detail(title, path, value)

    def _device_part_shown_changed(self, key: str, shown: bool) -> None:
        if self.experiment_manager is not None:
            self.experiment_manager.set_device_part_shown(key, self.instruments_model.item(key).label, shown)

    def _device_row_name_changed(self, key: str, name: str) -> None:
        if self.experiment_manager is not None:
            self.experiment_manager.set_device_row_name(key, name)

    def _device_in_use_changed(self, key, used: bool) -> None:
        if self.experiment_manager is not None:
            self.experiment_manager.set_device_in_use(key, used)

    def _device_open_at_load_changed(self, title: str, value: bool) -> None:
        if self.experiment_manager is not None:
            self.experiment_manager.set_device_info(title, 'init', value)

    def value_changed(self, param: Parameter):
        if param.name() == "log_level":
            logger.setLevel(param.value())

    def show_file_attributes(self, type_info="dataset"):
        """
        Switch the type_info value.

        In case of :
            * *scan* : Set parameters showing top false
            * *dataset* : Set parameters showing top false
            * *managers* : Set parameters showing top false.
            Add the save/cancel buttons to the accept/reject dialog
            (to save managers parameters in a xml file).

        Finally, in case of accepted managers type info,
        save the managers parameters in a xml file.

        =============== =========== ====================================
        **Parameters**    **Type**    **Description**
        *type_info*       string      The file type information between
                                        * scan
                                        * dataset
                                        * managers
        =============== =========== ====================================
        """
        dialog = QtWidgets.QDialog()
        vlayout = QtWidgets.QVBoxLayout()
        tree = ParameterTree()
        tree.setMinimumWidth(400)
        tree.setMinimumHeight(500)
        if type_info == "scan":
            tree.setParameters(self.scan_attributes, showTop=False)
        elif type_info == "dataset":
            tree.setParameters(self.dataset_attributes, showTop=False)

        vlayout.addWidget(tree)
        dialog.setLayout(vlayout)
        buttonBox = QDialogButtonBox(parent=dialog)
        buttonBox.addButton("Cancel", QDialogButtonBox.ButtonRole.RejectRole)
        buttonBox.addButton("Apply", QDialogButtonBox.ButtonRole.AcceptRole)
        buttonBox.rejected.connect(dialog.reject)
        buttonBox.accepted.connect(dialog.accept)

        vlayout.addWidget(buttonBox)
        dialog.setWindowTitle("Fill in information about this {}".format(type_info))
        res = dialog.exec()
        return res

    def update_status(self, txt: str, wait_time: int = None, log_type=None):
        """Show txt in the status bar and emit the status signal."""
        super().update_status(txt, wait_time)
        self.status_signal.emit(txt)
        logger.info(txt)

def load_dashboard_with_arguments(show_dashboard=True, load_extension=True):

    extensions_names = ExtensionEnum.values()
    # Command-line argument parsing
    parser = argparse.ArgumentParser(prog="dashboard",
                                     description="PyMoDAQ dashboard. "
                                                 "Command-line options only affect GUI initial state.",
                                     )

    parser.add_argument("-x", "--experiment", metavar="EXPERIMENT_NAME",
                        help="experiment name to load at startup")
    parser.add_argument("-c", "--config", metavar="CONFIG_NAME",
                        help="config name to execute (ignored if no experiment provided), deprecated, use -s for state")
    parser.add_argument("-s", "--state", metavar="STATE_NAME",
                        help="State name to execute (ignored if no experiment provided)")
    if load_extension:
        parser.add_argument("-e", "--extension", metavar="EXTENSION_NAME",
                            help="extension name to execute (ignored if no experiment provided), valid "
                                 'values are within: "' + '\" \"'.join(extensions_names) +'"')

    args, unknown_args = parser.parse_known_args()

    if load_extension:
        extension_name = args.extension.upper() if args.extension is not None else args.extension
    else:
        extension_name = None

    # If experiment name is supplied, load dashboard with this experiment
    if args.experiment:
        dashboard, extension, win = load_dashboard_with_experiment(
            experiment_name=args.experiment,
            extension_name=extension_name,
            state_name=args.state if args.state is not None else args.config,
            show_dashboard=show_dashboard
        )

    # If no command-line arguments are supplied, start empty
    else:
        win, dashboard = create_load_dashboard(show_dashboard=show_dashboard)
        extension = None
    return win, dashboard, extension


def create_load_dashboard(show_dashboard=True) -> tuple[SharedUI, DashBoard]:

    win, area = make_window(title='PyMoDAQ Dashboard')
    win.resize(1000, 500)

    shared_ui = SharedUI(win, show=show_dashboard)
    dashboard = DashBoard(area)
    dashboard.shared_ui = shared_ui
    shared_ui.affect_application(dashboard)
    return shared_ui, dashboard


def load_dashboard_with_experiment(experiment_name: str,
                                   extension_name: str = None,
                                   configuration_name: str = None,
                                   state_name: str = None,
                                   show_dashboard=True)  -> tuple[DashBoard, 'CustomExt', SharedUI]:

    """ Load the Dashboard using a given experiment then load an extension

    Parameters
    ----------
    configuration_name: str (deprecated, use state)
    state_name: str
    experiment_name: str
        The filename (without extension) defining the experiment to be loaded in the Dashboard
    extension_name: str
        The name of the extension. Either the builtins ones:
        * 'DAQScan'
        * 'DAQLogger'
        * 'DAQ_PID'
        * 'Bayesian'

        or the ones defined within a plugin
    show_dashboard: bool
        show dashboard at startup  or not (if no extension provided, it is shown)
    Returns
    -------

    """
    from pymodaq.utils.config import get_set_experiment_path
    shared_ui, dashboard = create_load_dashboard(show_dashboard=show_dashboard if extension_name is not None else True)

    experiment_path = get_set_experiment_path().joinpath(f'{experiment_name}.xml')
    experiment_name = experiment_path.stem
    extension = None

    if experiment_name in dashboard.experiment_manager.entries:
        dashboard.experiment_manager.entry = experiment_name
        if state_name is None:
            # backcompatibility
            state_name = configuration_name
        if state_name is not None:
            dashboard.state_manager.entry = state_name
        dashboard.experiment_manager.execute_entry(experiment_path, interactive=False)

        if extension_name in ExtensionEnum.names():
            extension = dashboard.extension_manager.load_extension(ExtensionEnum[extension_name])
        else:
            extension = None

    else:
        msgBox = QMessageBox()
        msgBox.setText(f"The default file specified in the configuration file does not exists!\n"
                       f"{experiment_name}\n"
                       f"Impossible to load the {extension_name} extension")
        msgBox.setStandardButtons(QMessageBox.StandardButton.Ok)
        ret = msgBox.exec()
    return dashboard, extension, shared_ui



def main():
    from pymodaq_gui.qt_utils import mkQApp
    # Create application and main window
    app = mkQApp('Dashboard')

    load_dashboard_with_arguments(show_dashboard=True)

    # SharedUI shows the dashboard on creation; preserve visibility changes
    # made while loading.
    # Run application
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
