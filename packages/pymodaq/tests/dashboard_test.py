import json
import sys
import tempfile
from pathlib import Path

import pymodaq.dashboard as dashboard_module
from pymodaq_gui.utils import layout as layout_mod
from pymodaq_gui import qt_utils
from pymodaq.utils.config import get_set_experiment_path
from pymodaq_utils.config import GlobalConfig
import pytest
from pytest import fixture, raises
from pymodaq.dashboard import create_load_dashboard
from pymodaq.control_modules.devices import discovery
from pymodaq.control_modules.devices.capabilities import measurement
from pymodaq.control_modules.devices.device import Device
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
    def test_import(self, init_qt, tmp_path, monkeypatch):
        qtbot = init_qt
        shared_ui, dashboard = create_load_dashboard()
        qtbot.addWidget(shared_ui.mainwindow)
        shared_ui.show()

        # the Settings, ROIs and Controls docks are not remembered by the layout files, and a layout that still
        # names them (written by an older version) loads and leaves them hidden
        file = tmp_path / 'layout.dock'
        dashboard.save_layout_state(file)
        for name in ('Settings', 'ROIs', 'Controls'):
            assert name not in file.read_text()
        file.write_text(json.dumps(dashboard.dockarea.saveState()))
        dashboard.load_layout_state(file)
        for dock in (dashboard.settings_dock, dashboard.rois_dock, dashboard.controls_dock):
            assert dock.isHidden() and dock.area is dashboard.dockarea

        # a dock shown by the user is still shown after a layout is loaded, and not put back at the bottom
        for dock in (dashboard.settings_dock, dashboard.rois_dock, dashboard.controls_dock):
            dock.setVisible(True)
        dashboard.load_layout_state(file)
        for dock in (dashboard.settings_dock, dashboard.rois_dock, dashboard.controls_dock):
            assert not dock.isHidden()
        for dock in (dashboard.settings_dock, dashboard.rois_dock, dashboard.controls_dock):
            dock.setVisible(False)

        # a triggered action sends its checked state: it is not a file, the file dialog is asked for
        asked = []
        monkeypatch.setattr(layout_mod, 'select_file', lambda **kwargs: asked.append(kwargs) or None)
        monkeypatch.chdir(tmp_path)
        dashboard.save_layout_state(False)
        dashboard.load_layout_state(False)
        assert len(asked) == 2 and not (tmp_path / 'False').exists()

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


class Thermometer(Device):
    """A device for the Instruments button: one measurement"""
    params: list = []
    temperature = measurement(units='K')

    def open(self, settings):
        pass

    def close(self):
        pass

    def read(self, names):
        raise NotImplementedError


