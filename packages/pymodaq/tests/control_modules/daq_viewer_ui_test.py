# -*- coding: utf-8 -*-
"""
Created the 03/10/2022

@author: Sebastien Weber
"""
import os
import pytest
from pytest import fixture

from pymodaq.control_modules.daq_viewer_ui.viewer_selector import SelectedModule
from pymodaq.utils.conftests import qtbotskip, main_modules_skip
from pymodaq.control_modules.daq_viewer_ui.ui_base import DAQ_Viewer_UI, options
from pymodaq.control_modules.enums import DAQTypesEnum
from pymodaq_gui.utils.dock import Dock
from qtpy import QtWidgets
from pymodaq.control_modules.thread_commands import UiToMainViewer
import qt_themes

from pymodaq_utils.config import GlobalConfig
config = GlobalConfig()


@fixture
def ini_daq_viewer_ui(qtbot):
    win = QtWidgets.QMainWindow()
    qtbot.addWidget(win)
    qt_themes.set_theme(theme=config('gui', 'style', 'theme')[0],
                        style=config('gui', 'style', 'style')[0])
    roi_dock = Dock('Rois')
    qtbot.addWidget(roi_dock)
    widget = QtWidgets.QWidget()
    win.setCentralWidget(widget)
    prog = DAQ_Viewer_UI(app=None,parent=widget, rois_dock=roi_dock)
    win.show()
    yield prog, qtbot
    prog.close()
    prog.parent.close()
    roi_dock.close()
    QtWidgets.QApplication.processEvents()


def test_api_attributes(ini_daq_viewer_ui):
    """Make sure the API attribute and methods used from other modules are present
    """
    daq_viewer, qtbot = ini_daq_viewer_ui
    attributes = daq_viewer.__dir__()[:]
    assert 'command_sig' in attributes
    assert 'title' in attributes
    assert 'detector' in attributes
    assert 'add_setting_tree' in attributes
    assert 'add_viewer' in attributes
    assert 'do_init' in attributes
    assert 'detector_init' in attributes
    assert 'do_grab' in attributes
    assert 'do_snap' in attributes



def test_signals(ini_daq_viewer_ui):
    """Testing that the triggering of actions and push buttons sends the correct signal to external application"""
    daq_viewer, qtbot = ini_daq_viewer_ui

    daq_viewer.detector_init = True

    with qtbot.waitSignal(daq_viewer.command_sig) as blocker:
        daq_viewer.get_action('grab').trigger()
    assert blocker.args[0].command == 'grab'
    assert blocker.args[0].attribute

    with qtbot.waitSignal(daq_viewer.command_sig) as blocker:
        daq_viewer.get_action('grab').trigger()
    assert blocker.args[0].command == UiToMainViewer.GRAB
    assert not blocker.args[0].attribute

    with qtbot.waitSignal(daq_viewer.command_sig) as blocker:
        daq_viewer.get_action('snap').trigger()
    assert blocker.args[0].command == UiToMainViewer.SNAP

    daq_viewer.detector_init = False

    assert daq_viewer.viewer_types[0] == DAQTypesEnum.DAQ0D.to_viewer_type()

    MOD = SelectedModule(daq_type=DAQTypesEnum.DAQ1D, module_name='Mock')
    with qtbot.waitSignal(daq_viewer.command_sig) as blocker:
        daq_viewer.detector = MOD
    assert blocker.args[0].command == UiToMainViewer.DETECTOR_CHANGED
    assert blocker.args[0].attribute == MOD

    assert daq_viewer.viewer_types[0] == MOD.daq_type.to_viewer_type()


    with qtbot.waitSignal(daq_viewer.command_sig) as blocker:
        daq_viewer.get_action('ini_detector').trigger()

    assert blocker.args[0].command == UiToMainViewer.INIT
    assert blocker.args[0].attribute[0]
    assert blocker.args[0].attribute[1] == MOD

    daq_viewer.detector_init = True  # in real implementation of the DAQ_Viewer, this command is called
    #after the right return from the plugin instrument

    assert daq_viewer.is_action_enabled('save_current')

    with qtbot.waitSignal(daq_viewer.command_sig) as blocker:
        daq_viewer.get_action('save_current').trigger()
    assert blocker.args[0].command == UiToMainViewer.SAVE_CURRENT

    with qtbot.waitSignal(daq_viewer.command_sig) as blocker:
        daq_viewer.get_action('background_subtract').trigger()
    assert blocker.args[0].command == UiToMainViewer.DO_BKG
    assert blocker.args[0].attribute

    with qtbot.waitSignal(daq_viewer.command_sig) as blocker:
        daq_viewer.get_action('background_snap').trigger()
    assert blocker.args[0].command == UiToMainViewer.TAKE_BKG



