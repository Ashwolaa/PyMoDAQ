"""The Devices group of an experiment (groupdevice): entries, saving, reading back, older experiments"""
import pytest

from pymodaq_gui.parameter import Parameter, ioxml

from pymodaq.control_modules.devices import discovery
from pymodaq.control_modules.devices.capabilities import Capabilities, control, measurement
from pymodaq.control_modules.devices.device import Device
from pymodaq.utils.managers.experiment import devices as devices_module
from pymodaq.utils.managers.experiment.devices import (
    DEVICE_GROUP, DeviceInfo, default_in_use, device_entry, devices_from_experiment, ensure_device_group)
from pymodaq.utils.managers.experiment.experiment_manager import ExperimentManager


class Stage(Device):
    params = [{'title': 'Port:', 'name': 'port', 'type': 'str', 'value': 'COM1', 'connection': True},
              {'title': 'Speed:', 'name': 'speed', 'type': 'float', 'value': 10.0}]

    enable = control(values=['disabled', 'enabled'], merge_into='x')
    x = control(units='mm', lo=0, hi=10, readback=True, label='X axis')
    power = measurement(units='W')
    mode = control(values=['fast', 'slow'])  # discrete, with a row of its own

    def open(self, settings):
        pass

    def close(self):
        pass

    def read(self, names):
        return None


@pytest.fixture
def stage_installed(monkeypatch):
    """Stage is the only installed device, named 'stage'"""
    monkeypatch.setattr(discovery, 'get_device_names', lambda: ['stage'])
    monkeypatch.setattr(discovery, 'load_device_class', lambda name: {'stage': Stage}[name])


def experiment() -> Parameter:
    return Parameter.create(name='Preset', type='group', children=ExperimentManager.params)


def test_default_in_use_ticks_rows_but_not_discrete_ones():
    # x_readback and enable are shown in x's row: they have no tick of their own
    assert default_in_use(Capabilities.from_device(Stage)) == {'x', 'power'}


def test_an_entry_holds_info_settings_and_quantities():
    entry = Parameter.create(**device_entry('stage', title='stage_00', name='device00', controller_id=3,
                                            device_class=Stage))
    assert entry['name'] == 'stage_00'
    assert (entry['info', 'type'], entry['info', 'init'], entry['info', 'controller_ID']) == ('stage', True, 3)
    assert [child.name() for child in entry.child('settings').children()] == ['port']  # the connection only
    quantities = {child.name(): (child.title(), child.value()) for child in entry.child('quantities').children()}
    assert quantities == {'power': ('Power', True), 'x': ('X axis', True), 'mode': ('Mode', False)}


def test_the_add_menu_lists_installed_devices_and_adds_entries(stage_installed):
    settings = experiment()
    group = settings.child(DEVICE_GROUP)
    assert group.opts['addMenu'] == ['stage']
    group.addNew(('stage',))
    group.addNew('stage')
    titles = [child['name'] for child in group.children()]
    assert titles == ['stage_00', 'stage_01']
    assert [child['info', 'controller_ID'] for child in group.children()] == [0, 1]  # two physical stages


def test_devices_from_experiment_after_an_xml_round_trip(stage_installed, tmp_path):
    settings = experiment()
    group = settings.child(DEVICE_GROUP)
    group.addNew('stage')
    entry = group.children()[0]
    entry.child('settings', 'port').setValue('COM3')
    entry.child('quantities', 'power').setValue(False)
    entry.child('info', 'init').setValue(False)
    entry.child('row_names', 'x').setValue('Delay')

    path = tmp_path / 'with_devices.xml'
    ioxml.parameter_to_xml_file(settings, path)
    loaded = Parameter.create(**ioxml.xml_file_to_parameter_dict(path))

    assert loaded.child(DEVICE_GROUP).type() == 'groupdevice'
    [info] = devices_from_experiment(loaded)
    assert info == DeviceInfo(title='stage_00', device='stage', controller_id=0, do_init=False,
                              settings_state={'children': {'port': {'value': 'COM3'}}},
                              in_use={'x'}, names={'x': 'Delay'})


