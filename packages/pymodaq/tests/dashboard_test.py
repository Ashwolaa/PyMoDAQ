import sys
import tempfile
from pathlib import Path

import pymodaq.dashboard as dashboard_module
from pymodaq_gui import qt_utils
from pymodaq.utils.config import get_set_experiment_path
from pymodaq_utils.config import GlobalConfig
from pytest import fixture, raises
from pymodaq.dashboard import create_load_dashboard
from pymodaq.control_modules.devices import discovery
from pymodaq.control_modules.devices.capabilities import measurement
from qtpy import QtWidgets

import qt_themes
from pymodaq.utils.dashboard_mixin import DashboardMixin
from pymodaq_gui.managers.manager_base import ManagerBase

experiment_path = get_set_experiment_path()
config = GlobalConfig()


@fixture
def init_qt(qtbot):
    qt_themes.set_theme(theme=config('gui', 'style', 'theme')[0],
                        style=config('gui', 'style', 'style')[0])
    return qtbot


class ExtraManager(DashboardMixin, ManagerBase):
    entry_type = 'extra'
    entry_extension = '.extra'
    icon_name = 'select'
    quit_called = False
    folder = None

    def get_entry_folder(self, **kwargs_to_entry_folder):
        if ExtraManager.folder is None:
            ExtraManager.folder = Path(tempfile.mkdtemp())
        return ExtraManager.folder

    def _update_entry(self, entry: str):
        pass

    def save_entries(self, entry_path=None):
        entry_path.write_text('')

    def quit_fun(self):
        ExtraManager.quit_called = True
        super().quit_fun()


class TestGeneral:
    def test_import(self, init_qt):
        qtbot = init_qt
        shared_ui, dashboard = create_load_dashboard()
        qtbot.addWidget(shared_ui.mainwindow)
        shared_ui.show()

        dashboard.experiment_manager.execute_entry()

        shared_ui.quit_fun()  # quits the dashboard too, as its Quit action

    def test_main_preserves_dashboard_visibility_after_loading(
        self, init_qt, monkeypatch
    ):
        qtbot = init_qt
        shared_ui, dashboard = create_load_dashboard()
        qtbot.addWidget(shared_ui.mainwindow)

        class ApplicationStub:
            @staticmethod
            def exec():
                return 0

        try:
            assert shared_ui.mainwindow.isVisible()
            shared_ui.hide()

            monkeypatch.setattr(
                sys, 'argv', ['dashboard', '--experiment', 'test']
            )
            monkeypatch.setattr(
                qt_utils, 'mkQApp', lambda _: ApplicationStub()
            )
            monkeypatch.setattr(
                dashboard_module,
                'load_dashboard_with_experiment',
                lambda **_: (dashboard, None, shared_ui),
            )

            with raises(SystemExit) as exit_info:
                dashboard_module.main()

            assert exit_info.value.code == 0
            assert not shared_ui.mainwindow.isVisible()
        finally:
            shared_ui.quit_fun()  # quits the dashboard too, as its Quit action


class Thermometer:
    """A device for the Instruments button: one measurement"""
    params: list = []
    temperature = measurement(units='K')

    def open(self, settings):
        pass

    def close(self):
        pass

    def read(self, names=None, fresh=True):
        raise NotImplementedError