class TestInstrumentsButton:
    """The Experiment button shows/hides the Experiment dock, its arrow holds the experiment's actions; Add… is the dock's"""

    @fixture
    def dashboard(self, init_qt, monkeypatch):
        monkeypatch.setattr(discovery, 'get_device_names', lambda: ['thermometer'])
        monkeypatch.setattr(discovery, 'load_device_class', lambda name: {'thermometer': Thermometer}[name])
        shared_ui, dashboard = create_load_dashboard()
        init_qt.addWidget(shared_ui.mainwindow)
        yield dashboard
        dashboard.remove_devices()
        shared_ui.quit_fun()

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

    def test_its_menu_holds_the_experiment_actions_only(self, dashboard):
        assert [action.text() for action in dashboard.instruments_button.menu().actions()
                if not action.isSeparator()] == ['Save', 'Reload in the Dashboard', 'New...', 'Load']
        assert dashboard.instruments_button.popupMode() == QtWidgets.QToolButton.ToolButtonPopupMode.MenuButtonPopup

    def test_showing_the_dock_brings_its_tab_to_the_front(self, dashboard):
        dock = dashboard.instruments_dock
        dashboard.dockarea.moveDock(dashboard.settings_dock, 'above', dock)  # tabbed, the settings in front
        dashboard.settings_dock.raiseDock()
        assert dock.container().stack.currentWidget() is not dock
        dashboard.get_action('show_instruments').trigger()  # hidden
        dashboard.get_action('show_instruments').trigger()
        assert dock.container().stack.currentWidget() is dock

    def test_the_toolbar_style_reaches_the_bars_of_the_docks(self, dashboard):
        from qtpy.QtCore import Qt
        from pymodaq_gui.qt_utils import get_toolbar_button_style, toolbar_style_signaller
        device = dashboard.add_device('thermometer')
        built = dashboard.device_host.device(device.title)
        bar = dashboard.experiment_bar
        targets = [row.toolbar for row in built.rows.values()] + [
            built.bar.toolbar, built.bar.rows_button, dashboard.instruments_panel.toolbar, bar.toolbar, bar.save_button,
            bar.load_button, dashboard.compact_detector_manager.control_toolbar]
        assert built.rows
        configured = get_toolbar_button_style()
        assert [target.toolButtonStyle() for target in targets] == [configured] * len(targets)
        try:
            for style in (Qt.ToolButtonStyle.ToolButtonTextUnderIcon, Qt.ToolButtonStyle.ToolButtonIconOnly):
                toolbar_style_signaller.style_changed.emit(style)
                assert all(target.toolButtonStyle() == style for target in targets)
        finally:
            toolbar_style_signaller.style_changed.emit(configured)

    def test_the_dock_names_its_two_bars(self, dashboard):
        layout = dashboard.instruments_panel.widget.layout()
        widgets = [layout.itemAt(index).widget() for index in range(layout.count())]
        labels = [widget.text() for widget in widgets if isinstance(widget, QtWidgets.QLabel)]
        assert labels == ['Experiment', 'Instruments']
        assert widgets.index(dashboard.experiment_bar.toolbar) == 1
        assert widgets.index(dashboard.experiment_bar.preview) == 2  # what the selected experiment would load
        assert widgets.index(dashboard.instruments_panel.toolbar) == 4

    def test_the_catalog_lists_devices_legacy_plugins_and_masters(self, dashboard):
        from pymodaq.utils.managers.instruments.add_dialog import Kind
        catalog = dashboard.add_catalog()
        assert catalog.devices == ['thermometer']
        assert 'X' in catalog.actuators['Mock']
        assert 'Mock' in catalog.detectors['DAQ0D']
        assert catalog.masters == {}

    def test_add_in_the_dock_asks_then_adds_a_device_closed(self, dashboard):
        from pymodaq.utils.managers.instruments.add_dialog import AddChoice, Kind
        dashboard.get_action('show_instruments').trigger()  # the dock hidden
        asked = []
        dashboard.ask_add = lambda catalog, slave_of: asked.append(slave_of) or AddChoice(
            kind=Kind.DEVICE, plugin='thermometer', title='bath')
        dashboard.instruments_panel.add_action.trigger()
        assert asked == [None]
        [device] = dashboard.devices
        assert device.title == 'bath' and not device.initialized  # nothing connects on add
        assert not device.open_at_load  # nor when its experiment is loaded again
        [entry] = dashboard.experiment_manager.loaded.child('device').children()
        assert entry['info', 'init'] is False
        assert not dashboard.instruments_dock.isHidden()

    def test_a_device_chosen_to_open_is_opened(self, dashboard, monkeypatch):
        from pymodaq.utils.managers.instruments.add_dialog import AddChoice, Kind
        from pymodaq.utils.managers.instruments.model import DeviceInstrument
        opened = []
        monkeypatch.setattr(DeviceInstrument, 'initialize', lambda self, do_init=True: opened.append(self.title))
        dashboard.ask_add = lambda catalog, slave_of: AddChoice(kind=Kind.DEVICE, plugin='thermometer',
                                                                title='bath', open=True)
        dashboard.add_asking()
        assert opened == ['bath']
        [entry] = dashboard.experiment_manager.loaded.child('device').children()
        assert entry['info', 'init'] is True and dashboard.devices[0].open_at_load

    def test_a_cancelled_add_adds_nothing(self, dashboard):
        dashboard.ask_add = lambda catalog, slave_of: None
        dashboard.add_asking()
        assert dashboard.devices == []

    def test_the_title_check_is_the_creator_s(self, dashboard):
        dashboard.add_device('thermometer')
        problem = dashboard.module_creator.name_problem
        assert 'already the name' in problem('thermometer')
        assert "'/'" in problem('a/b')
        assert problem('free') is None

    @pytest.mark.parametrize('choice, expected', [
        (dict(kind='actuator', plugin='Mock', title='stage', axis='Y'),
         dict(type='actuator', class_name='Mock', name='stage', axis_name='Y', is_master=True, do_init=False)),
        (dict(kind='detector', plugin='Mock', title='cam', daq_type='DAQ2D', open=True),
         dict(type='detector', class_name='Mock', name='cam', daq_type='DAQ2D', is_master=True, do_init=True)),
    ])
    def test_a_legacy_module_is_added_initialised_only_if_chosen(self, dashboard, monkeypatch, choice, expected):
        from pymodaq.utils.managers.instruments.add_dialog import AddChoice
        loaded = []
        monkeypatch.setattr(dashboard.module_creator, 'load_created_modules',
                            lambda infos, callback=None: loaded.extend(infos))
        dashboard.ask_add = lambda catalog, slave_of: AddChoice(**choice)
        dashboard.add_asking()
        [[info]] = loaded
        for key, value in expected.items():
            got = getattr(info, key)
            assert (got.value if key == 'type' else got.name if key == 'daq_type' else got) == value

    def test_a_slave_shares_its_master_s_controller(self, dashboard, monkeypatch):
        from pymodaq.utils.managers.instruments.add_dialog import AddChoice, Kind

        class Master:
            title, id, controller_and_thread = 'stage', 12, object()
        monkeypatch.setattr(dashboard.modules_manager, 'get_mod_from_name', lambda name, mod=None: Master)
        loaded = []
        monkeypatch.setattr(dashboard.module_creator, 'load_created_modules',
                            lambda infos, callback=None: loaded.extend(infos))
        asked = []
        dashboard.ask_add = lambda catalog, slave_of: asked.append(slave_of) or AddChoice(
            kind=Kind.ACTUATOR, plugin='Mock', title='stage_y', axis='Y', slave_of=slave_of)
        dashboard.add_asking('stage')
        [[info]] = loaded
        assert asked == ['stage']
        assert (info.is_master, info.id, info.controller) == (False, 12, Master.controller_and_thread)

    def test_the_instruments_panel_removes_a_device(self, dashboard, monkeypatch):
        from pymodaq.control_modules.devices.device_registry import DeviceRegistry
        device = dashboard.add_device('thermometer')
        key = dashboard._device_keys['thermometer']
        assert 'thermometer/temperature' in dashboard.modules_manager.detectors_name
        panel = dashboard.instruments_panel
        panel.confirm_remove = lambda title, along: True
        [item] = panel.instrument_param(device).items
        item.treeWidget().itemWidget(item, 1).remove.trigger()

        assert dashboard.devices == [] and not dashboard.instruments_model.has_title('thermometer')
        assert 'thermometer/temperature' not in dashboard.modules_manager.detectors_name
        assert key not in DeviceRegistry.get()._entries  # its hardware thread let go of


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