def test_quantity_settings_are_written_in_the_entry_only_when_set(stage_installed):
    from pymodaq.utils.managers.experiment.devices import set_quantity_setting_in_entry
    settings = experiment()
    group = settings.child(DEVICE_GROUP)
    group.addNew('stage')
    entry = group.children()[0]
    set_quantity_setting_in_entry(entry, 'x', 'wait_time', None)  # a default: nothing to write
    assert 'quantity_settings' not in [child.name() for child in entry.children()]
    set_quantity_setting_in_entry(entry, 'x', 'wait_time', 25)
    assert devices_from_experiment(settings)[0].quantity_settings == {'x': {'wait_time': 25}}
    set_quantity_setting_in_entry(entry, 'x', 'wait_time', None)  # back to its default: taken out
    assert devices_from_experiment(settings)[0].quantity_settings == {}


def test_a_part_hidden_is_kept_through_an_xml_round_trip(stage_installed, tmp_path):
    from pymodaq.utils.managers.experiment.devices import set_part_hidden_in_entry
    settings = experiment()
    settings.child(DEVICE_GROUP).addNew('stage')
    entry = settings.child(DEVICE_GROUP).children()[0]
    before = ioxml.parameter_to_xml_string(settings)
    set_part_hidden_in_entry(entry, 'x_readback', 'X readback', hidden=False)  # shown already: nothing to write
    assert ioxml.parameter_to_xml_string(settings) == before
    set_part_hidden_in_entry(entry, 'x_readback', 'X readback', hidden=True)
    path = tmp_path / 'hidden.xml'
    ioxml.parameter_to_xml_file(settings, path)
    loaded = Parameter.create(**ioxml.xml_file_to_parameter_dict(path))
    assert devices_from_experiment(loaded)[0].hidden_parts == {'x_readback'}
    set_part_hidden_in_entry(entry, 'x_readback', 'X readback', hidden=False)
    assert ioxml.parameter_to_xml_string(settings) == before  # not an unsaved change any more


def test_a_timeout_is_kept_through_an_xml_round_trip(stage_installed, tmp_path):
    from pymodaq.utils.managers.experiment.devices import set_quantity_setting_in_entry
    settings = experiment()
    group = settings.child(DEVICE_GROUP)
    group.addNew('stage')
    set_quantity_setting_in_entry(group.children()[0], 'x', 'timeout', 2.5)
    path = tmp_path / 'with_a_timeout.xml'
    ioxml.parameter_to_xml_file(settings, path)
    loaded = Parameter.create(**ioxml.xml_file_to_parameter_dict(path))
    assert devices_from_experiment(loaded)[0].quantity_settings == {'x': {'timeout': 2.5}}



def test_bounds_are_kept_through_an_xml_round_trip(stage_installed, tmp_path):
    from pymodaq.utils.managers.experiment.devices import set_quantity_setting_in_entry
    settings = experiment()
    group = settings.child(DEVICE_GROUP)
    group.addNew('stage')
    set_quantity_setting_in_entry(group.children()[0], 'x', 'bounds', '[1.5, null]')
    path = tmp_path / 'with_bounds.xml'
    ioxml.parameter_to_xml_file(settings, path)
    loaded = Parameter.create(**ioxml.xml_file_to_parameter_dict(path))
    assert devices_from_experiment(loaded)[0].quantity_settings == {'x': {'bounds': '[1.5, null]'}}

def test_settings_made_quantities_are_written_with_their_rows_and_kept_through_xml(stage_installed, tmp_path):
    from pymodaq.utils.managers.experiment.devices import (
        set_quantity_setting_in_entry, set_row_name_in_entry, set_setting_quantities_in_entry)
    settings = experiment()
    group = settings.child(DEVICE_GROUP)
    group.addNew('stage')
    entry = group.children()[0]
    set_setting_quantities_in_entry(entry, {'speed': ('control', 'Speed')})
    assert entry.child('quantities', 'speed').value()  # its row, shown
    set_row_name_in_entry(entry, 'speed', 'Velocity')
    set_quantity_setting_in_entry(entry, 'speed', 'timeout', 3.0)
    path = tmp_path / 'with_a_setting_quantity.xml'
    ioxml.parameter_to_xml_file(settings, path)
    [info] = devices_from_experiment(Parameter.create(**ioxml.xml_file_to_parameter_dict(path)))
    assert info.setting_quantities == {'speed': 'control'}
    assert 'speed' in info.in_use and info.names == {'speed': 'Velocity'}
    assert info.quantity_settings == {'speed': {'timeout': 3.0}}
    set_setting_quantities_in_entry(entry, {})  # no longer: its lines go
    [info] = devices_from_experiment(settings)
    assert (info.setting_quantities, info.names, info.quantity_settings) == ({}, {}, {})
    assert 'speed' not in [child.name() for child in entry.child('quantities').children()]


