"""The loaded experiment is not always the one selected in the list of the experiment manager"""
import os
import shutil

import pytest
import qt_themes

import pymodaq.dashboard as dashboard_module
import pymodaq.utils.managers.experiment.experiment_manager as experiment_manager_module
from pymodaq.dashboard import create_load_dashboard
from pymodaq.utils.config import get_set_experiment_path, get_set_state_path
from pymodaq.control_modules.devices import discovery
from pymodaq.control_modules.devices.capabilities import control, measurement
from pymodaq.control_modules.devices.device import Device
from pymodaq.utils.managers.experiment.devices import DeviceInfo, devices_from_experiment
from pymodaq_gui.utils.layout import remove_docks_from_state
from pymodaq_utils.config import GlobalConfig

config = GlobalConfig()

# one name per process: test workers running in parallel share the experiment folder
LOADED = f'loaded_experiment_test_loaded_{os.getpid()}'
OTHER = f'loaded_experiment_test_other_{os.getpid()}'


@pytest.fixture
def dashboard(qtbot, tmp_path, monkeypatch):
    """A Dashboard with two more experiments, copies of the default one, and its layouts in tmp_path"""
    qt_themes.set_theme(theme=config('gui', 'style', 'theme')[0], style=config('gui', 'style', 'style')[0])
    monkeypatch.setattr(dashboard_module, 'get_set_layout_path', lambda *args, **kwargs: tmp_path)
    monkeypatch.setattr(experiment_manager_module, 'dialog', lambda **kwargs: True)  # yes, load the new one
    folder = get_set_experiment_path()
    copies = [folder / f'{name}.xml' for name in (LOADED, OTHER)]
    shared_ui, dashboard = create_load_dashboard()  # makes the default experiment if needed
    qtbot.addWidget(shared_ui.mainwindow)
    for copy in copies:
        shutil.copy(folder / 'default.xml', copy)
    dashboard.experiment_manager.update_action_list()
    yield dashboard
    # whatever a test answered to the unsaved changes question: quitting must not be cancelled, or the devices
    # stay attached to the process-wide registry, open, for the next tests
    monkeypatch.setattr(experiment_manager_module.ExperimentManager, 'ask_unsaved_loaded',
                        staticmethod(lambda name, action: 'discard'))
    shared_ui.quit_fun()
    for copy in copies:
        copy.unlink(missing_ok=True)
        dashboard.experiment_manager.remove_experiment_related_files(copy.stem)  # states, ROIs...


def load(qtbot, dashboard, name):
    manager = dashboard.experiment_manager
    with qtbot.waitSignal(manager.applied_entry, timeout=30000) as applied:
        manager.execute_entry(manager.entry_path_from_name(name))
    return applied.args[0]


def arrangement(dashboard):
    """The arrangement of the docks the layout files remember, without the sizes"""
    names = {dock.name() for dock in (dashboard.settings_dock, dashboard.rois_dock, dashboard.controls_dock)}
    state = remove_docks_from_state(dashboard.dockarea.saveState(), names)

    def shape(node):
        if node[0] == 'dock':
            return node[1]
        children = [shape(child) for child in node[1]]
        return children[0] if len(children) == 1 else (node[0], children)  # a lone child's container is no layout
    return shape(state['main'])


def move_a_dock(dashboard):
    dashboard.dockarea.moveDock(dashboard.docks_viewer[0], 'top', None)


def test_names_of_the_loaded_experiment(qtbot, dashboard):
    assert dashboard.loaded_name is None and dashboard.loaded_file is None  # nothing loaded
    assert dashboard.selected_name == dashboard.experiment_manager.entry
    load(qtbot, dashboard, LOADED)
    dashboard.experiment_manager.entry = OTHER  # selected, not loaded
    assert (dashboard.loaded_name, dashboard.selected_name) == (LOADED, OTHER)
    assert dashboard.loaded_file == dashboard.experiment_manager.entry_path_from_name(LOADED)


def test_the_old_names_still_work_with_a_warning(qtbot, dashboard):
    with pytest.warns(DeprecationWarning, match='selected_name'):
        assert dashboard.experiment_name == dashboard.selected_name  # nothing loaded: the selected one
    load(qtbot, dashboard, LOADED)
    dashboard.experiment_manager.entry = OTHER
    with pytest.warns(DeprecationWarning, match='loaded_name'):
        assert dashboard.experiment_name == LOADED
    with pytest.warns(DeprecationWarning, match='loaded_file'):
        assert dashboard.experiment_file.stem == LOADED


