"""The Sequencer drives a Dashboard's devices as it drives legacy modules: a device's control is moved by a Move or a
Scanner element, its measurement snapped by a Grab element, under the keys ``device/quantity`` (D2, design §7)"""
from __future__ import annotations

import numpy as np
import pytest
from qtpy import QtCore

from pymodaq_gui.managers.settings.subentries import SubEntry
from pymodaq_gui.parameter import Parameter
from pymodaq_gui.parameter.utils import ParameterWithPath

from pymodaq.control_modules.devices import discovery
from pymodaq.control_modules.devices.capabilities import control, measurement
from pymodaq.control_modules.devices.device import Device
from pymodaq.control_modules.enums import DAQTypesEnum
from pymodaq.extensions.sequencer.sequencer import Sequencer
from pymodaq.extensions.sequencer.utilities.elements.grab import GrabElt, Status
from pymodaq.extensions.sequencer.utilities.elements.move import MoveElt
from pymodaq.extensions.sequencer.utilities.elements.scanner import ScannerElt
from pymodaq.utils.managers.experiment.devices import DeviceInfo
from pymodaq.utils.managers.state import state_manager as state_manager_module
from pymodaq.utils.managers.state.state_manager import StateManager
from pymodaq.utils.managers.state.subentries import StateSubEntryHandlerTypes
from pymodaq.utils.plugin_testing import loaded_extension


class _Reading:
    def __init__(self, values: dict):
        self._values = values

    def get_data_from_name(self, name):
        return np.array([self._values[name]])


class Stage(Device):
    """x settles at once on its readback; power reads 10 * x; every write is recorded"""
    params: list = []
    x = control(units='mm', lo=0, hi=10, readback=True, epsilon=0.01)
    power = measurement(units='W')
    writes: list = []

    def open(self, settings):
        self._x = 0.

    def close(self):
        pass

    def read(self, names=None, fresh=True):
        values = {'x': self._x, 'x_readback': self._x, 'power': 10 * self._x}
        return _Reading({name: values[name] for name in names})

    def write(self, name, value):
        Stage.writes.append((name, value))
        self._x = value


@pytest.fixture
def sequencer_with_a_device(monkeypatch, qtbot):
    monkeypatch.setattr(discovery, 'load_device_class', lambda name: {'seq_stage': Stage}[name])
    monkeypatch.setattr(Stage, 'writes', [])
    with loaded_extension(Sequencer) as (dashboard, sequencer):
        [stage] = dashboard.load_devices([DeviceInfo(title='stage', device='seq_stage', controller_id=62,
                                                     do_init=True)])
        qtbot.waitUntil(lambda: stage.initialized, timeout=5000)
        yield dashboard, sequencer
        dashboard.remove_devices()


def add_element(sequencer: Sequencer, name: str, parent=None):
    """Add an element at the end of the main sequence (or of *parent*'s children), as the user does from an Add
    button"""
    sequence = sequencer.main_sequence
    parent_index = QtCore.QModelIndex() if parent is None else sequence.model.index_from_element(parent)
    sequence.view.create_and_add([name], parent_index)
    return (sequence.root_elt if parent is None else parent).children_without_add[-1]


def run(sequencer: Sequencer, qtbot) -> list:
    """Run the main sequence to its end; returns what its elements logged"""
    logged = []
    sequence = sequencer.main_sequence
    sequence.set_log_callback(logged.append)
    with qtbot.waitSignal(sequence.sequence_finished, timeout=10000):
        sequence.start_sequence()
    return logged


def test_the_device_quantities_are_offered_by_their_keys(sequencer_with_a_device):
    dashboard, _sequencer = sequencer_with_a_device
    assert 'stage/x' in dashboard.modules_manager.actuators_name
    assert 'stage/power' in dashboard.modules_manager.detectors_name


def test_a_move_element_moves_a_device_control(sequencer_with_a_device, qtbot):
    _dashboard, sequencer = sequencer_with_a_device
    move: MoveElt = add_element(sequencer, 'move')
    move._actuator_and_value.add_update_actuator('stage/x', 3., 'mm')

    run(sequencer, qtbot)

    assert Stage.writes == [('x', 3.)]


def test_a_grab_element_snaps_a_device_measurement(sequencer_with_a_device, qtbot):
    _dashboard, sequencer = sequencer_with_a_device
    move: MoveElt = add_element(sequencer, 'move')
    move._actuator_and_value.add_update_actuator('stage/x', 2., 'mm')
    grab: GrabElt = add_element(sequencer, 'grab')
    assert 'stage/power' in grab.detectors
    grab.selected = ['stage/power']
    grab.status = Status.SNAP

    logged = run(sequencer, qtbot)

    [power] = [dwa for dte in logged for dwa in dte if dwa.name == 'power']
    np.testing.assert_allclose(power.value(), 20.)