class TestNotesDock:
    # isHidden() is used, not isVisible(): the latter also depends on the main window being shown, which is not
    # the case on every platform of the CI
    def test_notes_dock_is_not_there_by_default_and_toggled(self, init_qt):
        qtbot = init_qt
        shared_ui, dashboard = create_load_dashboard()
        qtbot.addWidget(shared_ui.mainwindow)
        shared_ui.show()
        try:
            assert not dashboard.is_action_checked('show_notes')
            assert 'Notes' not in dashboard.dockarea.docks
            dashboard.get_action('show_notes').trigger()
            dock = dashboard.dockarea.docks['Notes']
            assert not dock.isHidden() and dock.area is dashboard.dockarea  # in the dock area, not floating
            first = dashboard.dockarea.saveState()['main'][1][0]
            assert first[1] == 'Notes' or first[1][0][1] == 'Notes'  # on the far left
            dashboard.get_action('show_notes').trigger()
            assert 'Notes' not in dashboard.dockarea.docks
        finally:
            shared_ui.quit_fun()

    def test_the_journal_entry_is_once_in_the_tools_menu_of_the_menubar(self, init_qt):
        """The window shell (SharedUI) must not add a second entry, two of them make the shortcut ambiguous"""
        qtbot = init_qt
        shared_ui, dashboard = create_load_dashboard()
        qtbot.addWidget(shared_ui.mainwindow)
        try:
            tools = [a.menu() for a in dashboard.menubar.actions() if a.text() == 'Tools']
            assert len(tools) == 1
            entries = [a for a in tools[0].actions() if a.text() == 'Journal/Notes']
            assert len(entries) == 1
            assert entries[0].shortcut().toString() == 'Ctrl+J'
            assert entries[0] is dashboard.get_action('show_notes')
        finally:
            shared_ui.quit_fun()

    def test_layout_loads_with_and_without_the_notes_dock(self, init_qt, tmp_path):
        import json
        qtbot = init_qt
        shared_ui, dashboard = create_load_dashboard()
        qtbot.addWidget(shared_ui.mainwindow)
        shared_ui.show()
        try:
            old_layout = {'main': ('horizontal', [('dock', 'Settings', {})], {'sizes': [10]}), 'float': []}
            file = tmp_path / 'old.dock'
            file.write_text(json.dumps(old_layout))

            dashboard.load_layout_state(file)
            assert dashboard.settings.child('loaded_files', 'layout_file').value() == 'old.dock'
            assert 'Notes' not in dashboard.dockarea.docks

            dashboard.get_action('show_notes').trigger()
            dashboard.load_layout_state(file)  # with the notes open: they stay open, on the far left
            dock = dashboard.dockarea.docks['Notes']
            assert dock.area is dashboard.dockarea and not dock.isHidden()
        finally:
            shared_ui.quit_fun()

    def test_notes_dock_is_not_saved_in_the_layout(self, init_qt, tmp_path):
        qtbot = init_qt
        shared_ui, dashboard = create_load_dashboard()
        qtbot.addWidget(shared_ui.mainwindow)
        shared_ui.show()
        try:
            dashboard.get_action('show_notes').trigger()
            file = tmp_path / 'layout.dock'
            dashboard.save_layout_state(file)
            assert 'Notes' not in file.read_text()
        finally:
            shared_ui.quit_fun()

    def test_notes_panel_can_be_closed_and_detached(self, init_qt):
        from pymodaq_gui.utils.notes_manager import NotesManager
        qtbot = init_qt
        shared_ui, dashboard = create_load_dashboard()
        qtbot.addWidget(shared_ui.mainwindow)
        shared_ui.show()
        try:
            dashboard.get_action('show_notes').trigger()
            panel_widget = NotesManager().view_of(dashboard).panel_widget
            dock = dashboard.dockarea.docks['Notes']
            assert not dock.isHidden()

            panel_widget.attach_pb.click()  # detached: a floating window, the dock is empty and hidden
            assert panel_widget.isWindow() and not panel_widget.isHidden()
            assert dock.isHidden()

            panel_widget.attach_pb.click()  # attached again
            assert not dock.isHidden() and not panel_widget.isWindow()

            panel_widget.close_pb.click()  # the close button unchecks the Tools menu action
            assert not dashboard.is_action_checked('show_notes')
            assert 'Notes' not in dashboard.dockarea.docks
        finally:
            shared_ui.quit_fun()

    def test_loading_an_experiment_does_not_leave_an_empty_notes_dock(self, init_qt):
        qtbot = init_qt
        shared_ui, dashboard = create_load_dashboard()
        qtbot.addWidget(shared_ui.mainwindow)
        shared_ui.show()
        try:
            assert 'Notes' not in dashboard.dockarea.docks
            dashboard.experiment_manager.execute_entry()  # rebuilds the containers of the dock area
            assert 'Notes' not in dashboard.dockarea.docks
        finally:
            shared_ui.quit_fun()