def test_moving_a_dock_saves_nothing(qtbot, dashboard, tmp_path):
    load(qtbot, dashboard, LOADED)
    move_a_dock(dashboard)
    assert list(tmp_path.iterdir()) == []


def test_layout_saved_for_the_loaded_experiment(qtbot, dashboard, tmp_path):
    load(qtbot, dashboard, LOADED)
    dashboard.experiment_manager.entry = OTHER  # selected, not loaded
    dashboard.save_experiment_layout_state()
    assert [path.name for path in tmp_path.iterdir()] == [f'{LOADED}.dock']


def test_layout_not_saved_after_a_failed_load(qtbot, dashboard, tmp_path):
    load(qtbot, dashboard, LOADED)
    dashboard.experiment_manager.is_loaded = False  # what a failed (or running) load leaves
    dashboard.save_experiment_layout_state()
    assert list(tmp_path.iterdir()) == []


def test_layout_not_saved_after_a_failed_first_load(qtbot, dashboard, tmp_path):
    manager = dashboard.experiment_manager
    manager.load_attempted = True  # a load started and did not end: nothing was applied
    assert manager.applied_entry_name is None and not manager.is_loaded
    dashboard.save_experiment_layout_state()
    assert list(tmp_path.iterdir()) == []


def test_layout_not_saved_while_the_docks_are_removed(qtbot, dashboard, tmp_path, monkeypatch):
    load(qtbot, dashboard, LOADED)
    manager = dashboard.experiment_manager
    seen = []
    remove_actuators = dashboard.remove_actuators
    monkeypatch.setattr(dashboard, 'remove_actuators',
                        lambda *args, **kwargs: (seen.append(manager.is_loaded), remove_actuators(*args, **kwargs)))
    load(qtbot, dashboard, OTHER)
    assert seen == [False]


def test_layout_saved_before_any_load(qtbot, dashboard, tmp_path):
    assert not dashboard.experiment_manager.load_attempted
    dashboard.save_experiment_layout_state()
    assert [path.name for path in tmp_path.iterdir()] == [f'{dashboard.experiment_name}.dock']


def test_experiment_loaded_even_if_the_layouts_are_unreadable(qtbot, dashboard, monkeypatch):
    monkeypatch.setattr(dashboard_module, 'get_set_layout_path', lambda *args, **kwargs: 1 / 0)
    assert load(qtbot, dashboard, LOADED) == LOADED
    assert dashboard.experiment_manager.is_loaded


def test_saved_layout_restored_with_the_experiment(qtbot, dashboard, tmp_path):
    load(qtbot, dashboard, LOADED)
    move_a_dock(dashboard)
    dashboard.save_experiment_layout_state()
    saved = arrangement(dashboard)
    load(qtbot, dashboard, OTHER)  # no layout saved for this one
    assert not (tmp_path / f'{OTHER}.dock').exists()
    load(qtbot, dashboard, LOADED)
    assert arrangement(dashboard) == saved
    assert (tmp_path / f'{LOADED}.dock').is_file()


def test_loading_keeps_the_saved_layouts(qtbot, dashboard, tmp_path):
    layouts = [tmp_path / f'{name}.dock' for name in (LOADED, OTHER)]
    for layout in layouts:
        layout.write_text('saved before')  # not a valid layout: loading it is reported, not fatal
    load(qtbot, dashboard, LOADED)
    load(qtbot, dashboard, OTHER)
    assert [layout.read_text() for layout in layouts] == ['saved before'] * 2


def test_selection_changed_while_loading(qtbot, dashboard):
    manager = dashboard.experiment_manager
    with qtbot.waitSignal(manager.applied_entry, timeout=30000) as applied:
        manager.execute_entry(manager.entry_path_from_name(LOADED))
        manager.entry = OTHER
    assert applied.args == [LOADED]
    assert manager.applied_entry_name == LOADED
    assert dashboard.title == LOADED


def test_extension_opened_with_another_experiment_selected(qtbot, dashboard):
    load(qtbot, dashboard, LOADED)
    dashboard.experiment_manager.entry = OTHER
    names = []
    dashboard.roi_manager.do_things_after_experiment_set = lambda name, *args: names.append(name)
    dashboard.roi_manager.apply_current_experiment()
    assert names == [LOADED]


