"""The loaded experiment of the experiment manager: its own tree, where the Dashboard writes its changes back"""
import os

import pytest

from pymodaq_gui.parameter import Parameter, ioxml

from pymodaq.control_modules.devices import discovery
from pymodaq.control_modules.devices.capabilities import measurement
from pymodaq.control_modules.devices.device import Device
from pymodaq.utils.config import get_set_experiment_path
from pymodaq.utils.managers.experiment.devices import DEVICE_GROUP, devices_from_experiment
from pymodaq.utils.managers.experiment.experiment_manager import ExperimentManager

# one name per process: test workers running in parallel share the experiment folder
FIRST = f'experiment_loaded_test_first_{os.getpid()}'
SECOND = f'experiment_loaded_test_second_{os.getpid()}'
NAMED = f'experiment_loaded_test_named_{os.getpid()}'


class Probe(Device):
    params: list = []
    power = measurement(units='W')
    current = measurement(units='A')

    def open(self, settings):
        pass

    def close(self):
        pass

    def read(self, names=None, fresh=True):
        return None


class Serial(Probe):
    params = [{'title': 'Port:', 'name': 'port', 'type': 'str', 'value': 'COM1', 'connection': True},
              {'title': 'Gain:', 'name': 'gain', 'type': 'int', 'value': 1}]


@pytest.fixture
def probe_installed(monkeypatch):
    monkeypatch.setattr(discovery, 'get_device_names', lambda: ['probe', 'serial'])
    monkeypatch.setattr(discovery, 'load_device_class', lambda name: {'probe': Probe, 'serial': Serial}[name])


@pytest.fixture
def manager(qtbot, probe_installed):
    """A manager with two experiments saved, FIRST holding one probe, SECOND none; FIRST selected"""
    manager = ExperimentManager()
    qtbot.addWidget(manager.mainwindow)
    folder = get_set_experiment_path()
    for name, devices in ((FIRST, ['probe']), (SECOND, [])):
        settings = Parameter.create(name='Preset', type='group', children=ExperimentManager.params)
        for device in devices:
            settings.child(DEVICE_GROUP).addNew(device)
        manager.save_entries(folder / f'{name}.xml', settings=settings)
    manager.update_action_list()
    for name in (FIRST, SECOND):  # as the manager writes them once read (reading renames the root)
        manager.update_entry(name)
        manager.save_entries(folder / f'{name}.xml')
    manager.update_entry(FIRST)
    yield manager
    manager.quit_fun()
    for name in (FIRST, SECOND, NAMED):
        (folder / f'{name}.xml').unlink(missing_ok=True)


def titles(settings: Parameter) -> list[str]:
    return [device.title for device in devices_from_experiment(settings)]


def test_nothing_is_loaded_at_first(manager):
    assert manager.loaded is None and manager.loaded_name is None
    assert not manager.has_unsaved_loaded()
    manager.set_device_in_use('probe_00/power', False)  # nowhere to write: nothing happens
    manager.remove_device_entry('probe_00')


def test_a_tick_is_written_in_the_loaded_experiment_not_the_selected_one(manager):
    manager.set_loaded(manager.settings, FIRST)
    manager.update_entry(SECOND)
    manager.update_entry(FIRST)  # FIRST selected again: the loaded tree, not a copy from its file
    assert manager.settings is manager.loaded

    manager.update_entry(SECOND)
    selected = manager.settings
    manager.set_device_in_use('probe_00/power', False)
    assert devices_from_experiment(manager.loaded)[0].in_use == {'current'}
    assert selected is not manager.loaded and titles(selected) == []


def test_the_window_leaves_the_loaded_experiment_s_devices_to_the_experiment_dock(manager):
    def devices_shown(settings):
        shown = []
        for item in list(settings.child(DEVICE_GROUP).items):
            try:
                if item.treeWidget() is manager.tree:
                    shown.append(not item.isHidden())
            except RuntimeError:  # an item of a view since gone
                pass
        return shown

    manager.set_loaded(manager.settings, FIRST)
    manager.update_entry(SECOND)
    assert devices_shown(manager.settings) == [True]  # another experiment: its devices, from its file
    manager.update_entry(FIRST)
    assert manager.settings is manager.loaded and devices_shown(manager.loaded) == [False]
    assert not manager.has_unsaved_loaded()  # hidden in the window only: nothing written in the file


def test_a_row_name_is_written_in_the_loaded_experiment(manager):
    manager.set_loaded(manager.settings, FIRST)
    manager.set_device_row_name('probe_00/power', 'Laser power')
    assert devices_from_experiment(manager.loaded)[0].names == {'power': 'Laser power'}
    assert manager.has_unsaved_loaded()
    manager.set_device_row_name('probe_00/power', '')
    assert devices_from_experiment(manager.loaded)[0].names == {}


def test_a_quantity_setting_is_written_in_the_loaded_experiment(manager):
    manager.set_loaded(manager.settings, FIRST)
    manager.set_device_quantity_setting('probe_00/power', 'wait_time', 30)
    assert devices_from_experiment(manager.loaded)[0].quantity_settings == {'power': {'wait_time': 30}}
    assert manager.has_unsaved_loaded()


