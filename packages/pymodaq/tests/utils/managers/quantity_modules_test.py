"""A device's quantities as modules of the ModulesManager: listed, grabbed (one read per device), moved (done = settled)"""
from __future__ import annotations

import numpy as np
import pytest

from pymodaq.utils.data import DataActuator, DataToExport
from pymodaq.utils.managers.modules.channel_hub import ChannelHub
from pymodaq.utils.managers.modules.modules_manager import ModulesManager
from pymodaq.utils.managers.modules.quantity_modules import (
    QuantityActuator, QuantityDetector, quantity_modules, scalar_of)


@pytest.fixture
def modules(device):
    modules = {module.title: module for module in quantity_modules(device, 'stage')}
    yield modules
    for module in modules.values():
        module.dispose()


@pytest.fixture
def manager(modules):
    return ModulesManager(actuators=[m for m in modules.values() if isinstance(m, QuantityActuator)],
                          detectors=[m for m in modules.values() if isinstance(m, QuantityDetector)],
                          hub=ChannelHub())


def test_every_quantity_is_a_module(modules):
    assert {title: type(module) for title, module in modules.items()} == {
        'stage/mode': QuantityActuator, 'stage/x': QuantityActuator,  # discrete ones too, moved by index
        'stage/x_readback': QuantityDetector, 'stage/power': QuantityDetector, 'stage/temperature': QuantityDetector}
    x = modules['stage/x']
    assert x.units == 'mm' and x.initialized_state and x.ui is None and not x.master
    assert x.values is None and modules['stage/mode'].values == ['slow', 'fast', 'turbo']
    assert not hasattr(x, 'settings') and not hasattr(x, 'command_hardware')  # what an extension must migrate


def test_the_manager_lists_them_by_title(manager):
    manager.add_modules([])  # a no-op: they are sorted between actuators and detectors at construction
    assert manager.actuators_name == ['stage/mode', 'stage/x']
    assert set(manager.detectors_name) == {'stage/x_readback', 'stage/power', 'stage/temperature'}
    assert manager.get_mod_from_name('stage/power').title == 'stage/power'


def test_a_grab_reads_a_device_once_and_names_its_data(manager, device_reads, qtbot):
    manager.selected_detectors_name = ['stage/power', 'stage/temperature']
    received = []
    manager.grab_data_with_callback(callback=received.append)
    qtbot.waitUntil(lambda: bool(received), timeout=3000)
    [dte] = received
    assert sorted(dwa.get_full_name() for dwa in dte) == ['stage/power', 'stage/temperature']
    power = dte.get_data_from_full_name('stage/power')
    assert power.origin == 'stage' and power.name == 'power' and power.units == 'W' and power.value() == 2.5
    assert device_reads == [['power', 'temperature']]  # one read() for the device's two detectors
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


def test_a_refused_move_fails_the_move(manager, device, qtbot):
    manager.selected_actuators_name = ['stage/x']
    failed = []
    manager.move_failed_signal.connect(lambda title, message: failed.append((title, message)))
    manager.connect_actuators()
    with device.claim(['x'], 'Ramping'):
        manager.move_actuators(DataToExport('moves', data=[DataActuator('stage/x', data=1.)]), polling=False)
    assert failed and failed[0][0] == 'stage/x' and 'Ramping' in failed[0][1]
    manager.connect_actuators(False)


def test_removing_them(manager, modules):
    manager.selected_detectors_name = ['stage/power']
    manager.remove_modules([modules['stage/power'], modules['stage/x']])
    assert manager.actuators_name == ['stage/mode'] and manager.selected_detectors_name == []
    assert 'stage/power' not in manager.detectors_name


@pytest.mark.parametrize('reading, value', [(np.array([1.5, 2.]), 1.5), (3, 3.), ('slow', None)])
def test_scalar_of(reading, value):
    assert scalar_of(reading) == value


def test_a_discrete_control_moves_by_index(modules, device_writes, qtbot):
    mode = modules['stage/mode']
    with qtbot.waitSignal(mode.move_done_signal, timeout=3000) as done:
        mode.move_abs(2)
    assert device_writes[-1] == ('mode', 'turbo') and done.args[0].value() == 2
    with qtbot.waitSignal(mode.move_done_signal, timeout=3000) as done:
        mode.move_rel(-1)
    assert device_writes[-1] == ('mode', 'fast') and done.args[0].value() == 1
    with pytest.raises(ValueError, match='0 to 2'):
        mode.move_abs(3)



def test_the_module_of_a_quantity_gone_keeps_its_title(device):
    """A setting no longer used as a quantity: its module still answers its title, as the selections (an extension's
    modules manager) look it up while they drop it"""
    device.add_setting_quantity('speed')
    [speed] = [module for module in quantity_modules(device, 'stage') if module.name == 'speed']
    manager = ModulesManager(actuators=[speed], hub=ChannelHub())
    manager.selected_actuators_name = ['stage/speed']
    device.remove_setting_quantity('speed')
    assert speed.title == 'stage/speed'
    assert manager.actuators == [speed]
    speed.dispose()