class Thermometer(Device):
    params: list = []
    temperature = measurement(units='K')

    def open(self, settings):
        pass

    def close(self):
        pass

    def read(self, names):
        raise NotImplementedError


class Serial(Thermometer):
    params = [{'title': 'Port:', 'name': 'port', 'type': 'str', 'value': 'COM1', 'connection': True},
              {'title': 'Gain:', 'name': 'gain', 'type': 'int', 'value': 1}]


@pytest.fixture
def thermometer(monkeypatch):
    monkeypatch.setattr(discovery, 'get_device_names', lambda: ['thermometer', 'serial'])
    monkeypatch.setattr(discovery, 'load_device_class',
                        lambda name: {'thermometer': Thermometer, 'serial': Serial}[name])


def device_titles(settings):
    return [device.title for device in devices_from_experiment(settings)]


def test_the_loaded_experiment_is_kept_apart(qtbot, dashboard):
    manager = dashboard.experiment_manager
    assert manager.loaded is None
    load(qtbot, dashboard, LOADED)
    assert manager.loaded_name == LOADED and manager.is_loaded
    assert not manager.has_unsaved_loaded()


def test_a_device_added_or_removed_is_written_in_the_loaded_experiment(qtbot, dashboard, thermometer):
    manager = dashboard.experiment_manager
    load(qtbot, dashboard, LOADED)
    manager.entry = OTHER
    device = dashboard.add_device('thermometer')
    assert device_titles(manager.loaded) == ['thermometer']
    assert device_titles(manager.settings) == []  # OTHER, selected
    assert manager.has_unsaved_loaded()

    dashboard.instruments_panel.confirm_remove = lambda title, along: True
    dashboard.instruments_model.request_remove(device)
    assert device_titles(manager.loaded) == []
    assert dashboard.devices == []


def test_the_experiment_dock_is_a_column_on_the_left_unless_a_layout_says_otherwise(qtbot, dashboard):
    dashboard.mainwindow.resize(1600, 900)
    load(qtbot, dashboard, LOADED)
    dock = dashboard.instruments_dock
    layout = arrangement(dashboard)
    assert layout[0] == 'horizontal' and layout[1][0] == dock.name()  # it was a strip under the toolbars
    qtbot.waitUntil(lambda: dock.width() > 500, timeout=3000)
    assert dock.width() < dashboard.dockarea.width() / 2

    dashboard.dockarea.moveDock(dock, 'bottom', None)
    moved = arrangement(dashboard)
    dashboard.save_layout_state(dashboard.experiment_layout_file)
    load(qtbot, dashboard, LOADED)
    assert arrangement(dashboard) == moved  # the user's own is kept


def test_a_part_hidden_in_a_row_is_kept_in_the_experiment(qtbot, dashboard, monkeypatch):
    class Oven(Thermometer):
        setpoint = control(units='K', lo=0, hi=400, readback=True)

        def write(self, name, value):
            pass

    monkeypatch.setattr(discovery, 'get_device_names', lambda: ['oven'])
    monkeypatch.setattr(discovery, 'load_device_class', lambda name: {'oven': Oven}[name])
    manager = dashboard.experiment_manager
    load(qtbot, dashboard, LOADED)
    dashboard.add_device('oven')
    manager.save_loaded()
    dashboard.instruments_panel.item_param('oven/setpoint_readback').setValue(False)  # its eye
    assert manager.has_unsaved_loaded()
    manager.save_loaded()

    load(qtbot, dashboard, LOADED)
    assert not dashboard.instruments_model.is_part_shown('oven/setpoint_readback')
    assert dashboard.instruments_panel.item_param('oven/setpoint_readback').value() is False
    dashboard.instruments_model.set_part_shown('oven/setpoint_readback', True)
    assert manager.has_unsaved_loaded()


def test_a_device_added_shows_its_default_rows(qtbot, dashboard, monkeypatch):
    """Every measurement and continuous control, not the discrete controls: as an entry added in the Experiment
    Manager's window"""
    class Oven(Thermometer):
        setpoint = control(units='K', lo=0, hi=400)
        mode = control(values=['off', 'on'])

        def write(self, name, value):
            pass

    monkeypatch.setattr(discovery, 'get_device_names', lambda: ['oven'])
    monkeypatch.setattr(discovery, 'load_device_class', lambda name: {'oven': Oven}[name])
    load(qtbot, dashboard, LOADED)
    dashboard.add_device('oven', open=False)
    assert set(dashboard.instruments_model.in_use()) == {'oven/temperature', 'oven/setpoint'}
    [info] = devices_from_experiment(dashboard.experiment_manager.loaded)
    assert info.in_use == {'temperature', 'setpoint'}


