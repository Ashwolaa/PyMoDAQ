"""States applied to a device's controls through the ModulesManager's channel interface, in a real Dashboard"""
from __future__ import annotations

import numpy as np
import pytest

from pymodaq_gui.parameter import Parameter
from pymodaq_gui.parameter.utils import ParameterWithPath
from pymodaq_gui.managers.settings.subentries import SubEntry

from pymodaq.control_modules.devices import discovery
from pymodaq.control_modules.devices.capabilities import control, measurement
from pymodaq.control_modules.devices.device import Device
from pymodaq.utils.managers.experiment.devices import DeviceInfo
from pymodaq.utils.managers.state import state_manager as state_manager_module
from pymodaq.utils.managers.state.state_manager import StateManager
from pymodaq.utils.managers.state.subentries import STATE_OWNER, StateSubEntryHandlerTypes


class _Reading:
    def __init__(self, values: dict):
        self._values = values

    def get_data_from_name(self, name):
        return np.array([self._values[name]])


STOPPED = []  # the quantities whose stop action ran


class Stage(Device):
    params = [{'title': 'Port:', 'name': 'port', 'type': 'str', 'value': 'COM1', 'connection': True},
              {'title': 'Speed:', 'name': 'speed', 'type': 'float', 'value': 10.0}]
    x = control(units='mm', lo=0, hi=10, readback=True, epsilon=0.01, stop=lambda plugin: STOPPED.append('x'))
    mode = control(values=['slow', 'fast', 'turbo'])
    power = measurement(units='W')

    def open(self, settings):
        self.values = {'x': 0., 'mode': 'slow'}
        self.writes = []

    def close(self):
        pass

    def read(self, names=None, fresh=True):
        values = {**self.values, 'x_readback': self.values['x'], 'power': 1.}
        return _Reading({name: values[name] for name in names})

    def write(self, name, value):
        self.writes.append((name, value))
        self.values[name] = value


@pytest.fixture
def dashboard(qtbot, monkeypatch):
    import qt_themes
    from pymodaq_utils.config import GlobalConfig
    from pymodaq.dashboard import create_load_dashboard
    config = GlobalConfig()
    qt_themes.set_theme(theme=config('gui', 'style', 'theme')[0], style=config('gui', 'style', 'style')[0])
    monkeypatch.setattr(discovery, 'load_device_class', lambda name: {'stage': Stage}[name])
    shared_ui, dashboard = create_load_dashboard()
    qtbot.addWidget(shared_ui.mainwindow)
    [stage] = dashboard.load_devices([DeviceInfo(title='stage', device='stage', controller_id=71, do_init=True)])
    qtbot.waitUntil(lambda: stage.initialized, timeout=3000)
    yield dashboard
    dashboard.remove_devices()
    shared_ui.quit_fun()


def actuator_step(key: str, value: float, units: str = '') -> SubEntry:
    return SubEntry(StateSubEntryHandlerTypes.ACTUATOR_VALUE, key, setting=ParameterWithPath(
        parameter=Parameter.create(title='Actuator Value', name='ActuatorValue', type='float', value=value,
                                   suffix=units), path=()))


@pytest.fixture
def apply_state(dashboard, monkeypatch):
    """apply_state(steps): apply a state of these steps with the Dashboard's state manager, the caller blocked"""
    state_manager: StateManager = dashboard.state_manager
    monkeypatch.setattr(state_manager, 'save_new_history_entry', lambda: None)
    monkeypatch.setattr(StateManager, 'experiment_filename', property(lambda self: 'default'))
    monkeypatch.setattr(type(state_manager.experiment_manager), 'applied_entry_name', property(lambda self: 'default'))

    def apply(steps: list[SubEntry]) -> bool:
        monkeypatch.setattr(state_manager_module, 'read_binary_and_deserialize', lambda path: [False] + steps)
        state_manager.execute_entry('unused.state', blocking=True, timeout=5)
        return state_manager.entry_applied
    return apply