def test_update_viewers(ini_daq_viewer_ui):
    daq_viewer, qtbot = ini_daq_viewer_ui

    assert len(daq_viewer.viewers) == 1

    data_dims = ['Viewer0D', 'Viewer2D']
    daq_viewer.update_viewers(data_dims)

    assert len(daq_viewer.viewers) == len(data_dims)
    assert daq_viewer.viewer_types == data_dims

    v0 = daq_viewer.viewers[0]

    data_dims = ['Viewer0D', 'Viewer1D', 'Viewer2D']
    daq_viewer.update_viewers(data_dims)
    assert len(daq_viewer.viewers) == len(data_dims)
    assert daq_viewer.viewer_types == data_dims
    assert daq_viewer.viewers[0] is v0

    daq_viewer.update_viewers([])
    assert len(daq_viewer.viewers) == 0


def test_close_closes_detached_roi_widget(qtbot):
    """A detached (floating) ROI widget has no parent: regression test for
    https://github.com/PyMoDAQ/PyMoDAQ/issues/1435 where it stayed open and visible
    after closing the DAQ_Viewer, blocking the application from quitting.
    """
    win = QtWidgets.QMainWindow()
    qtbot.addWidget(win)
    roi_dock = Dock('Rois')
    qtbot.addWidget(roi_dock)
    widget = QtWidgets.QWidget()
    win.setCentralWidget(widget)
    daq_viewer = DAQ_Viewer_UI(app=None, parent=widget, rois_dock=roi_dock)
    win.show()

    daq_viewer.update_viewers(['Viewer2D'])
    view = daq_viewer.viewers[0].view
    view._rois_panel._detached = True
    view._rois_panel.show(True)
    assert view.roi_widget.isVisible()

    daq_viewer.close()

    assert not view.roi_widget.isVisible()

    widget.close()
    roi_dock.close()
    QtWidgets.QApplication.processEvents()


@fixture
def memory_config(monkeypatch):
    from pymodaq.control_modules import ui_utils
    from pymodaq_utils.config import ConfigError

    class MemoryConfig:
        """The configuration, what is set being kept here: the user's file is written when pytest quits"""
        def __init__(self):
            self.stored = {('pymodaq', 'viewer', 'default_acquisition'): ['grab', 'snap']}

        def __call__(self, *path):
            if path in self.stored:
                return self.stored[path]
            if 'acquisition_mode' in path:
                raise ConfigError('never picked')
            return config(*path)

        def __setitem__(self, path, value):
            self.stored[path] = value

    memory = MemoryConfig()
    monkeypatch.setattr(ui_utils, 'config', memory)
    return memory


def test_the_source_button_replaces_the_selector_in_a_dock(ini_daq_viewer_ui, qtbot):
    daq_viewer, _ = ini_daq_viewer_ui
    assert daq_viewer.get_action('selector').action.isVisible() and not daq_viewer._source_place.isVisible()
    daq_viewer.set_module_look(True)
    assert not daq_viewer.get_action('selector').action.isVisible() and daq_viewer._source_place.isVisible()
    daq_viewer.detector = SelectedModule(DAQTypesEnum.DAQ2D, 'Mock')
    assert daq_viewer.source_button.toolTip().startswith('DAQ2D/Mock')

    menu = daq_viewer.source_button.menu()
    menu.aboutToShow.emit()
    assert menu.actions()[0].isEnabled()
    daq_viewer.detector_init = True
    menu.aboutToShow.emit()
    assert not menu.actions()[0].isEnabled()  # the detector is not changed while initialized
    assert daq_viewer.source_button.isEnabled()