def test_unsaved_changes_of_the_loaded_experiment(manager):
    manager.set_loaded(manager.settings, FIRST)
    assert not manager.has_unsaved_loaded()
    changes = []
    manager.loaded_changed.connect(lambda: changes.append(True))

    manager.set_device_in_use('probe_00/power', False)
    assert manager.has_unsaved_loaded() and changes

    manager.update_entry(SECOND)  # saved even though another one is selected
    assert manager.save_loaded()
    assert not manager.has_unsaved_loaded()
    saved = Parameter.create(**ioxml.xml_file_to_parameter_dict(manager.entry_path_from_name(FIRST)))
    assert devices_from_experiment(saved)[0].in_use == {'current'}


def test_adding_and_removing_a_device(manager):
    manager.set_loaded(manager.settings, FIRST)
    manager.add_device_entry('probe', title='other probe', controller_id=3)
    assert titles(manager.loaded) == ['probe_00', 'other probe']
    [_, added] = devices_from_experiment(manager.loaded)
    assert (added.device, added.controller_id, added.in_use) == ('probe', 3, {'power', 'current'})

    manager.remove_device_entry('probe_00')
    assert titles(manager.loaded) == ['other probe']
    assert manager.has_unsaved_loaded()


@pytest.mark.parametrize('do_init', [False, True])
def test_a_legacy_module_added_is_written_to_initialise_as_it_was_chosen(manager, do_init):
    from pymodaq.utils.managers.modules.loader import PluginInfo
    from pymodaq.utils.managers.modules.utils import ModuleType
    manager.add_legacy_entry(PluginInfo(id=4, name='stage', class_name='Mock', type=ModuleType.Actuator,
                                        do_init=do_init, axis_name='X'))
    [entry] = manager.loaded.child(ModuleType.Actuator.value).children()
    assert entry['name'] == 'stage' and entry['info', 'init'] is do_init


def test_adding_with_nothing_loaded_starts_an_unnamed_experiment(manager):
    manager.add_device_entry('probe', title='probe', controller_id=1)
    assert manager.loaded is not None and manager.loaded_name is None
    assert titles(manager.loaded) == ['probe']
    assert titles(manager.settings) == ['probe_00']  # the selected one is left alone
    assert manager.has_unsaved_loaded()


def test_saving_an_unnamed_experiment_asks_its_name(manager):
    manager.add_device_entry('probe', title='probe', controller_id=1)
    manager.ask_name = lambda: None  # cancelled
    assert not manager.save_loaded()
    assert manager.loaded_name is None

    manager.ask_name = lambda: NAMED
    assert manager.save_loaded()
    assert manager.loaded_name == NAMED and manager.applied_entry_name == NAMED
    assert NAMED in manager.entries
    assert not manager.has_unsaved_loaded()


def test_a_new_experiment_does_not_empty_the_loaded_one(manager):
    manager.set_loaded(manager.settings, FIRST)
    manager.do_things_for_new_creation()
    assert titles(manager.loaded) == ['probe_00']
    assert titles(manager.settings) == []


def test_saving_from_the_window_saves_the_loaded_experiment(manager):
    manager.set_loaded(manager.settings, FIRST)
    manager.set_device_in_use('probe_00/power', False)
    manager.save_check(FIRST, bypass_dialog=True)  # the window's Save, FIRST selected: the same tree
    assert not manager.has_unsaved_loaded()


def test_a_file_not_written_by_the_manager_is_not_a_change(manager):
    path = manager.entry_path_from_name(FIRST)
    path.write_text(path.read_text().replace('><', '>\n<'))  # same experiment, other layout
    manager.set_loaded(manager.create_parameter(path), FIRST)
    assert not manager.has_unsaved_loaded()


def test_a_connection_setting_is_written_in_the_loaded_experiment(manager):
    manager.set_loaded(manager.settings, FIRST)
    manager.add_device_entry('serial', title='serial', controller_id=1)
    manager.set_device_setting('serial', ('port',), 'COM4')
    manager.set_device_setting('nothing', ('port',), 'COM5')  # not a device of the experiment: nothing happens
    manager.set_device_setting('serial', ('gain',), 5)  # not in the entry: nothing happens
    entry = manager.loaded.child(DEVICE_GROUP).children()[-1]
    assert [child.name() for child in entry.child('settings').children()] == ['port']
    assert entry['settings', 'port'] == 'COM4'


def test_an_info_field_is_written_in_the_loaded_experiment(manager):
    manager.set_device_info('probe_00', 'init', False)  # nothing loaded: nothing happens
    manager.set_loaded(manager.settings, FIRST)
    manager.set_device_info('probe_00', 'init', False)
    manager.set_device_info('nothing', 'init', False)
    assert devices_from_experiment(manager.loaded)[0].do_init is False
    assert manager.has_unsaved_loaded()