def test_a_device_added_is_saved_with_the_rows_the_user_sees(qtbot, dashboard, thermometer):
    manager, model = dashboard.experiment_manager, dashboard.instruments_model
    load(qtbot, dashboard, LOADED)
    device = dashboard.add_device('thermometer')
    [key] = model.in_use(device)
    model.set_in_use(key, False)
    [info] = devices_from_experiment(manager.loaded)
    assert info.in_use == set()
    assert manager.save_loaded()
    load(qtbot, dashboard, LOADED)
    assert len(dashboard.devices) == 1 and model.in_use() == []


def test_loading_reads_the_file_not_the_unsaved_changes(qtbot, dashboard, thermometer):
    manager = dashboard.experiment_manager
    load(qtbot, dashboard, LOADED)
    dashboard.add_device('thermometer')
    load(qtbot, dashboard, LOADED)
    assert device_titles(manager.loaded) == [] and dashboard.devices == []
    assert not manager.has_unsaved_loaded()


def test_clearing_the_dashboard_for_a_loading_writes_nothing_back(qtbot, dashboard, thermometer):
    manager = dashboard.experiment_manager
    load(qtbot, dashboard, LOADED)
    dashboard.add_device('thermometer')
    assert manager.save_loaded()
    load(qtbot, dashboard, OTHER)  # the thermometer goes: not removed from LOADED
    manager.entry = LOADED
    assert device_titles(manager.settings) == ['thermometer']


def test_a_cancelled_loading_keeps_the_loaded_experiment(qtbot, dashboard, thermometer, monkeypatch):
    manager = dashboard.experiment_manager
    load(qtbot, dashboard, LOADED)
    dashboard.add_device('thermometer')
    manager.save_loaded()  # nothing unsaved: the plain confirmation is asked
    monkeypatch.setattr(experiment_manager_module, 'dialog', lambda **kwargs: False)  # no, keep this one
    manager.execute_entry(manager.entry_path_from_name(OTHER))
    assert manager.loaded_name == LOADED and device_titles(manager.loaded) == ['thermometer']


def test_nothing_is_loaded_after_a_failed_loading(qtbot, dashboard):
    load(qtbot, dashboard, LOADED)
    manager = dashboard.experiment_manager
    manager.load_control_modules = lambda plugins: manager._on_load_failed('a module cannot be created')
    manager.execute_entry(manager.entry_path_from_name(OTHER))
    assert manager.loaded is None


def test_an_older_entry_gives_its_connection_settings_only(qtbot, dashboard, thermometer):
    [serial] = dashboard.load_devices([DeviceInfo(
        title='serial', device='serial', controller_id=41, do_init=False,
        settings_state={'children': {'port': {'value': 'COM3'}, 'gain': {'value': 5}}})])
    assert (serial.controller.settings['port'], serial.controller.settings['gain']) == ('COM3', 1)


def test_a_connection_setting_changed_is_written_in_the_loaded_experiment(qtbot, dashboard, thermometer):
    manager = dashboard.experiment_manager
    load(qtbot, dashboard, LOADED)
    device = dashboard.add_device('serial')
    manager.save_loaded()
    device.controller.settings.child('gain').setValue(5)  # tuning: for the states
    assert not manager.has_unsaved_loaded()
    device.controller.settings.child('port').setValue('COM7')
    assert manager.has_unsaved_loaded()
    [entry] = manager.loaded.child('device').children()
    assert entry['settings', 'port'] == 'COM7'


def test_devices_sharing_a_controller_share_their_connection_settings(qtbot, dashboard, thermometer, caplog):
    manager = dashboard.experiment_manager
    load(qtbot, dashboard, LOADED)
    for title, port in (('first', 'COM3'), ('second', 'COM4')):  # two titles, one hardware: they disagree
        manager.add_device_entry('serial', title=title, controller_id=42)
        dashboard.load_devices([DeviceInfo(title=title, device='serial', controller_id=42, do_init=False,
                                           settings_state={'children': {'port': {'value': port}}})])
    first, second = dashboard.devices
    assert first.controller is second.controller
    assert first.controller.settings['port'] == 'COM3'  # the first one wins
    assert 'second' in caplog.text and 'COM3' in caplog.text

    first.controller.settings.child('port').setValue('COM9')
    entries = {entry['name']: entry['settings', 'port'] for entry in manager.loaded.child('device').children()}
    assert entries == {'first': 'COM9', 'second': 'COM9'}



