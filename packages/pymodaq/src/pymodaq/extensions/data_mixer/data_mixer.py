from qtpy import QtWidgets, QtCore
from functools import partial
from pathlib import Path

from typing import Optional, TYPE_CHECKING

from pymodaq.control_modules.devices.controller import Owner
from pymodaq.control_modules.enums import DAQTypesEnum
from pymodaq.control_modules.utils import ControllerAndThread, QThreadProxy
from pymodaq.utils.managers.modules import ModuleType
from pymodaq.utils.managers.modules.loader import PluginInfo
from pymodaq_gui import utils as gutils
from pymodaq_utils.config import GlobalConfig as Config
from pymodaq_utils.logger import set_logger, get_module_name
from pymodaq_utils.utils import find_dict_in_list_from_key_val
from pymodaq_data.data import DataToExport

from pymodaq.utils.custom_ext import CustomExt

from pymodaq_gui.plotting.data_viewers.viewer import ViewerDispatcher
from pymodaq_gui.utils.widgets.qled import QLED
from pymodaq_gui.parameter import utils as putils


from pymodaq.extensions.data_mixer.model import get_models, DataMixerModel
from pymodaq.extensions.data_mixer.utils import DataMixerConfig

if TYPE_CHECKING:
    from pymodaq.control_modules.daq_viewer import DAQ_Viewer


logger = set_logger(get_module_name(__file__))

config = Config()

EXTENSION_NAME = 'Data Mixer'  # the name that will be displayed in the extension list in the
# dashboard
CLASS_NAME = 'DataMixer'  # this should be the name of your class defined below