def step(kind: str, module: str, value, path=()) -> SubEntry:
    return SubEntry(kind, module, setting=ParameterWithPath(
        parameter=Parameter.create(title=kind, name='step', type='bool' if isinstance(value, bool) else 'float',
                                   value=value), path=path))


def plugin(dashboard) -> Stage:
    return dashboard.devices[0].controller.thread._plugin


def test_a_state_moves_a_device_control_and_a_discrete_one(dashboard, apply_state, qtbot):
    owners = []
    controller = dashboard.devices[0].controller
    controller.owner_changed.connect(lambda name, owner: owners.append((name, owner)))

    assert apply_state([actuator_step('stage/x', 2.5, 'mm'), actuator_step('stage/mode', 2)])
    assert plugin(dashboard).writes == [('x', 2.5), ('mode', 'turbo')]  # a discrete one by index
    assert ('x', STATE_OWNER) in owners and ('mode', STATE_OWNER) in owners  # claimed while applied
    assert controller.owner_of('x') is None and controller.owner_of('mode') is None  # then released


def test_a_state_is_refused_while_another_owner_drives_its_controls(dashboard, apply_state):
    controller = dashboard.devices[0].controller
    with controller.claim(['x'], 'DAQ_Scan'):
        assert not apply_state([actuator_step('stage/x', 2.5, 'mm')])
        assert plugin(dashboard).writes == [] and controller.owner_of('x') == 'DAQ_Scan'


def test_a_failed_step_does_not_keep_the_controls(dashboard, apply_state):
    controller = dashboard.devices[0].controller
    assert apply_state([actuator_step('stage/mode', 5), actuator_step('stage/x', 1., 'mm')])  # no index 5
    assert plugin(dashboard).writes == [('x', 1.)]  # the state goes on
    assert controller.owner_of('mode') is None and controller.owner_of('x') is None


def test_a_device_settings_are_in_the_state_tree(dashboard):
    state_manager = dashboard.state_manager
    state_manager.show()
    group = state_manager.settings.child('device').children()[0]
    assert group['name'] == 'stage' and group['speed'] == 10.
    assert 'port' not in [child.name() for child in group.children()]  # a connection setting: the experiment's
    assert state_manager.get_module_from_param(ParameterWithPath(group.child('speed'))) == 'stage'
    assert 'stage' in state_manager.devices


def test_a_settings_step_writes_the_device_settings(dashboard, apply_state, qtbot):
    path = ['control_modules_settings', 'device', 'device_000', 'speed']
    assert apply_state([step(StateSubEntryHandlerTypes.SETTINGS, 'stage', 3., path)])
    assert dashboard.devices[0].controller.settings['speed'] == 3.


def test_an_older_state_leaves_a_connection_setting_alone(dashboard, apply_state, caplog):
    path = ['control_modules_settings', 'device', 'device_000', 'port']
    assert apply_state([step(StateSubEntryHandlerTypes.SETTINGS, 'stage', 3., path)])
    assert dashboard.devices[0].controller.settings['port'] == 'COM1'
    assert 'port' in caplog.text


def test_init_steps_close_and_open_a_device(dashboard, apply_state, qtbot):
    stage = dashboard.devices[0]
    assert apply_state([step(StateSubEntryHandlerTypes.INIT, 'stage', False)])
    assert not stage.initialized
    assert apply_state([step(StateSubEntryHandlerTypes.INIT, 'stage', True)])
    assert stage.initialized


def test_stop_steps_stop_a_device(dashboard, apply_state, qtbot):
    STOPPED.clear()
    assert apply_state([step(StateSubEntryHandlerTypes.STOP, 'stage', True)])
    qtbot.waitUntil(lambda: STOPPED == ['x'], timeout=2000)
    assert apply_state([step(StateSubEntryHandlerTypes.STOP_ALL, 'None', True)])
    qtbot.waitUntil(lambda: STOPPED == ['x', 'x'], timeout=2000)