@pytest.fixture
def answer(monkeypatch):
    """answer(reply): the Save / Discard / Cancel question gets *reply*; the questions asked are returned"""
    def set_answer(reply):
        asked = []
        monkeypatch.setattr(experiment_manager_module.ExperimentManager, 'ask_unsaved_loaded',
                            staticmethod(lambda name, action: asked.append((name, action)) or reply))
        return asked
    return set_answer


@pytest.fixture
def confirmations(monkeypatch):
    """The plain confirmations asked before a loading that closes instruments (answered yes)"""
    asked = []
    monkeypatch.setattr(experiment_manager_module, 'dialog', lambda **kwargs: asked.append(kwargs) or True)
    return asked


def test_cancel_keeps_the_loaded_experiment_and_its_changes(qtbot, dashboard, thermometer, answer):
    manager = dashboard.experiment_manager
    load(qtbot, dashboard, LOADED)
    dashboard.add_device('thermometer')
    asked = answer('cancel')
    manager.execute_entry(manager.entry_path_from_name(OTHER))
    assert asked == [(LOADED, f'loading {OTHER}')]
    assert manager.loaded_name == LOADED and device_titles(manager.loaded) == ['thermometer']
    assert [device.title for device in dashboard.devices] == ['thermometer']


def test_save_then_load_asks_one_question_only(qtbot, dashboard, thermometer, answer, confirmations):
    manager = dashboard.experiment_manager
    load(qtbot, dashboard, LOADED)
    confirmations.clear()
    dashboard.add_device('thermometer')
    answer('save')
    load(qtbot, dashboard, OTHER)
    assert confirmations == []  # the plain confirmation is not asked on top
    manager.entry = LOADED
    assert device_titles(manager.settings) == ['thermometer']  # saved in its file


def test_discard_then_load(qtbot, dashboard, thermometer, answer, confirmations):
    manager = dashboard.experiment_manager
    load(qtbot, dashboard, LOADED)
    dashboard.add_device('thermometer')
    answer('discard')
    load(qtbot, dashboard, OTHER)
    manager.entry = LOADED
    assert device_titles(manager.settings) == []


def test_reloading_after_save_loads_what_was_saved(qtbot, dashboard, thermometer, answer):
    manager = dashboard.experiment_manager
    load(qtbot, dashboard, LOADED)
    dashboard.add_device('thermometer')
    answer('save')
    load(qtbot, dashboard, LOADED)
    assert device_titles(manager.loaded) == ['thermometer']
    assert [device.title for device in dashboard.devices] == ['thermometer']


def test_nothing_unsaved_asks_the_plain_confirmation_only(qtbot, dashboard, answer, confirmations):
    load(qtbot, dashboard, LOADED)
    confirmations.clear()
    asked = answer('cancel')
    load(qtbot, dashboard, OTHER)
    assert asked == [] and len(confirmations) == 1


def test_a_scripted_loading_asks_nothing_and_discards(qtbot, dashboard, thermometer, answer, confirmations,
                                                      caplog):
    manager = dashboard.experiment_manager
    load(qtbot, dashboard, LOADED)
    confirmations.clear()
    dashboard.add_device('thermometer')
    asked = answer('cancel')
    with qtbot.waitSignal(manager.applied_entry, timeout=30000):
        manager.execute_entry(manager.entry_path_from_name(OTHER), interactive=False)
    assert asked == [] and confirmations == []
    assert manager.loaded_name == OTHER
    assert 'discarded' in caplog.text


def test_loading_without_opening(qtbot, dashboard, thermometer):
    manager = dashboard.experiment_manager
    load(qtbot, dashboard, LOADED)
    dashboard.add_device('thermometer')
    manager.save_loaded()
    with qtbot.waitSignal(manager.applied_entry, timeout=30000):
        manager.execute_entry(manager.entry_path_from_name(LOADED), open_instruments=False)
    assert dashboard.actuators_modules and not any(module.initialized_state for module in
                                                   dashboard.actuators_modules + dashboard.detector_modules)
    assert [device.initialized for device in dashboard.devices] == [False]
    details = dashboard.instruments_panel.instrument_param(dashboard.devices[0]).child('details')
    assert details['open_at_load']  # the experiment's, unchanged by this loading


