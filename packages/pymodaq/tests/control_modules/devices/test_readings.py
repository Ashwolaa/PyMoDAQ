"""The Controller's readings: every reading - a poll's, a one-shot read's, a step's - is the quantity's last value,
goes out as ``new_reading`` and reaches its listeners, whoever triggered it."""
from __future__ import annotations

import threading

import numpy as np
import pytest

from pymodaq.control_modules.devices.capabilities import control, measurement
from pymodaq.control_modules.devices.device_registry import DeviceKey, DeviceRegistry
from pymodaq.control_modules.devices.device import Device
from pymodaq.utils.data import DataRaw, DataToExport


class Probe(Device):
    params = [{'title': 'Exposure:', 'name': 'exposure', 'type': 'float', 'value': 10.0, 'limits': [1, 1000]}]
    temperature = measurement(units='K')
    gain = control(lo=0, hi=10)

    def open(self, settings):
        self.gain = 0.

    def close(self):
        pass

    def read(self, names):
        values = {'temperature': np.array([2.5]), 'gain': np.array([self.gain])}
        return {name: values[name] for name in names}

    def write(self, name, value):
        pass


@pytest.fixture
def ctrl(qtbot):
    registry = DeviceRegistry()
    ctrl = registry.attach(DeviceKey(hardware_class=Probe, controller_id=0), Probe)
    ctrl.thread.ini_hardware()
    qtbot.waitUntil(lambda: ctrl.connected, timeout=3000)
    yield ctrl
    registry.close_all()


def readings_of(ctrl, name='temperature'):
    """What goes out for *name*: through ``new_reading`` and through a listener"""
    signalled, listened = [], []
    ctrl.new_reading.connect(lambda reading_of, data, _time: signalled.append(data) if reading_of == name else None)
    ctrl.listen(name, lambda data, _time: listened.append(data), policy='all')
    return signalled, listened


class TestEveryReadingGoesOut:

    def test_a_poll_reading(self, ctrl, qtbot):
        signalled, listened = readings_of(ctrl)
        ctrl.poll('temperature', 20)
        qtbot.waitUntil(lambda: bool(signalled) and bool(listened), timeout=3000)
        assert ctrl.last_value('temperature') == pytest.approx(2.5)

    def test_a_one_shot_read(self, ctrl, qtbot):
        signalled, listened = readings_of(ctrl)
        answers = []
        ctrl.read('temperature', answers.append)
        qtbot.waitUntil(lambda: bool(answers), timeout=3000)
        assert len(signalled) == len(listened) == 1
        assert ctrl.last_value('temperature') == pytest.approx(2.5)

    def test_a_step_read(self, ctrl, qtbot):
        signalled, listened = readings_of(ctrl)
        done = []
        ctrl.read_step(['temperature'], lambda readings, missing: done.append(readings))
        qtbot.waitUntil(lambda: bool(done), timeout=3000)
        assert len(signalled) == len(listened) == 1
        assert ctrl.last_value('temperature') == pytest.approx(2.5)

    def test_a_blocking_read_answers_its_caller_only(self, ctrl, qtbot):
        """Its answer arrives on the device thread: nothing of the Controller's own changes there"""
        signalled, listened = readings_of(ctrl)
        result = {}
        script = threading.Thread(target=lambda: result.update(value=ctrl.read_blocking('temperature', timeout=3)))
        script.start()  # a script's thread: the test's own is the device thread here (ini_hardware called directly)
        qtbot.waitUntil(lambda: not script.is_alive(), timeout=5000)
        qtbot.wait(50)  # anything queued to the Controller would have arrived
        assert result['value'] == pytest.approx(2.5)
        assert signalled == listened == []
        assert ctrl.last_value('temperature') is None


