"""DataDevice: a device's Controller read and written in PyMoDAQ data (units, discrete indices, done once settled)"""
from __future__ import annotations

import numpy as np
import pytest

from pymodaq.control_modules.devices import controller as controller_module
from pymodaq.control_modules.devices.capabilities import control, measurement
from pymodaq.control_modules.devices.data_device import DISCRETE_VALUES, DataDevice
from pymodaq.control_modules.devices.device_registry import DeviceKey, DeviceRegistry
from pymodaq.control_modules.devices.device import Device
from pymodaq.utils.data import DataActuator


class _Reading:
    def __init__(self, values: dict):
        self._values = values

    def get_data_from_name(self, name):
        return np.array([self._values[name]])


class Filtered(Device):
    params: list = []
    filter = control(values=['open', 'red', 'blue'])
    x = control(units='mm', lo=0, hi=10, readback=True, epsilon=0.01)
    power = measurement(units='W')
    label = measurement()  # not a number
    writes: list = []

    def open(self, settings):
        self._x = 0.
        self._filter = 'open'

    def close(self):
        pass

    def read(self, names=None, fresh=True):
        values = {'x': self._x, 'x_readback': self._x, 'power': 2.5, 'filter': self._filter, 'label': 'abc'}
        return _Reading({name: values[name] for name in names})

    def write(self, name, value):
        Filtered.writes.append((name, value))
        if name == 'x':
            self._x = value
        elif name == 'filter':
            self._filter = value


@pytest.fixture(autouse=True)
def fast_settle(monkeypatch):
    monkeypatch.setattr(controller_module, 'SETTLE_POLL_MS', 10)
    monkeypatch.setattr(controller_module, 'SETTLE_TIMEOUT_S', 2.0)


@pytest.fixture
def device(qtbot):
    registry = DeviceRegistry()
    ctrl = registry.attach(DeviceKey(hardware_class=Filtered, controller_id=70), Filtered)
    ctrl.thread.ini_hardware()
    qtbot.waitUntil(lambda: ctrl.connected, timeout=3000)
    Filtered.writes = []
    device = DataDevice(ctrl, 'wheel')
    yield device
    device.dispose()
    registry.close_all()


class Moving(Filtered):
    """x only gets anywhere when the test sets *at*"""
    x = control(units='mm', lo=0, hi=10, readback=True, epsilon=0.01, stop=lambda plugin: None)
    at = 0.

    def read(self, names=None, fresh=True):
        return _Reading({name: Moving.at for name in names})


@pytest.fixture
def moving(qtbot):
    registry = DeviceRegistry()
    ctrl = registry.attach(DeviceKey(hardware_class=Moving, controller_id=72), Moving)
    ctrl.thread.ini_hardware()
    qtbot.waitUntil(lambda: ctrl.connected, timeout=3000)
    Moving.at, Filtered.writes = 0., []
    device = DataDevice(ctrl, 'stage')
    yield device
    device.dispose()
    registry.close_all()


def write(device, qtbot, name, value, **kwargs):
    done, failed = [], []
    device.write(name, value, done.append, failed.append, **kwargs)
    qtbot.waitUntil(lambda: bool(done or failed), timeout=3000)
    return done, failed