def test_quitting_asks_about_unsaved_changes(qtbot, dashboard, thermometer, answer):
    load(qtbot, dashboard, LOADED)
    dashboard.add_device('thermometer')
    asked = answer('cancel')
    assert dashboard.quit_fun() is False
    assert asked == [(LOADED, 'quitting')]
    answer('discard')  # the fixture's teardown quits


def test_the_loaded_experiment_saved_as_another_keeps_the_dashboard_as_it_is(qtbot, dashboard, thermometer,
                                                                             monkeypatch):
    manager, new = dashboard.experiment_manager, f'{LOADED}_as'
    load(qtbot, dashboard, LOADED)
    get_set_state_path(LOADED).joinpath('mine.state').write_bytes(
        get_set_state_path(LOADED).joinpath('default.state').read_bytes())
    modules = list(dashboard.modules_manager.modules_all)
    applied = []
    monkeypatch.setattr(dashboard.state_manager, 'execute_entry', lambda *args, **kwargs: applied.append(args))
    try:
        assert manager.save_as(new, bypass_dialog=True)
        qtbot.wait(200)
        assert applied == []  # its state is not applied again: it could move actuators
        assert dashboard.loaded_name == new and dashboard.modules_manager.modules_all == modules
        assert new in dashboard.mainwindow.windowTitle()
        assert dashboard.state_manager.experiment_filename == new and 'mine' in dashboard.state_manager.entries
        assert dashboard.roi_manager.entry == new
    finally:
        manager.entry_path_from_name(new).unlink(missing_ok=True)
        manager.remove_experiment_related_files(new)


def test_quitting_asks_about_an_experiment_edited_in_the_window(qtbot, dashboard, thermometer, answer):
    manager = dashboard.experiment_manager
    load(qtbot, dashboard, LOADED)
    manager.entry = OTHER
    manager.settings.child('device').addNew('thermometer')
    asked = answer('cancel')
    assert dashboard.quit_fun() is False
    assert asked == [(OTHER, 'quitting')]
    answer('discard')  # the fixture's teardown quits


def test_the_details_write_in_the_loaded_experiment(qtbot, dashboard, thermometer):
    manager = dashboard.experiment_manager
    load(qtbot, dashboard, LOADED)
    device = dashboard.add_device('serial')
    device.initialize(False)
    qtbot.waitUntil(lambda: not device.initialized, timeout=5000)
    manager.save_loaded()
    details = dashboard.instruments_panel.instrument_param(device).child('details')
    assert details['controller_id'] == device.controller_id
    details.child('connection__port').setValue('COM5')
    details.child('open_at_load').setValue(False)
    [entry] = manager.loaded.child('device').children()
    assert (entry['settings', 'port'], entry['info', 'init']) == ('COM5', False)
    assert manager.has_unsaved_loaded()


def test_the_device_settings_in_the_dashboard_leave_the_connection_out(qtbot, dashboard, thermometer):
    device = dashboard.add_device('serial')
    tree = dashboard.device_host.device(device.title).bar.settings_tree  # made when first shown
    [port_item] = [item for item in device.controller.settings.child('port').items if item.treeWidget() is tree]
    assert port_item.isHidden()


def test_the_experiment_dock_and_button_show_the_loaded_experiment(qtbot, dashboard, thermometer):
    manager = dashboard.experiment_manager
    button = dashboard.get_action('show_instruments')
    assert dashboard.instruments_dock.title() == 'Experiment'
    assert button.text() == 'Experiment'  # nothing loaded
    load(qtbot, dashboard, LOADED)
    assert dashboard.experiment_bar.loaded_label.text() == LOADED
    assert button.text() == LOADED and dashboard.mainwindow.windowTitle() == f'PyMoDAQ Dashboard: {LOADED}'
    dashboard.add_device('thermometer')
    assert button.text() == f'{LOADED} *' and dashboard.mainwindow.windowTitle().endswith(f'{LOADED} *')
    manager.save_loaded()
    assert button.text() == LOADED