class TestInstrumentsButton:
    """The construction button: shows/hides the Instruments dock, its menu adds devices and legacy modules"""

    @fixture
    def dashboard(self, init_qt, monkeypatch):
        monkeypatch.setattr(discovery, 'get_device_names', lambda: ['thermometer'])
        monkeypatch.setattr(discovery, 'load_device_class', lambda name: {'thermometer': Thermometer}[name])
        shared_ui, dashboard = create_load_dashboard()
        init_qt.addWidget(shared_ui.mainwindow)
        yield dashboard
        dashboard.remove_devices()
        shared_ui.quit_fun()

    @staticmethod
    def submenu(dashboard, title):
        return next(action.menu() for action in dashboard.instruments_button.menu().actions()
                    if action.text() == title)

    def test_the_experiment_manager_window_is_not_in_the_dashboard(self, dashboard):
        from pymodaq_gui.managers.manager_base import ManagerActions
        manager = dashboard.experiment_manager
        toolbar = dashboard.get_toolbar('experiment')
        for name in (ManagerActions.OPEN, ManagerActions.EXECUTE):
            assert manager.get_action(name) not in toolbar.actions()
        assert not any(isinstance(toolbar.widgetForAction(action), QtWidgets.QComboBox)
                       for action in toolbar.actions())  # no experiment list
        menu = dashboard.get_menu('experiment')
        assert manager.get_action(ManagerActions.OPEN) not in menu.actions()
        assert [action.text() for action in menu.actions() if action.menu()] == ['Load Experiments']  # still loads

    def test_it_replaces_add_module_in_the_toolbar_and_is_in_view(self, dashboard):
        toolbar = dashboard.get_toolbar('experiment')
        assert any(toolbar.widgetForAction(action) is dashboard.instruments_button for action in toolbar.actions())
        assert not dashboard.has_action('add_module')
        action = dashboard.get_action('show_instruments')
        assert action in dashboard.get_menu(dashboard_module.MenuToolbarNames.VIEW).actions()

    def test_clicking_it_shows_and_hides_the_instruments_dock(self, dashboard):
        action = dashboard.get_action('show_instruments')
        assert action.isCheckable() and action.isChecked()
        assert not dashboard.instruments_dock.isHidden()

        action.trigger()
        assert dashboard.instruments_dock.isHidden()
        action.trigger()
        assert not dashboard.instruments_dock.isHidden()

    def test_its_icon_is_green_while_the_panel_is_shown(self, dashboard):
        from qtpy import QtGui

        def color(state):
            image = dashboard.get_action('show_instruments').icon().pixmap(
                20, 20, QtGui.QIcon.Mode.Normal, state).toImage()
            pixels = [image.pixelColor(x, y) for x in range(20) for y in range(20)]
            pixels = [pixel for pixel in pixels if pixel.alpha() >= 200]
            return [sum(getattr(p, c)() for p in pixels) / len(pixels) for c in ('red', 'green', 'blue')]

        red, green, blue = color(QtGui.QIcon.State.On)
        assert green > red + 40 and green > blue + 40
        assert color(QtGui.QIcon.State.Off) != [red, green, blue]

    def test_its_menu_adds_devices_actuators_and_detectors(self, dashboard):
        assert [action.text() for action in dashboard.instruments_button.menu().actions()] == \
            ['Add device', 'Add actuator', 'Add detector']
        assert dashboard.instruments_button.popupMode() == QtWidgets.QToolButton.ToolButtonPopupMode.MenuButtonPopup

    def test_adding_a_device_asks_its_title_after_the_device_and_shows_the_panel(self, dashboard):
        dashboard.get_action('show_instruments').trigger()  # the panel hidden
        [entry] = self.submenu(dashboard, 'Add device').actions()
        assert entry.text() == 'thermometer'
        answers, told = ['a/b', 'thermometer'], []  # refused (a '/'), then asked again; then the suggestion taken
        dashboard.module_creator.ask_name = lambda suggestion: answers.pop(0) if answers else suggestion
        dashboard.module_creator.tell = told.append

        entry.trigger()
        assert len(told) == 1 and "'/'" in told[0]
        entry.trigger()
        assert [device.title for device in dashboard.devices] == ['thermometer', 'thermometer_2']
        ids = {dashboard._device_keys[title].controller_id for title in ('thermometer', 'thermometer_2')}
        assert len(ids) == 2  # two devices, not one shared
        assert not dashboard.instruments_dock.isHidden()
        assert dashboard.get_action('show_instruments').isChecked()

    def test_the_instruments_panel_removes_a_device(self, dashboard, monkeypatch):
        from pymodaq.control_modules.devices.hardware_registry import HardwareRegistry
        device = dashboard.add_device('thermometer')
        key = dashboard._device_keys['thermometer']
        assert 'thermometer/temperature' in dashboard.modules_manager.detectors_name
        panel = dashboard.instruments_panel
        panel.confirm_remove = lambda title: True
        [item] = panel.instrument_param(device).items
        item.treeWidget().itemWidget(item, 1).remove.trigger()

        assert dashboard.devices == [] and not dashboard.instruments_model.has_title('thermometer')
        assert 'thermometer/temperature' not in dashboard.modules_manager.detectors_name
        assert key not in HardwareRegistry.get()._entries  # its hardware thread let go of

    def test_with_no_device_installed_the_entry_says_so(self, init_qt, monkeypatch):
        monkeypatch.setattr(discovery, 'get_device_names', lambda: [])
        shared_ui, dashboard = create_load_dashboard()
        init_qt.addWidget(shared_ui.mainwindow)
        try:
            [entry] = self.submenu(dashboard, 'Add device').actions()
            assert entry.text() == 'No device installed' and not entry.isEnabled()
        finally:
            shared_ui.quit_fun()

    def test_a_legacy_entry_adds_that_module(self, dashboard, monkeypatch):
        added = []
        monkeypatch.setattr(dashboard.module_creator, '_add_module', added.append)
        detectors = self.submenu(dashboard, 'Add detector')
        daq0d = next(action.menu() for action in detectors.actions() if action.text() == 'DAQ0D')
        mock = next(action.menu() for action in daq0d.actions() if action.text() == 'Mock')
        master = next(action for action in mock.actions() if action.text() == 'Master')
        master.trigger()
        assert added == [('Detectors:', 'DAQ0D', 'Mock', 'Master')]

    def test_the_legacy_menus_follow_the_masters(self, dashboard):
        before = self.submenu(dashboard, 'Add actuator')
        dashboard.modules_manager.modules_added_signal.emit()
        after = self.submenu(dashboard, 'Add actuator')
        assert after is not before
        assert [action.text() for action in dashboard.instruments_button.menu().actions()] == \
            ['Add device', 'Add actuator', 'Add detector']