def test_a_scanner_element_steps_a_device_control(sequencer_with_a_device, qtbot):
    """A scan over a device's control, its measurement snapped at each step"""
    dashboard, sequencer = sequencer_with_a_device
    scanner: ScannerElt = add_element(sequencer, 'scanner')
    scanner.scanner.actuators = [dashboard.modules_manager.get_mod_from_name('stage/x', mod='act')]
    scanner.scanner.set_scan_type_and_subtypes('Scan1D', 'Linear')
    for name, value in (('start', 0.), ('stop', 2.), ('step', 1.)):
        scanner.scanner.scanner.settings.child(name).setValue(value)
    grab: GrabElt = add_element(sequencer, 'grab', parent=scanner)
    grab.selected = ['stage/power']

    logged = run(sequencer, qtbot)

    assert Stage.writes == [('x', 0.), ('x', 1.), ('x', 2.)]
    powers = [float(dwa.value()) for dte in logged for dwa in dte if dwa.name == 'power']
    assert powers == [0., 10., 20.]


def test_the_run_holds_its_channels_and_lets_go_at_its_end(sequencer_with_a_device, qtbot):
    dashboard, sequencer = sequencer_with_a_device
    controller = dashboard.devices[0].controller
    owners = []
    move: MoveElt = add_element(sequencer, 'move')
    move._actuator_and_value.add_update_actuator('stage/x', 1., 'mm')
    move.done_signal.connect(lambda: owners.append(controller.owner_of('x')))

    run(sequencer, qtbot)

    assert owners == ['Sequencer']
    assert controller.owner_of('x') is None


def test_a_channel_driven_by_another_owner_refuses_the_start(sequencer_with_a_device, qtbot):
    dashboard, sequencer = sequencer_with_a_device
    move: MoveElt = add_element(sequencer, 'move')
    move._actuator_and_value.add_update_actuator('stage/x', 1., 'mm')
    sequence = sequencer.main_sequence
    with dashboard.modules_manager.claim(['stage/x'], 'DAQ_Scan'):
        with qtbot.waitSignal(sequence.not_started, timeout=5000) as blocker:
            sequence.start_sequence()

    assert 'DAQ_Scan' in blocker.args[0]
    assert Stage.writes == []
    assert not sequence.machine.isRunning()
    assert sequence.is_action_enabled('start')


def test_a_takeover_stops_the_run(sequencer_with_a_device, qtbot):
    dashboard, sequencer = sequencer_with_a_device
    move: MoveElt = add_element(sequencer, 'move')
    move._actuator_and_value.add_update_actuator('stage/x', 1., 'mm')
    wait = add_element(sequencer, 'wait')
    wait.wait_time = 60000  # the run lasts until the takeover
    sequence = sequencer.main_sequence
    controller = dashboard.devices[0].controller

    sequence.start_sequence()
    qtbot.waitUntil(lambda: Stage.writes == [('x', 1.)], timeout=5000)
    with qtbot.waitSignal(sequence.sequence_finished, timeout=5000):
        dashboard.instruments_model.instrument('stage').take_over('x')

    assert controller.owner_of('x') is None
    assert 'taken over' in sequence.label.text()


def test_a_failed_move_stops_the_run(sequencer_with_a_device, qtbot, monkeypatch):
    _dashboard, sequencer = sequencer_with_a_device

    def jammed(self, name, value):
        raise RuntimeError('the stage is jammed')
    monkeypatch.setattr(Stage, 'write', jammed)
    move: MoveElt = add_element(sequencer, 'move')
    move._actuator_and_value.add_update_actuator('stage/x', 5., 'mm')
    grab: GrabElt = add_element(sequencer, 'grab')
    grab.selected = ['stage/power']

    logged = run(sequencer, qtbot)

    assert not [dwa for dte in logged for dwa in dte if dwa.name == 'power']  # the grab never ran
    assert 'Stopped' in sequencer.main_sequence.label.text()