def test_saving_an_unnamed_experiment_names_the_dashboard_s(qtbot, dashboard, thermometer):
    manager = dashboard.experiment_manager
    dashboard.add_device('thermometer')  # nothing loaded: an unnamed experiment
    assert dashboard.get_action('show_instruments').text() == 'Unnamed experiment *'
    manager.ask_name = lambda: OTHER + '_named'
    try:
        manager.save_loaded()
        assert dashboard.loaded_name == OTHER + '_named'
        assert dashboard.mainwindow.windowTitle() == f'PyMoDAQ Dashboard: {OTHER}_named'
    finally:
        manager.entry_path_from_name(OTHER + '_named').unlink(missing_ok=True)


def test_execute_loads_the_file_after_one_question(qtbot, dashboard, thermometer, answer, monkeypatch):
    manager = dashboard.experiment_manager
    load(qtbot, dashboard, LOADED)
    manager.entry = LOADED  # the loaded one selected: the window shows its tree, unsaved changes included
    dashboard.add_device('thermometer')
    monkeypatch.setattr(type(manager), 'ask_before_executing_unsaved', property(lambda self: True))
    monkeypatch.setattr(type(manager), '_ask_unsaved_changes',
                        lambda self: pytest.fail('a second question about unsaved changes'))
    asked = answer('discard')
    with qtbot.waitSignal(manager.applied_entry, timeout=30000):
        manager.execute_current_entry()  # the toolbar's Execute
    assert asked == [(LOADED, f'loading {LOADED}')]
    assert device_titles(manager.loaded) == [] and dashboard.devices == []  # discarded: not loaded


def test_legacy_modules_show_their_experiment_entry_editable_but_their_plugin(qtbot, dashboard):
    load(qtbot, dashboard, LOADED)
    module = dashboard.actuators_modules[0]
    group = dashboard.instruments_panel.instrument_param(dashboard.instruments_model.instrument(module.title))
    details = group.child('details')
    shown = details.child(module.title) if module.title in [c.name() for c in details.children()] else details
    titles = [leaf.title() for leaf in shown.children()]
    assert 'Init?:' in titles and 'Controller ID:' in titles
    readonly = {leaf.title() for leaf in shown.children() if leaf.opts['readonly']}
    assert 'Type:' in readonly and 'Init?:' not in readonly and 'Controller ID:' not in readonly


def test_a_dashboard_quit_after_a_loading_is_freed(qtbot, tmp_path, monkeypatch):
    """Nothing keeps a quit Dashboard alive: on PySide6, a lambda connected to a signal of an object its owner keeps
    makes a cycle the garbage collector can't see (the experiment lists, the device signals)"""
    import gc
    import weakref

    from qtpy import QtCore

    qt_themes.set_theme(theme=config('gui', 'style', 'theme')[0], style=config('gui', 'style', 'style')[0])
    monkeypatch.setattr(dashboard_module, 'get_set_layout_path', lambda *args, **kwargs: tmp_path)
    shared_ui, dashboard = create_load_dashboard()
    qtbot.addWidget(shared_ui.mainwindow)
    copy = get_set_experiment_path() / f'{LOADED}.xml'
    shutil.copy(get_set_experiment_path() / 'default.xml', copy)
    try:
        dashboard.experiment_manager.update_action_list()
        load(qtbot, dashboard, LOADED)
        gone = weakref.ref(dashboard)
        manager = dashboard.experiment_manager
        monkeypatch.setattr(experiment_manager_module.ExperimentManager, 'ask_unsaved_loaded',
                            staticmethod(lambda name, action: 'discard'))
        shared_ui.quit_fun()
        shared_ui.mainwindow.close()
        shared_ui.mainwindow.deleteLater()  # as qtbot would, at the end of the test
        del dashboard, shared_ui
    finally:
        copy.unlink(missing_ok=True)
        manager.remove_experiment_related_files(LOADED)
    del manager
    qtbot.wait(1500)  # ManagerBase.close_subentries_display keeps the manager 1 s after a loading (a timer)
    QtCore.QCoreApplication.sendPostedEvents(None, QtCore.QEvent.Type.DeferredDelete)
    gc.collect()
    assert gone() is None


def test_a_device_added_closed_gets_the_connection_settings_chosen(qtbot, dashboard, thermometer):
    manager = dashboard.experiment_manager
    load(qtbot, dashboard, LOADED)
    device = dashboard.add_device('serial', 'port_7', open=False,
                                  connection_state={'children': {'port': {'value': 'COM7'}}})
    assert not device.initialized
    assert device.controller.settings['port'] == 'COM7'
    [entry] = manager.loaded.child('device').children()
    assert entry['settings', 'port'] == 'COM7'
    assert manager.has_unsaved_loaded()