def test_an_entry_saved_before_row_names_gets_them_when_one_is_given(stage_installed):
    from pymodaq.utils.managers.experiment.devices import set_row_name_in_entry
    settings = experiment()
    group = settings.child(DEVICE_GROUP)
    group.addNew('stage')
    entry = group.children()[0]
    entry.removeChild(entry.child('row_names'))  # as saved before rows had names
    assert devices_from_experiment(settings)[0].names == {}
    set_row_name_in_entry(entry, 'x', '')  # a default name: nothing to write
    assert 'row_names' not in [child.name() for child in entry.children()]
    set_row_name_in_entry(entry, 'x', 'Delay')
    assert devices_from_experiment(settings)[0].names == {'x': 'Delay'}
    assert entry.child('row_names', 'x').title() == entry.child('quantities', 'x').title()


@pytest.mark.parametrize('titles, match', [(['a/b'], "cannot hold a '/'"), (['a', 'a'], 'unique')])
def test_titles_are_checked(stage_installed, titles, match):
    settings = experiment()
    group = settings.child(DEVICE_GROUP)
    for title in titles:
        group.addNew('stage')
        group.children()[-1].child('name').setValue(title)
    with pytest.raises(ValueError, match=match):
        devices_from_experiment(settings)


def test_an_older_experiment_has_no_devices():
    older = Parameter.create(name='Preset', type='group', children=ExperimentManager.params_act +
                             ExperimentManager.params_det)
    assert devices_from_experiment(older) == []
    ensure_device_group(older)
    ensure_device_group(older)  # once only
    assert [child.name() for child in older.children()] == ['actuator', 'detector', DEVICE_GROUP]


def test_an_empty_device_group_is_not_saved(tmp_path, qtbot):
    """An experiment without devices is saved as before devices existed: loading it does not modify it"""
    manager = ExperimentManager()
    qtbot.addWidget(manager.mainwindow)
    older = Parameter.create(name='Preset', type='group', children=ExperimentManager.params_act +
                             ExperimentManager.params_det)
    path = tmp_path / 'older.xml'
    ioxml.parameter_to_xml_file(older, path)
    manager.settings = path
    manager.save_entries(path)  # as the manager writes it (loading renames the root), but without the group
    before = path.read_bytes()

    manager.settings = path
    ensure_device_group(manager.settings)
    manager.save_entries(path)
    assert path.read_bytes() == before
    manager.quit_fun()


def test_a_device_entry_is_saved(stage_installed, tmp_path, qtbot):
    manager = ExperimentManager()
    qtbot.addWidget(manager.mainwindow)
    manager.settings = experiment()
    manager.settings.child(DEVICE_GROUP).addNew('stage')
    path = tmp_path / 'with_devices.xml'
    manager.save_entries(path)
    assert [d.title for d in devices_from_experiment(Parameter.create(**ioxml.xml_file_to_parameter_dict(path)))] \
        == ['stage_00']
    manager.quit_fun()


def test_device_entry_loads_the_class_from_its_entry_point(stage_installed):
    assert Parameter.create(**device_entry('stage', 'a', 'device00'))['settings', 'port'] == 'COM1'


def test_the_module_registers_the_parameter_type():
    assert devices_module.DEVICE_GROUP_PARAM['type'] == 'groupdevice'
    assert type(Parameter.create(name='d', type='groupdevice')).__name__ == 'ExperimentScalableGroupDevice'


def test_a_tick_from_the_panel_is_written_in_the_experiment(stage_installed, qtbot):
    manager = ExperimentManager()
    qtbot.addWidget(manager.mainwindow)
    manager.settings = experiment()
    manager.settings.child(DEVICE_GROUP).addNew('stage')
    manager.set_loaded(manager.settings, 'with a stage')
    manager.set_device_in_use('stage_00/power', False)
    manager.set_device_in_use('stage_00/x_readback', True)  # not a row: nothing to write
    manager.set_device_in_use('other/power', True)  # not a device of this experiment
    [info] = devices_from_experiment(manager.loaded)
    assert info.in_use == {'x'}
    manager.quit_fun()
