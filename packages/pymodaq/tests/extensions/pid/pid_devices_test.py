"""The PID drives a Dashboard's device quantities as it drives legacy modules (D2, design §7): its loop reads its
detectors and moves its actuators as the PID, claiming them while it runs: another owner refuses the start, a
takeover or a failed step stops it"""
from __future__ import annotations

import time

import numpy as np
import pytest

from pymodaq_data import DataCalculated, DataToExport

from pymodaq.control_modules.daq_viewer import DAQTypesEnum
from pymodaq.control_modules.devices import discovery
from pymodaq.control_modules.devices.capabilities import control, measurement
from pymodaq.control_modules.devices.controller import Owner
from pymodaq.control_modules.devices.device import Device
from pymodaq.control_modules.thread_commands import ControlToHardwareMove
from pymodaq.extensions.pid.pid_controller import DAQ_PID
from pymodaq.extensions.pid.utils import PIDModelGeneric
from pymodaq.utils.managers.experiment.devices import DeviceInfo
from pymodaq.utils.plugin_testing import loaded_extension


class _Reading:
    def __init__(self, values: dict):
        self._values = values

    def get_data_from_name(self, name):
        return np.array([self._values[name]])


class Stage(Device):
    """power reads 10 * x; a read fails once *failing* is set. As a real stage, it answers where x is by its readback
    only, not for the control itself"""
    params: list = []
    x = control(units='mm', lo=-10, hi=10, readback=True, epsilon=0.001)
    power = measurement(units='W')
    position = 0.
    failing = False

    def open(self, settings):
        Stage.position = 1.

    def close(self):
        pass

    def read(self, names=None, fresh=True):
        if Stage.failing and 'power' in names:
            raise RuntimeError('the power meter is unplugged')
        values = {'x_readback': Stage.position, 'power': 10 * Stage.position}
        return _Reading({name: values[name] for name in names})

    def write(self, name, value):
        Stage.position = value


class SlowStage(Stage):
    """x moves at 2 mm/s towards its target"""
    x = control(units='mm', lo=-10, hi=10, readback=True, epsilon=0.001)
    power = measurement(units='W')
    target = furthest = 1.
    moved_at = 0.

    def open(self, settings):
        SlowStage.position = SlowStage.target = SlowStage.furthest = 1.
        SlowStage.moved_at = time.monotonic()

    def advance(self):
        now = time.monotonic()
        step = 2. * (now - SlowStage.moved_at)
        SlowStage.moved_at = now
        SlowStage.position += float(np.clip(SlowStage.target - SlowStage.position, -step, step))

    def read(self, names=None, fresh=True):
        self.advance()
        values = {'x_readback': SlowStage.position, 'power': 10 * SlowStage.position}
        return _Reading({name: values[name] for name in names})

    def write(self, name, value):
        self.advance()
        SlowStage.target = value
        SlowStage.furthest = max(SlowStage.furthest, value)


class StageModel(PIDModelGeneric):
    """Keeps power at its setpoint by moving x"""
    params: list = []
    Nsetpoints = 1
    setpoint_ini = [30.]
    setpoints_names = ['power']
    actuators_name = ['stage/x']
    detectors_name = ['stage/power']

    def convert_input(self, measurements: DataToExport) -> DataToExport:
        assert measurements.get_full_names() == self.detectors_name or self.detectors_name == ['camera']
        return DataToExport('inputs', data=[DataCalculated('power', data=[measurements[0].data[0]])])


class LegacyModel(StageModel):
    actuators_name = ['mover']
    detectors_name = ['camera']


def use_model(pid: DAQ_PID, monkeypatch, model: type[PIDModelGeneric]):
    monkeypatch.setattr(DAQ_PID, 'models', [{'name': model.__name__, 'class': model}])
    pid.settings.child('models', 'model_class').setLimits([model.__name__])
    pid.settings.child('models', 'model_class').setValue(model.__name__)
    pid.set_model()
    pid.ini_model()
    constants = pid.settings.child('main_settings', 'pid_settings', 'pid_constants')
    constants.child('kp').setValue(0.02)
    constants.child('ki').setValue(0.)
    constants.child('kd').setValue(0.)
    pid.settings.child('main_settings', 'pid_settings', 'sample_time').setValue(20)
    pid.set_action_checked('ini_pid', True)
    pid.ini_PID()


@pytest.fixture
def pid_with_a_device(monkeypatch, qtbot, request):
    Stage.failing = False
    stage_class = getattr(request, 'param', Stage)
    monkeypatch.setattr(discovery, 'load_device_class', lambda name: {'pid_stage': stage_class}[name])
    with loaded_extension(DAQ_PID) as (dashboard, pid):
        [stage] = dashboard.load_devices([DeviceInfo(title='stage', device='pid_stage', controller_id=81,
                                                     do_init=True)])
        qtbot.waitUntil(lambda: stage.initialized, timeout=5000)
        yield dashboard, pid
        if pid.is_action_checked('ini_pid'):
            pid.set_action_checked('ini_pid', False)
            pid.ini_PID()
        dashboard.remove_devices()


def run(pid: DAQ_PID):
    pid.set_action_checked('run', True)
    pid.run_PID()
    pid.set_action_checked('pause', False)
    pid.pause_PID()


def running(pid: DAQ_PID) -> bool:
    return pid.is_action_checked('run')


def status(pid: DAQ_PID) -> str:
    return pid.get_action('pid_status').text()


