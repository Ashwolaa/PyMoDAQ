"""The optimizers drive a Dashboard's device quantities as they drive legacy modules (D2, design §7): a run moves
its actuators and reads its detectors as the Optimizer, claiming them while it runs: another owner refuses the start,
a takeover or a failed step pauses it"""
from __future__ import annotations

import numpy as np
import pytest

from pymodaq.control_modules.daq_viewer import DAQTypesEnum
from pymodaq.control_modules.devices import discovery
from pymodaq.control_modules.devices.capabilities import control, measurement
from pymodaq.control_modules.devices.controller import Owner
from pymodaq.control_modules.devices.device import Device
from pymodaq.extensions.bayesian.bayesian_optimization import BayesianOptimization
from pymodaq.extensions.optimizers_base import optimizer as optimizer_module
from pymodaq.extensions.optimizers_base.optimizer import OptimizerAction
from pymodaq.utils.managers.experiment.devices import DeviceInfo
from pymodaq.utils.plugin_testing import loaded_extension


class _Reading:
    def __init__(self, values: dict):
        self._values = values

    def get_data_from_name(self, name):
        return np.array([self._values[name]])


class Stage(Device):
    """power peaks at x = 6; every write is kept; a read fails once *failing* is set"""
    params: list = []
    x = control(units='mm', lo=0, hi=10, readback=True, epsilon=0.01)
    power = measurement(units='W')
    writes: list = []
    failing = False

    def open(self, settings):
        self._x = 2.

    def close(self):
        pass

    def read(self, names=None, fresh=True):
        if Stage.failing and 'power' in names:
            raise RuntimeError('the power meter is unplugged')
        values = {'x': self._x, 'x_readback': self._x, 'power': -(self._x - 6) ** 2}
        return _Reading({name: values[name] for name in names})

    def write(self, name, value):
        Stage.writes.append(value)
        self._x = value


@pytest.fixture
def optimizer_with_a_device(monkeypatch, qtbot):
    Stage.writes = []
    Stage.failing = False
    monkeypatch.setattr(discovery, 'load_device_class', lambda name: {'opt_stage': Stage}[name])
    monkeypatch.setattr(optimizer_module, 'messagebox', lambda **kwargs: None)
    with loaded_extension(BayesianOptimization) as (dashboard, optimizer):
        [stage] = dashboard.load_devices([DeviceInfo(title='stage', device='opt_stage', controller_id=71,
                                                     do_init=True)])
        qtbot.waitUntil(lambda: stage.initialized, timeout=5000)
        yield dashboard, optimizer
        stop(optimizer, qtbot)
        dashboard.remove_devices()


def prepare(optimizer, actuators: list[str], detectors: list[str], niter: int = 6):
    """Select the modules, initialize the default model on them, its fitness and the runner"""
    optimizer.modules_manager.selected_actuators_name = actuators
    optimizer.modules_manager.selected_detectors_name = detectors
    optimizer.set_model()  # the default model takes the selected modules when it is made
    optimizer.ini_model()
    optimizer.model_class.optimize_from()  # probes the detectors: their 0D data, all chosen as fitness
    for bounds in optimizer.settings.child('main_settings', 'bounds').children():
        bounds.child('min').setValue(0.)
        bounds.child('max').setValue(10.)
    optimizer.settings.child('main_settings', 'stopping', 'niter').setValue(niter)
    optimizer.set_action_checked(OptimizerAction.INI_RUNNER, True)
    optimizer.ini_optimization_runner()


def run(optimizer):
    optimizer.set_action_checked(OptimizerAction.RUN, True)
    optimizer.run_optimization()


def running(optimizer) -> bool:
    return optimizer.is_action_checked(OptimizerAction.RUN)


def status(optimizer) -> str:
    return optimizer._status_message_label.text()


def stop(optimizer, qtbot):
    if running(optimizer):
        optimizer.get_action(OptimizerAction.RUN).trigger()
    if optimizer.is_action_checked(OptimizerAction.INI_RUNNER):
        qtbot.wait(300)  # the step in progress ends
        optimizer.set_action_checked(OptimizerAction.INI_RUNNER, False)
        optimizer.ini_optimization_runner()


