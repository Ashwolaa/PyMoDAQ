"""A device's quantities as modules of the ModulesManager: listed, grabbed (one read per device), moved (done = settled)"""
from __future__ import annotations

import numpy as np
import pytest

from pymodaq.control_modules.hardware.capabilities import control, measurement
from pymodaq.control_modules.hardware.hardware_registry import HardwareKey, HardwareRegistry
from pymodaq.utils.data import DataActuator, DataToExport
from pymodaq.utils.managers.instruments.model import DeviceInstrument
from pymodaq.utils.managers.modules.modules_manager import ModulesManager
from pymodaq.utils.managers.modules.quantity_modules import (
    QuantityActuator, QuantityDetector, quantity_modules, scalar_of)


class _Reading:
    def __init__(self, values: dict):
        self._values = values

    def get_data_from_name(self, name):
        return np.array([self._values[name]])


class Stage:
    params: list = []
    reads: list = []  # the names of each read() call, to see the batching
    mode = control(values=['slow', 'fast'])  # discrete: not a module
    x = control(units='mm', lo=0, hi=10, readback=True, epsilon=0.01)
    power = measurement(units='W')
    temperature = measurement(units='K')

    def open(self, settings):
        self._x = 0.

    def close(self):
        pass

    def read(self, names=None, fresh=True):
        Stage.reads.append(sorted(names))
        values = {'x': self._x, 'x_readback': self._x, 'power': 2.5, 'temperature': 300., 'mode': 'slow'}
        return _Reading({name: values[name] for name in names})

    def write(self, name, value):
        if name == 'x':
            self._x = value


@pytest.fixture
def registry():
    registry = HardwareRegistry()
    yield registry
    registry.close_all()


@pytest.fixture
def stage(registry, qtbot):
    controller = registry.attach(HardwareKey(hardware_class=Stage, controller_id=0), Stage)
    DeviceInstrument(controller, 'stage').initialize(True)
    qtbot.waitUntil(lambda: controller.connected, timeout=3000)
    Stage.reads = []
    return controller


@pytest.fixture
def modules(stage):
    modules = {module.title: module for module in quantity_modules(stage, 'stage')}
    yield modules
    for module in modules.values():
        module.dispose()


@pytest.fixture
def manager(modules):
    return ModulesManager(actuators=[m for m in modules.values() if isinstance(m, QuantityActuator)],
                          detectors=[m for m in modules.values() if isinstance(m, QuantityDetector)])


def test_the_continuous_quantities_are_modules(modules):
    assert {title: type(module) for title, module in modules.items()} == {
        'stage/x': QuantityActuator,  # 'mode' is discrete: not a module
        'stage/x_readback': QuantityDetector, 'stage/power': QuantityDetector, 'stage/temperature': QuantityDetector}
    x = modules['stage/x']
    assert x.units == 'mm' and x.initialized_state and x.ui is None and not x.master
    assert not hasattr(x, 'settings') and not hasattr(x, 'command_hardware')  # what an extension must migrate


def test_the_manager_lists_them_by_title(manager):
    manager.add_modules([])  # a no-op: they are sorted between actuators and detectors at construction
    assert manager.actuators_name == ['stage/x']
    assert set(manager.detectors_name) == {'stage/x_readback', 'stage/power', 'stage/temperature'}
    assert manager.get_mod_from_name('stage/power').title == 'stage/power'


def test_a_grab_reads_a_device_once_and_names_its_data(manager, qtbot):
    manager.selected_detectors_name = ['stage/power', 'stage/temperature']
    received = []
    manager.grab_data_with_callback(callback=received.append)
    qtbot.waitUntil(lambda: bool(received), timeout=3000)
    [dte] = received
    assert sorted(dwa.get_full_name() for dwa in dte) == ['stage/power', 'stage/temperature']
    power = dte.get_data_from_full_name('stage/power')
    assert power.origin == 'stage' and power.name == 'power' and power.units == 'W' and power.value() == 2.5
    assert Stage.reads == [['power', 'temperature']]  # one read() for the device's two detectors
    assert manager.get_missing_detectors() == []


def test_a_move_is_done_once_settled(manager, modules, qtbot):
    manager.selected_actuators_name = ['stage/x']
    done = []
    manager.move_actuators_with_callback(DataToExport('moves', data=[DataActuator('stage/x', data=3.)]),
                                         callback=done.append)
    qtbot.waitUntil(lambda: bool(done), timeout=3000)
    [dte] = done
    [position] = dte
    assert position.get_full_name() == 'stage/x' and position.value() == pytest.approx(3.)
    assert manager.get_missing_actuators() == []
    assert manager.order_positions(dte)[0].get_full_name() == 'stage/x'
    assert modules['stage/x'].current_value.value() == pytest.approx(3.)


def test_a_relative_move_starts_from_the_current_value(manager, modules, qtbot):
    x = modules['stage/x']
    with qtbot.waitSignal(x.move_done_signal, timeout=3000):
        x.move_abs(2.)
    with qtbot.waitSignal(x.move_done_signal, timeout=3000) as blocker:
        x.move_rel(DataActuator('x', data=500., units='um'))  # converted to the control's units
    assert blocker.args[0].value() == pytest.approx(2.5)


def test_a_refused_move_fails_the_move(manager, stage, qtbot):
    manager.selected_actuators_name = ['stage/x']
    failed = []
    manager.move_failed_signal.connect(lambda title, message: failed.append((title, message)))
    manager.connect_actuators()
    with stage.claim(['x'], 'Ramping'):
        manager.move_actuators(DataToExport('moves', data=[DataActuator('stage/x', data=1.)]), polling=False)
    assert failed and failed[0][0] == 'stage/x' and 'Ramping' in failed[0][1]
    manager.connect_actuators(False)


def test_removing_them(manager, modules):
    manager.selected_detectors_name = ['stage/power']
    manager.remove_modules([modules['stage/power'], modules['stage/x']])
    assert manager.actuators_name == [] and manager.selected_detectors_name == []
    assert 'stage/power' not in manager.detectors_name


@pytest.mark.parametrize('reading, value', [(np.array([1.5, 2.]), 1.5), (3, 3.), ('slow', None)])
def test_scalar_of(reading, value):
    assert scalar_of(reading) == value