class TestLastValue:

    def test_it_is_none_until_known(self, ctrl):
        assert ctrl.last_value('temperature') is None

    def test_a_confirmed_write_is_the_last_value(self, ctrl, qtbot):
        with qtbot.waitSignal(ctrl.written, timeout=3000):
            ctrl.write('gain', 3.)
        assert ctrl.last_value('gain') == 3.

    def test_the_property_is_the_last_value(self, ctrl, qtbot):
        with qtbot.waitSignal(ctrl.written, timeout=3000):
            ctrl.gain = 4.
        assert ctrl.gain == ctrl.last_value('gain') == 4.

    def test_a_setting_quantity_has_one_too(self, ctrl, qtbot):
        ctrl.add_setting_quantity('exposure')
        with qtbot.waitSignal(ctrl.written, timeout=3000):
            ctrl.write('exposure', 20.)
        assert ctrl.last_value('exposure') == 20.

    def test_an_unknown_name_raises(self, ctrl):
        with pytest.raises(ValueError, match='no quantity'):
            ctrl.last_value('pressure')

    def test_a_removed_setting_quantity_is_unknown(self, ctrl):
        ctrl.add_setting_quantity('exposure')
        ctrl.remove_setting_quantity('exposure')
        with pytest.raises(ValueError, match='no quantity'):
            ctrl.last_value('exposure')

    def test_it_is_open_while_another_owner_drives_the_quantity(self, ctrl, qtbot):
        with qtbot.waitSignal(ctrl.written, timeout=3000):
            ctrl.write('gain', 5.)
        with ctrl.claim(['gain'], 'scan'):
            assert ctrl.last_value('gain') == 5.


def attach(qtbot, device_class):
    registry = DeviceRegistry()
    ctrl = registry.attach(DeviceKey(hardware_class=device_class, controller_id=1), device_class)
    ctrl.thread.ini_hardware()
    qtbot.waitUntil(lambda: ctrl.connected, timeout=3000)
    return registry, ctrl


def step(ctrl, qtbot, names):
    done, failures = [], []
    ctrl.read_failed.connect(lambda name, message: failures.append((name, message)))
    ctrl.read_step(names, lambda readings, missing: done.append((readings, missing)))
    qtbot.waitUntil(lambda: bool(done), timeout=3000)
    return done[0][0], done[0][1], failures


class TestWhatReadAnswers:
    """``read(names)`` answers with a dict ``{name: reading}``, or anything with ``get_data_from_name`` (a DataToExport)"""

    def test_a_dict(self, ctrl, qtbot):
        readings, missing, _ = step(ctrl, qtbot, ['temperature', 'gain'])
        assert readings['temperature'] == pytest.approx(2.5) and missing == []

    def test_a_data_to_export(self, qtbot):
        class Exporting(Probe):
            def read(self, names):
                return DataToExport('probe', data=[DataRaw(name, data=[np.array([2.5])])
                                                   for name in names])

        registry, ctrl = attach(qtbot, Exporting)
        try:
            readings, missing, _ = step(ctrl, qtbot, ['temperature'])
            assert readings['temperature'].value() == pytest.approx(2.5) and missing == []
        finally:
            registry.close_all()

    @pytest.mark.parametrize('answer', [dict, DataToExport])
    def test_a_name_missing_from_the_answer_fails_that_quantity_only(self, qtbot, answer):
        class Forgetful(Probe):
            def read(self, names):
                if answer is dict:
                    return {'temperature': np.array([2.5])}
                return DataToExport('probe', data=[DataRaw('temperature', data=[np.array([2.5])])])

        registry, ctrl = attach(qtbot, Forgetful)
        try:
            readings, missing, failures = step(ctrl, qtbot, ['temperature', 'gain'])
            assert list(readings) == ['temperature'] and missing == ['gain']
            assert failures == [('gain', "read() gave no reading for 'gain'")]
        finally:
            registry.close_all()

    def test_a_read_still_taking_fresh_works(self, qtbot):
        class Older(Probe):
            def read(self, names=None, fresh=True):
                return super().read(names)

        registry, ctrl = attach(qtbot, Older)
        try:
            readings, _, _ = step(ctrl, qtbot, ['temperature'])
            assert readings['temperature'] == pytest.approx(2.5)
        finally:
            registry.close_all()