def test_legacy_modules_are_driven_as_before(sequencer_with_a_device, qtbot):
    """Move and Grab on a legacy DAQ_Move / DAQ_Viewer (the mock plugins) go through the same interface"""
    dashboard, sequencer = sequencer_with_a_device
    creator = dashboard.module_creator
    mover = creator.create_actuator('mover', 'Mock', None)
    creator.set_actuator_type(mover, 'Mock')
    creator.add_actuator(mover)
    mover.init_hardware_ui(True)
    viewer = dashboard.add_det('camera', DAQTypesEnum.DAQ0D, 'Mock')
    viewer.init_hardware_ui(True)
    qtbot.waitUntil(lambda: mover.initialized_state and viewer.initialized_state, timeout=10000)
    dashboard.modules_manager.add_modules([mover, viewer])
    move: MoveElt = add_element(sequencer, 'move')
    move._actuator_and_value.add_update_actuator('mover', 1.5, mover.units)
    grab: GrabElt = add_element(sequencer, 'grab')
    grab.selected = ['camera']
    grabbing: GrabElt = add_element(sequencer, 'grab')
    grabbing.selected = ['camera']
    grabbing.status = Status.GRAB
    wait = add_element(sequencer, 'wait')
    wait.wait_time = 500
    stop: GrabElt = add_element(sequencer, 'grab')
    stop.selected = ['camera']
    stop.status = Status.STOP

    logged = run(sequencer, qtbot)

    assert [dwa for dte in logged for dwa in dte if dwa.name == 'mover']  # done (the mock settles loosely)
    assert len([dte for dte in logged if any(dwa.origin == 'camera' for dwa in dte)]) >= 3  # a snap, then a grab
    qtbot.waitUntil(lambda: not viewer.grab_state, timeout=5000)
    assert 'Stopped' not in sequencer.main_sequence.label.text()


def test_a_grab_element_acquires_a_device_measurement_until_a_stop_element(sequencer_with_a_device, qtbot):
    dashboard, sequencer = sequencer_with_a_device
    controller = dashboard.devices[0].controller
    dashboard.instruments_model.set_quantity_setting('stage/power', 'wait_time', 20)
    periods = []
    grab: GrabElt = add_element(sequencer, 'grab')
    grab.selected = ['stage/power']
    grab.status = Status.GRAB
    grab.done_signal.connect(lambda: periods.append(controller._polled['power'].period_ms))
    wait = add_element(sequencer, 'wait')
    wait.wait_time = 300
    stop: GrabElt = add_element(sequencer, 'grab')
    stop.selected = ['stage/power']
    stop.status = Status.STOP

    logged = run(sequencer, qtbot)

    assert periods == [20]  # the row's wait time
    assert len([dwa for dte in logged for dwa in dte if dwa.name == 'power']) >= 2
    assert not controller.is_polled('power')


def test_a_grab_started_by_the_run_ends_with_it(sequencer_with_a_device, qtbot):
    dashboard, sequencer = sequencer_with_a_device
    controller = dashboard.devices[0].controller
    grab: GrabElt = add_element(sequencer, 'grab')
    grab.selected = ['stage/power']
    grab.status = Status.GRAB
    wait = add_element(sequencer, 'wait')
    wait.wait_time = 100

    logged = run(sequencer, qtbot)
    n_logged = len(logged)
    qtbot.wait(200)

    assert not controller.is_polled('power') and controller.owner_of('power') is None
    assert len(logged) == n_logged  # nothing logged once the run is over


def test_a_threshold_condition_reads_a_device_measurement_as_the_run(sequencer_with_a_device, qtbot, monkeypatch):
    """While power < 25: power goes up by 10 at each reading, so the loop runs 3 times; the run holds power"""
    dashboard, sequencer = sequencer_with_a_device
    controller = dashboard.devices[0].controller
    readings = []

    def rising(self, names=None, fresh=True):
        readings.append(controller.owner_of('power'))
        return _Reading({name: 10. * len(readings) for name in names})
    monkeypatch.setattr(Stage, 'read', rising)
    dashboard.experiment_manager.set_entry_applied(True)  # the threshold condition wants one (loaded here by hand)
    loop = add_element(sequencer, 'while')
    loop.choice_model = 'threshold'
    model = loop.choice_model
    model.settings['detectors'] = dict(all_items=['stage/power'], selected=['stage/power'])
    model.settings.child('data_name').setLimits(['stage/power'])
    model.settings['data_name'] = 'stage/power'
    model.settings['direction'] = 'Below'
    model.settings['threshold'] = 25.
    inside = []
    wait = add_element(sequencer, 'wait', parent=loop)
    wait.wait_time = 10
    wait.done_signal.connect(lambda: inside.append(1))

    run(sequencer, qtbot)

    assert len(inside) == 2  # 10, 20: below; 30: done
    assert set(readings) == {'Sequencer'}
    assert controller.owner_of('power') is None