def test_init_and_stop_list_devices_not_their_quantities(dashboard):
    from pymodaq.utils.managers.state.subentries import InitSubEntryHandler
    state_manager = dashboard.state_manager
    handler = InitSubEntryHandler(state_manager.config_model, state_manager.settings, actuators=state_manager.actuators,
                                  detectors=state_manager.detectors, devices=state_manager.devices)
    assert handler.modules_and_devices == ['stage']


@pytest.fixture
def included_state(dashboard, monkeypatch, tmp_path):
    """included_state(steps, parallel, blocking): save a state named 'inner', returns the step including it"""
    from serializall import SerializableFactory
    from pymodaq.utils.managers.state.state_runner import serialize_state_header
    monkeypatch.setattr(dashboard.state_manager, 'get_entry_folder', lambda *args, **kwargs: tmp_path)

    def save(steps: list[SubEntry], parallel: bool = False, blocking: bool = True) -> SubEntry:
        content = serialize_state_header(parallel, blocking)
        for entry in steps:
            content += SerializableFactory().get_apply_serializer(entry)
        (tmp_path / 'inner.state').write_bytes(content)
        return SubEntry(StateSubEntryHandlerTypes.STATE, 'None', setting=ParameterWithPath(
            parameter=Parameter.create(title='State', name='State', type='str', value='inner'), path=()))
    return save


def test_the_controls_of_an_included_state_are_claimed(dashboard, apply_state, included_state):
    owners = []
    controller = dashboard.devices[0].controller
    controller.owner_changed.connect(lambda name, owner: owners.append((name, owner)))
    assert apply_state([included_state([actuator_step('stage/x', 2.5, 'mm')])])
    assert plugin(dashboard).writes == [('x', 2.5)]
    assert ('x', STATE_OWNER) in owners and controller.owner_of('x') is None  # claimed, then released


def test_a_state_is_refused_while_another_owner_drives_a_control_of_an_included_one(dashboard, apply_state,
                                                                                     included_state):
    controller = dashboard.devices[0].controller
    with controller.claim(['x'], 'DAQ_Scan'):
        assert not apply_state([actuator_step('stage/mode', 1), included_state([actuator_step('stage/x', 2.5, 'mm')])])
        assert plugin(dashboard).writes == []  # nothing is applied, not even the state's own step


def test_a_move_an_included_state_does_not_wait_for_is_released_at_its_end(dashboard, apply_state, included_state,
                                                                           qtbot):
    controller = dashboard.devices[0].controller
    assert apply_state([included_state([actuator_step('stage/x', 4., 'mm')], parallel=True, blocking=False)])
    qtbot.waitUntil(lambda: controller.owner_of('x') is None, timeout=3000)
    assert plugin(dashboard).writes == [('x', 4.)]


def test_an_included_state_opens_and_closes_a_device(dashboard, apply_state, included_state):
    assert apply_state([included_state([step(StateSubEntryHandlerTypes.INIT, 'stage', False)])])
    assert not dashboard.devices[0].initialized


def test_settings_read_from_a_file_leave_the_connection_out_by_path():
    from pymodaq.utils.managers.state.state_manager import add_device_settings
    read = Parameter.create(name='settings', type='group', children=[  # as from a file: no 'connection' mark
        {'name': 'port', 'type': 'str', 'value': 'COM3'},
        {'name': 'speed', 'type': 'float', 'value': 3.}])
    settings = Parameter.create(name='state', type='group', children=[])
    add_device_settings(settings, [('stage', read)], connection_paths={'stage': [('port',)]})
    group = settings.child('device').children()[0]
    assert [child.name() for child in group.children()] == ['name', 'speed']
    assert [child.name() for child in read.children()] == ['port', 'speed']  # the source left as it was