def test_an_optimization_drives_a_device_and_holds_its_channels_while_it_runs(optimizer_with_a_device, qtbot):
    _dashboard, optimizer = optimizer_with_a_device
    manager = optimizer.modules_manager
    prepare(optimizer, ['stage/x'], ['stage/power'])
    assert manager.get_probed_data_full_names() == ['stage/power']

    run(optimizer)

    assert manager.owner_of('stage/x') == manager.owner_of('stage/power') == Owner.OPTIMIZER
    qtbot.waitUntil(lambda: not running(optimizer), timeout=30000)  # converged after niter: paused
    assert len(Stage.writes) >= 6
    assert status(optimizer) == 'Optimization Done'
    assert manager.owner_of('stage/x') is None and manager.owner_of('stage/power') is None
    best = float(optimizer.algorithm.best_individual['stage/x'])
    qtbot.waitUntil(lambda: Stage.writes[-1] == pytest.approx(best), timeout=5000)  # then goes to the best


def test_a_control_driven_by_another_owner_refuses_the_start(optimizer_with_a_device, qtbot):
    _dashboard, optimizer = optimizer_with_a_device
    manager = optimizer.modules_manager
    prepare(optimizer, ['stage/x'], ['stage/power'])
    claim = manager.claim(['stage/x'], 'Ramping')

    run(optimizer)

    qtbot.wait(300)
    assert not running(optimizer)
    assert 'Ramping' in status(optimizer)
    assert Stage.writes == []
    assert manager.owner_of('stage/power') is None  # nothing kept from the refused start
    claim.release()


def test_a_takeover_pauses_the_run(optimizer_with_a_device, qtbot):
    _dashboard, optimizer = optimizer_with_a_device
    manager = optimizer.modules_manager
    prepare(optimizer, ['stage/x'], ['stage/power'], niter=500)
    run(optimizer)
    qtbot.waitUntil(lambda: len(Stage.writes) >= 2, timeout=10000)

    claim = manager.claim(['stage/x'], Owner.USER, force=True)

    qtbot.waitUntil(lambda: not running(optimizer), timeout=5000)
    assert 'taken over by user' in status(optimizer)
    assert manager.owner_of('stage/x') == Owner.USER
    assert manager.owner_of('stage/power') is None
    claim.release()


def test_a_failed_reading_pauses_the_run(optimizer_with_a_device, qtbot):
    _dashboard, optimizer = optimizer_with_a_device
    prepare(optimizer, ['stage/x'], ['stage/power'], niter=500)
    run(optimizer)
    qtbot.waitUntil(lambda: len(Stage.writes) >= 2, timeout=10000)

    Stage.failing = True

    qtbot.waitUntil(lambda: not running(optimizer), timeout=10000)
    assert 'no data from' in status(optimizer) and 'stage/power' in status(optimizer)
    assert optimizer.modules_manager.owner_of('stage/x') is None


def test_legacy_modules_are_optimized_as_before(optimizer_with_a_device, qtbot):
    """A legacy DAQ_Move / DAQ_Viewer (the mock plugins) are moved and read through the same interface"""
    dashboard, optimizer = optimizer_with_a_device
    creator = dashboard.module_creator
    mover = creator.create_actuator('mover', 'Mock', None)
    creator.set_actuator_type(mover, 'Mock')
    creator.add_actuator(mover)
    mover.init_hardware_ui(True)
    viewer = dashboard.add_det('camera', DAQTypesEnum.DAQ0D, 'Mock')
    viewer.init_hardware_ui(True)
    qtbot.waitUntil(lambda: mover.initialized_state and viewer.initialized_state, timeout=10000)
    dashboard.modules_manager.add_modules([mover, viewer])
    prepare(optimizer, ['mover'], ['camera'], niter=4)
    assert optimizer.modules_manager.get_probed_data_full_names()

    run(optimizer)

    qtbot.waitUntil(lambda: not running(optimizer), timeout=60000)
    assert status(optimizer) == 'Optimization Done'
    assert optimizer.enl_index >= 4  # one live plot per step
    dashboard.remove_modules([mover, viewer])


def test_a_pause_keeps_the_channels_and_resume_goes_on(optimizer_with_a_device, qtbot):
    _dashboard, optimizer = optimizer_with_a_device
    manager = optimizer.modules_manager
    prepare(optimizer, ['stage/x'], ['stage/power'], niter=500)
    run(optimizer)
    qtbot.waitUntil(lambda: len(Stage.writes) >= 2, timeout=10000)

    optimizer.get_action(OptimizerAction.RUN).trigger()  # pause: the step in progress ends
    qtbot.wait(300)
    paused_at = len(Stage.writes)
    qtbot.wait(300)
    assert len(Stage.writes) == paused_at
    assert manager.owner_of('stage/x') == manager.owner_of('stage/power') == Owner.OPTIMIZER

    optimizer.get_action(OptimizerAction.RUN).trigger()  # resume
    qtbot.waitUntil(lambda: len(Stage.writes) >= paused_at + 2, timeout=10000)
    assert optimizer.enl_index >= paused_at  # one live plot per step, on from where it was