def test_quit_while_loading_experiment(init_qt):
    """Quitting during the (asynchronous) loading of an experiment should stop the loading and the hardware
    threads of the modules already created"""
    qtbot = init_qt
    shared_ui, dashboard = create_load_dashboard()
    qtbot.addWidget(shared_ui.mainwindow)

    dashboard.experiment_manager.execute_entry()
    loader = dashboard.experiment_manager.loader
    modules = loader._modules[:]
    assert not loader._finished  # still loading
    threads = [module.controller_and_thread.thread for module in modules]

    shared_ui.quit_fun()  # quits the dashboard too, as its Quit action

    for thread in threads:
        assert thread is None or not thread.isRunning()
    for module in modules:
        thread = module.controller_and_thread.thread
        assert thread is None or not thread.isRunning()

    qtbot.wait(500)  # pending signals should not resume the loading
    assert len(loader._modules) == len(modules)


class TestExtraManagers:
    def test_extra_manager_is_created_and_enabled_with_the_experiment(self, init_qt, monkeypatch):
        qtbot = init_qt
        monkeypatch.setattr(dashboard_module, 'get_extra_managers', lambda: {'extra': ExtraManager})
        monkeypatch.setattr(dashboard_module, 'show_toolbar_in_dashboard', lambda name: True)
        ExtraManager.quit_called = False
        shared_ui, dashboard = create_load_dashboard()
        qtbot.addWidget(shared_ui.mainwindow)
        shared_ui.show()

        manager = dashboard.extra_managers['extra']
        assert isinstance(manager, ExtraManager)
        assert manager.dashboard is dashboard
        assert not dashboard.get_menu('manager_extra').isEnabled()

        dashboard.experiment_manager.execute_entry()
        qtbot.waitUntil(lambda: dashboard.get_menu('manager_extra').isEnabled(), timeout=30000)  # async loading

        assert dashboard.get_toolbar('manager_extra').isEnabled()

        shared_ui.quit_fun()
        assert ExtraManager.quit_called

    def test_toolbar_is_not_added_when_deactivated_in_the_preferences(self, init_qt, monkeypatch):
        qtbot = init_qt
        monkeypatch.setattr(dashboard_module, 'get_extra_managers', lambda: {'extra': ExtraManager})
        monkeypatch.setattr(dashboard_module, 'show_toolbar_in_dashboard', lambda name: False)
        shared_ui, dashboard = create_load_dashboard()
        qtbot.addWidget(shared_ui.mainwindow)
        shared_ui.show()

        assert 'extra' in dashboard.extra_managers
        assert 'manager_extra' not in dashboard._toolbars  # no toolbar in the dashboard
        assert dashboard.get_menu('manager_extra') is not None  # but the menu is there

        dashboard.experiment_manager.execute_entry()
        qtbot.waitUntil(lambda: dashboard.get_menu('manager_extra').isEnabled(), timeout=30000)

        shared_ui.quit_fun()