class TestWrite:
    def test_a_write_is_done_once_settled_with_its_position(self, device, qtbot):
        [position], failed = write(device, qtbot, 'x', DataActuator('x', data=3.))
        assert not failed
        assert position.name == 'x' and position.origin == 'wheel' and position.units == 'mm'
        assert position.value() == pytest.approx(3.)

    def test_data_in_other_units_is_converted(self, device, qtbot):
        write(device, qtbot, 'x', DataActuator('x', data=2500., units='um'))
        assert Filtered.writes == [('x', pytest.approx(2.5))]

    def test_a_relative_write_starts_where_the_last_one_settled(self, device, qtbot):
        write(device, qtbot, 'x', 2.)
        [position], _ = write(device, qtbot, 'x', DataActuator('x', data=500., units='um'), relative=True)
        assert position.value() == pytest.approx(2.5)

    def test_a_relative_write_starts_from_the_control_s_last_reading_with_its_readback_unread(self, device, qtbot):
        answers = []
        device.read_step(['x'], lambda data, failed: answers.append(data))
        qtbot.waitUntil(lambda: bool(answers), timeout=3000)
        [position], _ = write(device, qtbot, 'x', 1., relative=True)
        assert position.value() == pytest.approx(answers[0]['x'].value() + 1.)

    def test_a_relative_write_of_a_setting_quantity_starts_from_its_last_reading(self, qtbot):
        """A settings entry the user made a control has no property on the Controller: it is found by name"""
        class Tuned(Filtered):
            params = [{'name': 'gain', 'type': 'float', 'value': 2.0, 'limits': [0, 10]}]

        registry = DeviceRegistry()
        ctrl = registry.attach(DeviceKey(hardware_class=Tuned, controller_id=71), Tuned)
        ctrl.thread.ini_hardware()
        qtbot.waitUntil(lambda: ctrl.connected, timeout=3000)
        ctrl.add_setting_quantity('gain')
        device = DataDevice(ctrl, 'tuned')
        try:
            answers = []
            device.read_step(['gain'], lambda data, failed: answers.append(data))
            qtbot.waitUntil(lambda: bool(answers), timeout=3000)
            [position], failed = write(device, qtbot, 'gain', 1., relative=True)
            assert not failed
            assert position.value() == pytest.approx(3.)
        finally:
            device.dispose()
            registry.close_all()

    def test_relative_writes_faster_than_the_moves_add_up(self, moving, qtbot):
        """A PID's: each starts from the previous target, not from a position read before them all"""
        write(moving, qtbot, 'x', 0.)  # settled there, its readback read
        for expected in (1., 2., 3.):
            with qtbot.waitSignal(moving.controller.written, timeout=3000):
                moving.write('x', 1., lambda _: None, lambda _: None, relative=True)
            assert Filtered.writes[-1] == ('x', pytest.approx(expected))

    def test_a_relative_write_can_start_from_the_measured_position(self, moving, qtbot):
        """A PID's: its target stays one step ahead of a slow axis, whatever the steps before asked for"""
        write(moving, qtbot, 'x', 0.)
        for at in (0., .5, 1.):
            Moving.at = at
            done = []
            moving.read_step(['x_readback'], lambda *answer: done.append(answer))
            qtbot.waitUntil(lambda: bool(done), timeout=3000)
            with qtbot.waitSignal(moving.controller.written, timeout=3000):
                moving.write('x', 3., lambda _: None, lambda _: None, relative=True, from_reading=True)
            assert Filtered.writes[-1] == ('x', pytest.approx(at + 3.))

    def test_a_control_without_a_readback_starts_from_its_target_even_from_reading(self, device, qtbot):
        write(device, qtbot, 'filter', 0)
        write(device, qtbot, 'filter', 1, relative=True, from_reading=True)
        assert Filtered.writes[-1] == ('filter', 'red')

    def test_a_relative_write_after_a_stop_starts_where_the_control_stopped(self, moving, qtbot):
        write(moving, qtbot, 'x', 0.)
        controller = moving.controller
        with qtbot.waitSignal(controller.written, timeout=3000):
            controller.write('x', 8.)
        Moving.at = 5.
        qtbot.waitUntil(lambda: controller.last_value('x_readback') == pytest.approx(5.), timeout=3000)
        with qtbot.waitSignal(controller.action_done, timeout=3000):
            controller.run_action('x', 'stop')
        with qtbot.waitSignal(controller.written, timeout=3000):
            moving.write('x', 1., lambda _: None, lambda _: None, relative=True)
        assert Filtered.writes[-1] == ('x', pytest.approx(6.))

    def test_a_relative_write_after_a_move_that_never_settled_starts_where_it_got_to(self, moving, qtbot):
        write(moving, qtbot, 'x', 0.)
        moving.controller.set_timeout('x', 0.2)
        _, failed = write(moving, qtbot, 'x', 8.)  # x stays at 0
        assert failed
        with qtbot.waitSignal(moving.controller.written, timeout=3000):
            moving.write('x', 1., lambda _: None, lambda _: None, relative=True)
        assert Filtered.writes[-1] == ('x', pytest.approx(1.))

    def test_a_relative_write_with_no_known_position_fails(self, device):
        failed = []
        device.write('x', 1., lambda _: None, failed.append, relative=True)
        assert failed == ['wheel/x: no current value to move from, read it first']
        assert Filtered.writes == []

    def test_a_discrete_control_is_written_by_index_its_label_to_the_device(self, device, qtbot):
        [position], _ = write(device, qtbot, 'filter', 2)
        assert Filtered.writes == [('filter', 'blue')]
        assert position.value() == 2 and position.extra_attributes and \
            getattr(position, DISCRETE_VALUES) == ['open', 'red', 'blue']

    def test_an_index_outside_the_values_fails_and_writes_nothing(self, device):
        failed = []
        device.write('filter', 3, lambda _: None, failed.append)
        assert failed and 'no value at index 3' in failed[0]
        assert Filtered.writes == []

    def test_a_refused_write_fails_instead_of_raising(self, device):
        device.controller.claim(['x'], 'Scan')
        failed = []
        device.write('x', 1., lambda _: None, failed.append, owner='PID')
        assert failed and 'driven by Scan' in failed[0]

    def test_a_newer_write_fails_the_pending_one(self, device, qtbot):
        first_failed = []
        device.write('x', 1., lambda _: None, first_failed.append)
        done, _ = write(device, qtbot, 'x', 4.)
        assert first_failed == ['superseded by a new write']
        assert done[0].value() == pytest.approx(4.)

    def test_dispose_fails_the_pending_writes(self, device):
        failed = []
        device.write('x', 1., lambda _: None, failed.append)
        device.dispose()
        assert failed == ['the device was removed']

    def test_write_value_raises_what_write_reports(self, device):
        with pytest.raises(ValueError, match='no value at index 5'):
            device.write_value('filter', 5)


class TestRead:
    def test_a_step_read_answers_with_data(self, device, qtbot):
        answers = []
        device.read_step(['power', 'filter', 'label'], lambda data, failed: answers.append((data, failed)))
        qtbot.waitUntil(lambda: bool(answers), timeout=3000)
        [(data, failed)] = answers
        power = data['power']
        assert power.name == 'power' and power.origin == 'wheel' and power.units == 'W' and power.value() == 2.5
        assert data['filter'].value() == 0 and getattr(data['filter'], DISCRETE_VALUES) == ['open', 'red', 'blue']
        assert failed == {'label': 'not a number'}

    def test_a_refused_read_fails_every_name(self, device):
        answers = []
        device.read_step(['nothing'], lambda data, failed: answers.append((data, failed)))
        assert answers and answers[0][0] == {} and list(answers[0][1]) == ['nothing']

    def test_quantities_and_labels(self, device):
        assert device.quantity('x').units == 'mm'
        assert device.labels('filter') == ['open', 'red', 'blue'] and device.labels('x') is None
        with pytest.raises(ValueError, match='declares no quantity y'):
            device.quantity('y')