@pytest.fixture
def a_state(sequencer_with_a_device, monkeypatch):
    """a_state(steps, experiment='default'): the state 'to_four' of these steps, offered by the state manager as if
    saved for the loaded experiment *experiment*"""
    dashboard, _sequencer = sequencer_with_a_device
    state_manager = dashboard.state_manager
    dashboard.experiment_manager.set_entry_applied(True)
    monkeypatch.setattr(state_manager, 'save_new_history_entry', lambda: None)
    monkeypatch.setattr(StateManager, 'experiment_filename', property(lambda self: 'default'))
    monkeypatch.setattr(StateManager, 'entries', property(lambda self: ['to_four']))

    def make(steps: list, experiment: str = 'default'):
        monkeypatch.setattr(type(state_manager.experiment_manager), 'applied_entry_name',
                            property(lambda self: experiment))
        monkeypatch.setattr(state_manager_module, 'read_binary_and_deserialize', lambda path: [False] + steps)
    return make


def actuator_step(key: str, value: float):
    return SubEntry(StateSubEntryHandlerTypes.ACTUATOR_VALUE, key, setting=ParameterWithPath(
        parameter=Parameter.create(title='Actuator Value', name='ActuatorValue', type='float', value=value,
                                   suffix='mm'), path=()))


def test_a_state_element_moves_the_controls_the_run_holds(sequencer_with_a_device, a_state, qtbot):
    dashboard, sequencer = sequencer_with_a_device
    controller = dashboard.devices[0].controller
    a_state([actuator_step('stage/x', 4.)])
    move: MoveElt = add_element(sequencer, 'move')
    move._actuator_and_value.add_update_actuator('stage/x', 1., 'mm')
    state = add_element(sequencer, 'state')
    state.state = 'to_four'
    owners = []
    state.done_signal.connect(lambda: owners.append(controller.owner_of('x')))

    assert sequencer.main_sequence.used_keys() == ['stage/x']
    run(sequencer, qtbot)

    assert Stage.writes == [('x', 1.), ('x', 4.)]
    assert owners == ['Sequencer']  # the state did not take it, nor let go of it
    assert controller.owner_of('x') is None
    assert 'Stopped' not in sequencer.main_sequence.label.text()


def test_a_refused_state_stops_the_run(sequencer_with_a_device, a_state, qtbot):
    _dashboard, sequencer = sequencer_with_a_device
    a_state([actuator_step('stage/x', 4.)], experiment='another one')
    state = add_element(sequencer, 'state')
    state.state = 'to_four'
    move: MoveElt = add_element(sequencer, 'move')
    move._actuator_and_value.add_update_actuator('stage/x', 1., 'mm')

    run(sequencer, qtbot)

    assert Stage.writes == []
    assert 'Stopped' in sequencer.main_sequence.label.text()


def test_a_sequence_on_a_device_is_saved_and_loaded_by_keys(sequencer_with_a_device, qtbot, tmp_path):
    dashboard, sequencer = sequencer_with_a_device
    move: MoveElt = add_element(sequencer, 'move')
    move._actuator_and_value.add_update_actuator('stage/x', 3., 'mm')
    scanner: ScannerElt = add_element(sequencer, 'scanner')
    scanner.scanner.actuators = [dashboard.modules_manager.get_mod_from_name('stage/x', mod='act')]
    scanner.scanner.set_scan_type_and_subtypes('Scan1D', 'Linear')
    for name, value in (('start', 0.), ('stop', 1.), ('step', 1.)):
        scanner.scanner.scanner.settings.child(name).setValue(value)
    grab: GrabElt = add_element(sequencer, 'grab', parent=scanner)
    grab.selected = ['stage/power']
    path = tmp_path / 'device.seq'
    sequencer.save_sequence(path)

    sequencer.load_sequence(path)

    assert sequencer.main_sequence.used_keys() == ['stage/x', 'stage/power']
    logged = run(sequencer, qtbot)
    assert Stage.writes == [('x', 3.), ('x', 0.), ('x', 1.)]
    assert [float(dwa.value()) for dte in logged for dwa in dte if dwa.name == 'power'] == [0., 10.]


def test_the_move_editor_offers_and_edits_a_device_control(sequencer_with_a_device, qtbot):
    _dashboard, sequencer = sequencer_with_a_device
    move: MoveElt = add_element(sequencer, 'move')
    editor = move.create_widget()
    qtbot.addWidget(editor)
    settings = editor.settings

    settings.addNew(('stage/x',))  # as the editor's Add menu does
    settings.child('stage/x').setValue(0.0025)  # shown in SI units with a prefix (2.5 mm), as for a DAQ_Move

    assert settings.child('stage/x').opts['suffix'] == 'm'
    assert move.used_keys() == ['stage/x']
    run(sequencer, qtbot)
    assert Stage.writes == [('x', pytest.approx(2.5))]  # in the control's own units