def test_its_toolbar_fits_its_width_on_its_own_only(ini_daq_viewer_ui, qtbot):
    """In a dock, the dock fits it with its other rows"""
    daq_viewer, _ = ini_daq_viewer_ui
    toolbar, extras = daq_viewer.toolbar, daq_viewer.extras
    window = QtWidgets.QMainWindow()
    qtbot.addWidget(window)
    window.addToolBar(toolbar)  # as SharedUI does; a floating one is as wide as it needs
    extras.set_pinned('save', True)

    def fit(width):
        toolbar.width = lambda: width  # what the layout would give it
        daq_viewer._fitter.fit()

    fit(5000)
    assert extras.is_shown('save')
    fit(10)
    assert not extras.is_shown('save') and extras.is_pinned('save')
    fit(5000)
    assert extras.is_shown('save')
    daq_viewer.set_module_look(True)
    fit(10)
    assert extras.is_shown('save')
    window.removeToolBar(toolbar)
    toolbar.setParent(None)  # not deleted with the window: the settings of the module, closed after it, use its actions


def test_background_subtraction_shows_on_the_toolbar_while_on(ini_daq_viewer_ui):
    daq_viewer, _ = ini_daq_viewer_ui
    daq_viewer.extras.restore_pins({})  # whatever the user pinned
    assert daq_viewer.extras.is_shown('save') and not daq_viewer.extras.is_shown('background')
    daq_viewer.get_action('background_subtract').setChecked(True)
    assert daq_viewer.extras.is_shown('background')


def test_acquisition_button_stops_a_grab_started_by_code(memory_config, ini_daq_viewer_ui, qtbot):
    """Grabbing disables snap: the button they share must still stop the grab, then offer snap again"""
    daq_viewer, _ = ini_daq_viewer_ui
    daq_viewer.detector_init = True
    button = daq_viewer.acquisition_button
    button.set_mode('snap')

    daq_viewer.do_grab(True)
    assert not daq_viewer.get_action('snap').isEnabled()
    assert button.isEnabled()
    button.click()
    assert not daq_viewer.is_action_checked('grab')
    assert button.isEnabled()
    with qtbot.waitSignal(daq_viewer.command_sig) as blocker:
        button.click()
    assert blocker.args[0].command == UiToMainViewer.SNAP


def test_acquisition_mode_is_remembered_per_viewer(qtbot, memory_config):
    """The mode picked is found again by the next viewer of the same title, and by it only"""
    memory = memory_config

    def mode_of_new_viewer(title, pick=None):
        roi_dock = Dock('Rois')
        qtbot.addWidget(roi_dock)
        widget = QtWidgets.QWidget()
        qtbot.addWidget(widget)
        ui = DAQ_Viewer_UI(app=None, parent=widget, title=title, rois_dock=roi_dock)
        if pick is not None:
            ui.acquisition_button.set_mode(pick)
        mode = ui.acquisition_button.mode
        ui.close()
        return mode

    assert mode_of_new_viewer('Camera 1.0') == 'grab'  # the preferred one
    mode_of_new_viewer('Camera 1.0', pick='snap')
    assert mode_of_new_viewer('Camera 1.0') == 'snap'
    assert mode_of_new_viewer('Other') == 'grab'
    memory['pymodaq', 'viewer', 'acquisition_mode', 'Other'] = 'nonsense'
    assert mode_of_new_viewer('Other') == 'grab'

    memory['pymodaq', 'viewer', 'default_acquisition'] = ['snap', 'grab']
    assert mode_of_new_viewer('Other') == 'snap'
    memory['pymodaq', 'viewer', 'default_acquisition'] = []
    assert mode_of_new_viewer('Other') == 'snap'  # the first mode of the button