class DataMixer(CustomExt):
    """Mixes the data of the selected detectors (legacy modules or device measurements, by key) with a model.

    Snap reads them once, as ``DataMixer``. Once the model is initialized, it also mixes the readings they get from
    whoever acquires them (a row's Grab, a scan...): passive, it listens and claims nothing; a mix is made once
    every selected detector has a new reading.
    """
    settings_name = 'DataMixerSettings'
    h5_base_group_name = 'DataMixer'
    models = get_models()
    params = [
        {'title': 'Models', 'name': 'models', 'type': 'group', 'expanded': True, 'visible': True,
         'children': [
             {'title': 'Models class:', 'name': 'model_class', 'type': 'list',
              'limits': [d['name'] for d in models]},
             {'title': 'Ini Model', 'name': 'ini_model', 'type': 'action'},
             {'title': 'Model params:', 'name': 'model_params', 'type': 'group', 'children': []},

         ]}]

    dte_computed_signal = QtCore.Signal(DataToExport)
    _snap_requested = QtCore.Signal()  # snap() called from another thread (the computed detector's) runs here

    def __init__(self, parent: gutils.DockArea, dashboard):
        super().__init__(parent, dashboard, add_toolbar_break=False)

        self.model_class: Optional[DataMixerModel] = None
        self._mixing = False  # once the model is initialized: mixing what the selected detectors acquire
        self._stop_listening: list = []
        self._listened: list[str] = []  # the detectors listened to (the selection when mixing started)
        self._latest: dict[str, DataToExport] = {}  # a new reading of each selected detector, since the last mix
        self._snapping = False  # a snap of its own answers itself: the readings it triggers are not mixed twice
        self.datamixer_config = DataMixerConfig()
        self.setup_ui()

        self.settings.child('models', 'ini_model').sigActivated.connect(
            self.get_action('ini_model').trigger)

    def get_set_model_params(self, model_name):
        self.settings.child('models', 'model_params').clearChildren()
        if len(self.models) > 0:
            model_class = find_dict_in_list_from_key_val(self.models, 'name', model_name)['class']
            params = getattr(model_class, 'params')
            self.settings.child('models', 'model_params').addChildren(params)

    def setup_docks_and_widgets(self):
        """Mandatory method to be subclassed to setup the docks layout

        """
        self.docks['settings'] = gutils.Dock('Settings')
        self.dockarea.addDock(self.docks['settings'])
        splitter = QtWidgets.QSplitter(QtCore.Qt.Orientation.Vertical)
        self.docks['settings'].addWidget(splitter)
        splitter.addWidget(self.modules_manager.settings_tree)
        self.modules_manager.tree.header().setVisible(False)
        self.modules_manager.settings.child('actuators').hide()
        self.modules_manager.settings.child('probe_detectors').hide()
        self.modules_manager.settings.child('probe_actuators').hide()
        self.modules_manager.settings.child('probe_detectors_results').hide()
        self.modules_manager.settings.child('probe_actuators_results').hide()

        splitter.addWidget(self.settings_tree)

        self.docks['computed'] = gutils.Dock('Computed data')
        self.dockarea.addDock(self.docks['computed'], 'right')

        self.area_computed = gutils.DockArea()
        self.docks['computed'].addWidget(self.area_computed)

        self.dte_computed_viewer = ViewerDispatcher(self.area_computed)

        if len(self.models) != 0:
            self.get_set_model_params(self.models[0]['name'])

    @property
    def config_path(self) -> Path:
        return self.datamixer_config.config_path

    def validate_config(self) -> bool:
        """ Read eventually saved settings from self.datamixer_config

        Example
        -------
        utility = find_key_in_nested_dict(self.datamixer_config.to_dict(), 'prediction')

        """
        return True

    def setup_actions(self):
        """Method where to create actions to be subclassed. Mandatory

        """
        combo_model = QtWidgets.QComboBox()
        combo_model.addItems([model['name'] for model in self.models])
        self.add_widget('models', combo_model, tip='List of available models')
        self.add_action('ini_model', 'Init Model', 'ini')
        self.add_widget('model_led', QLED, toolbar=self.toolbar)
        self.add_action('snap', 'Snap Detectors', 'snap',
                        'Snap all selected detectors')
        self.add_action('create_computed_detectors', 'Create Computed Detectors', 'Add_Step',
                        tip='Create a DAQ_Viewer Control Module')

    def stop(self):
        """ Programmatic method to stop any action in the extension

        Irrelevant for the DataMixer as it doesn't do anything on the control modules
        """
        pass

    def connect_things(self):
        """Connect actions and/or other widgets signal to methods"""
        self.connect_action('models', self.update_model_settings_from_action, signal_name='currentTextChanged')
        self.connect_action('ini_model', self.ini_model)
        self.dte_computed_signal.connect(self.plot_computed_results)
        self.connect_action('snap', self.snap)
        self._snap_requested.connect(self._snap)
        self.modules_manager.detectors_changed.connect(self.update_connect_detectors)
        self.connect_action('create_computed_detectors', self.create_computed_detectors)

    def update_model_settings_from_action(self, model: str):
        self.settings.child('models', 'model_class').setValue(model)

    def process_data(self, dte: DataToExport):
        if self.model_class is not None:
            dte_computed = self.model_class.process_dte(dte)
            self.dte_computed_signal.emit(dte_computed)

    def snap(self):
        """Read the selected detectors once, as DataMixer, and mix their data (a detector driven by someone else
        answers with that owner's next reading). Callable from any thread: the computed detector calls it from its
        hardware thread; the read is made in the DataMixer's"""
        self._snap_requested.emit()

    def _snap(self):
        self._snapping = True
        self.modules_manager.read(self.modules_manager.selected_detectors_name, self._on_snapped,
                                  owner=Owner.DATA_MIXER, check_do_override=False)

    def _on_snapped(self, dte: DataToExport, missing: dict):
        self._snapping = False
        self._latest = {}
        if missing:
            logger.warning(f'DataMixer: no data from {missing}')
        self.process_data(dte)

    def _on_reading(self, key: str, dte: DataToExport):
        if self._snapping or key not in self._listened:
            return
        self._latest[key] = dte
        if len(self._latest) == len(self._listened):
            mixed = DataToExport('DataMixer')
            for reading in (self._latest[key] for key in self._listened):
                mixed.append(reading)
            self._latest = {}
            self.process_data(mixed)

    def create_computed_detectors(self):
        id = self.dashboard.modules_manager.get_random_id()
        plugin = PluginInfo(
            id=id,
            name=f'DataMixer',
            class_name='DataMixer',
            type=ModuleType.Detector,
            daq_type=DAQTypesEnum.DAQ0D,
            controller=ControllerAndThread(name='DataMixer',
                                           thread=QThreadProxy(thread=self.thread(),
                                                               ),
                                           controller=self,
                                           is_master=False,
                                           id=id)
        )


        self.dashboard.module_creator.add_det_from_extension(
            modules=[plugin],
            callback=self._on_detector_added)

    def _on_detector_added(self, modules: list['DAQ_Viewer']):
        self.dashboard.module_creator.forget_callback(self._on_detector_added)
        datamixer_mod = self.dashboard.modules_manager.get_mod_from_name('DataMixer', 'det')
        datamixer_mod.settings.child(datamixer_mod._hw_settings_name, 'overridden_detectors').setOpts(
            limits=self.modules_manager.selected_detectors_name)
        self.set_action_enabled('create_computed_detectors', False)

    def update_connect_detectors(self, *_args):
        """Follow the current selection: listen to its detectors once mixing"""
        self.connect_detectors(False)
        if self._mixing:
            self.connect_detectors()

    def connect_detectors(self, connect=True):
        """Listen to the selected detectors' readings to mix them (or stop, if not *connect*)"""
        stops, self._stop_listening = self._stop_listening, []
        for stop in stops:
            stop()
        self._latest = {}
        self._listened = []
        if connect:
            self._listened = list(self.modules_manager.selected_detectors_name)
            self._stop_listening = [self.modules_manager.listen(key, partial(self._on_reading, key), whole=True)
                                    for key in self._listened]

    def plot_computed_results(self, dte):
        self.dte_computed_viewer.show_data(dte)

    def ini_model(self):
        if self.model_class is None:
            self.set_model()

        self.get_action('model_led').set_as_true()
        self.set_action_enabled('ini_model', False)
        self.settings.child('models', 'ini_model').setValue(True)
        self.set_action_enabled('models', False)
        self.settings.child('models', 'model_class').setOpts(enabled=False)
        self.modules_manager.settings_tree.setEnabled(False)

        self._mixing = True
        self.update_connect_detectors()

    def set_model(self):
        model_name = self.settings['models', 'model_class']
        self.model_class = find_dict_in_list_from_key_val(
            self.models, 'name', model_name)['class'](self)
        self.model_class.ini_model_base()

    def setup_menus_and_toolbars(self, menubar: QtWidgets.QMenuBar = None):
        self.create_dashboard_toolbar(add_break=False)

    def value_changed(self, param):
        """ Actions to perform when one of the param's value in self.settings is changed from the
        user interface

        For instance:
        if param.name() == 'do_something':
            if param.value():
                print('Do something')
                self.settings.child('main_settings', 'something_done').setValue(False)

        Parameters
        ----------
        param: (Parameter) the parameter whose value just changed
        """
        if param.name() == 'model_class':
            self.get_set_model_params(param.value())
            self.get_action('models').setCurrentText(param.value())
        elif param.name() in putils.iter_children(self.settings.child('models', 'model_params'), []):
            if self.model_class is not None:
                self.model_class.update_settings(param)

    def _quit_fun(self) -> bool:
        self._mixing = False
        self.connect_detectors(False)
        self.dashboard.remove_modules(['DataMixer'])
        return True


def main():
    import sys
    from pymodaq_gui.qt_utils import mkQApp
    from pymodaq.dashboard import load_dashboard_with_arguments
    from pymodaq.utils.gui_utils.loader_utils import create_extension

    app = mkQApp('Data Mixer')

    win, dashboard, _ = load_dashboard_with_arguments(show_dashboard=False,
                                                      load_extension=False,
                                                      )
    win.mainwindow.setVisible(False)
    win_ext, data_mixer = create_extension(dashboard, DataMixer, show_extension=True)
    sys.exit(app.exec())


if __name__ == '__main__':
    main()