def test_the_loop_keeps_a_device_measurement_at_its_setpoint_and_holds_its_channels(pid_with_a_device, monkeypatch,
                                                                                    qtbot):
    _dashboard, pid = pid_with_a_device
    manager = pid.modules_manager
    use_model(pid, monkeypatch, StageModel)
    assert manager.selected_actuators_name == ['stage/x'] and manager.selected_detectors_name == ['stage/power']

    run(pid)

    assert manager.owner_of('stage/x') == manager.owner_of('stage/power') == Owner.PID
    qtbot.waitUntil(lambda: Stage.position == pytest.approx(3., abs=0.05), timeout=20000)
    pid.get_action('run').trigger()  # stop
    assert manager.owner_of('stage/x') is None and manager.owner_of('stage/power') is None
    assert status(pid) == ''


@pytest.mark.parametrize('pid_with_a_device', [SlowStage], indirect=True)
def test_an_actuator_slower_than_the_loop_is_not_sent_far_past_the_setpoint(pid_with_a_device, monkeypatch, qtbot):
    """Each output starts from where x is, not from the previous target, which would run ahead of x"""
    _dashboard, pid = pid_with_a_device
    use_model(pid, monkeypatch, StageModel)

    run(pid)

    qtbot.waitUntil(lambda: SlowStage.position == pytest.approx(3., abs=0.05), timeout=20000)
    qtbot.wait(500)
    assert running(pid)
    assert SlowStage.position == pytest.approx(3., abs=0.05)
    assert SlowStage.furthest < 3.1


def test_a_control_driven_by_another_owner_refuses_the_start(pid_with_a_device, monkeypatch, qtbot):
    _dashboard, pid = pid_with_a_device
    manager = pid.modules_manager
    use_model(pid, monkeypatch, StageModel)
    claim = manager.claim(['stage/x'], 'Ramping')

    run(pid)

    qtbot.wait(300)
    assert not running(pid)
    assert 'Ramping' in status(pid)
    assert Stage.position == 1.
    assert manager.owner_of('stage/power') is None
    claim.release()


def test_a_takeover_stops_the_loop(pid_with_a_device, monkeypatch, qtbot):
    _dashboard, pid = pid_with_a_device
    manager = pid.modules_manager
    use_model(pid, monkeypatch, StageModel)
    run(pid)
    qtbot.waitUntil(lambda: Stage.position > 1.2, timeout=10000)

    claim = manager.claim(['stage/x'], Owner.USER, force=True)

    qtbot.waitUntil(lambda: not running(pid), timeout=5000)
    assert 'taken over by user' in status(pid)
    assert manager.owner_of('stage/power') is None
    claim.release()


def test_a_failed_reading_stops_the_loop(pid_with_a_device, monkeypatch, qtbot):
    _dashboard, pid = pid_with_a_device
    use_model(pid, monkeypatch, StageModel)
    run(pid)
    qtbot.waitUntil(lambda: Stage.position > 1.2, timeout=10000)

    Stage.failing = True

    qtbot.waitUntil(lambda: not running(pid), timeout=10000)
    assert 'no data from' in status(pid) and 'stage/power' in status(pid)
    assert pid.modules_manager.owner_of('stage/x') is None


def test_legacy_modules_are_driven_as_before(pid_with_a_device, monkeypatch, qtbot):
    """A legacy DAQ_Move / DAQ_Viewer (the mock plugins) are moved and read through the same interface"""
    dashboard, pid = pid_with_a_device
    creator = dashboard.module_creator
    mover = creator.create_actuator('mover', 'Mock', None)
    creator.set_actuator_type(mover, 'Mock')
    creator.add_actuator(mover)
    mover.init_hardware_ui(True)
    viewer = dashboard.add_det('camera', DAQTypesEnum.DAQ0D, 'Mock')
    viewer.init_hardware_ui(True)
    qtbot.waitUntil(lambda: mover.initialized_state and viewer.initialized_state, timeout=10000)
    dashboard.modules_manager.add_modules([mover, viewer])
    use_model(pid, monkeypatch, LegacyModel)
    commands = []
    mover.command_hardware.connect(lambda command: commands.append(command.command))

    run(pid)

    qtbot.waitUntil(lambda: commands.count(ControlToHardwareMove.MOVE_REL) >= 3, timeout=10000)  # one per step
    assert running(pid)
    pid.get_action('run').trigger()
    pid.set_action_checked('ini_pid', False)
    pid.ini_PID()
    dashboard.remove_modules([mover, viewer])


def test_a_pause_keeps_the_channels_and_reading_moving_nothing(pid_with_a_device, monkeypatch, qtbot):
    _dashboard, pid = pid_with_a_device
    manager = pid.modules_manager
    use_model(pid, monkeypatch, StageModel)
    run(pid)
    qtbot.waitUntil(lambda: Stage.position > 1.2, timeout=10000)

    pid.set_action_checked('pause', True)
    pid.pause_PID()
    qtbot.wait(200)  # a move in flight lands
    paused_at = Stage.position
    readings = []
    stop_listening = manager.listen('stage/power', readings.append)
    qtbot.wait(300)
    stop_listening()

    assert Stage.position == paused_at
    assert manager.owner_of('stage/x') == manager.owner_of('stage/power') == Owner.PID
    assert len(readings) >= 3  # still reading, every sample time (20 ms)
    assert running(pid)
