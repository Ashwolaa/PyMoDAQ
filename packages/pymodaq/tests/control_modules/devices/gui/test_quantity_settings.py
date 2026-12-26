"""QuantitySettings: a row's gear, the same in both hosts. It sends one cleaned edit, ``edited(name, value)``;
``apply_quantity_settings`` puts such values on the Controller, without any widget."""
from __future__ import annotations

import logging

import numpy as np
import pytest

from pymodaq.control_modules.devices.capabilities import control, measurement
from pymodaq.control_modules.devices.device_registry import DeviceKey, DeviceRegistry
from pymodaq.control_modules.devices.gui.device_rows import QuantitySettings
from pymodaq.control_modules.devices.quantity_settings import apply_quantity_settings
from pymodaq.control_modules.devices.device import Device


class _Reading:
    def __init__(self, names):
        self._arrays = {name: np.array([1.0]) for name in names}

    def get_data_from_name(self, name):
        return self._arrays[name]


class Stage(Device):
    x = control(units='mm', lo=0, hi=10, readback=True, epsilon=0.5)
    gain = control(lo=0, hi=5)
    mode = control(values=['internal', 'external', 'burst'])
    power = measurement(units='W')

    def open(self, settings):
        pass

    def close(self):
        pass

    def read(self, names=None):
        return _Reading(names or ['power'])

    def write(self, name, value):
        pass


@pytest.fixture
def controller(qapp):
    registry = DeviceRegistry()
    yield registry.attach(DeviceKey(hardware_class=Stage, controller_id=0), Stage)
    registry.close_all()


def gear(controller, name, wait_time=100):
    return QuantitySettings(f'{name} settings', None, controller.capabilities.quantity(name), controller,
                            wait_time=wait_time)


def edits(settings) -> list:
    received = []
    settings.edited.connect(lambda name, value: received.append((name, value)))
    return received


class TestShown:

    def test_it_shows_the_controller_s_values_and_the_wait_time_given(self, controller):
        controller.set_timeout('x', 4.0)
        controller.set_epsilon('x', 0.2)
        controller.set_bounds('x', (1.0, 9.0))
        settings = gear(controller, 'x', wait_time=250)
        bounds = settings.tree.child('bounds')
        assert settings.entry('timeout').value() == 4.0 and settings.entry('epsilon').value() == 0.2
        assert settings.entry('wait_time').value() == 250
        assert bounds.child('on').value() and (bounds.child('lo').value(), bounds.child('hi').value()) == (1, 9)

    def test_a_control_has_bounds_a_measurement_none(self, controller):
        assert 'bounds' in gear(controller, 'gain').tree.names
        assert 'bounds' not in gear(controller, 'power').tree.names

    def test_a_discrete_control_has_a_tick_per_value(self, controller):
        allowed = gear(controller, 'mode').tree.child('bounds')
        assert [child.title() for child in allowed.children()] == ['internal', 'external', 'burst']


class TestEdited:

    def test_a_timeout_is_sent_and_its_default_typed_back_is_none(self, controller):
        settings = gear(controller, 'x')
        received = edits(settings)
        default = controller.default_timeout('x')
        settings.entry('timeout').setValue(default + 3)
        settings.entry('timeout').setValue(default)
        assert received == [('timeout', default + 3), ('timeout', None)]

    def test_an_epsilon_is_sent_and_its_declared_one_typed_back_is_none(self, controller):
        settings = gear(controller, 'x')
        received = edits(settings)
        settings.entry('epsilon').setValue(0.1)
        settings.entry('epsilon').setValue(0.5)
        assert received == [('epsilon', 0.1), ('epsilon', None)]

    def test_the_wait_time_is_sent(self, controller):
        settings = gear(controller, 'power')
        received = edits(settings)
        settings.entry('wait_time').setValue(50)
        assert received == [('wait_time', 50)]

    def test_bounds_are_sent_once_set(self, controller):
        settings = gear(controller, 'gain')
        received = edits(settings)
        bounds = settings.tree.child('bounds')
        bounds.child('lo').setValue(1.0)
        bounds.child('hi').setValue(4.0)
        bounds.child('on').setValue(True)
        bounds.child('on').setValue(False)
        assert received == [('bounds', (1.0, 4.0)), ('bounds', None)]  # Min and Max alone change nothing yet

    def test_min_above_max_is_not_sent(self, controller, caplog):
        settings = gear(controller, 'gain')
        bounds = settings.tree.child('bounds')
        bounds.child('on').setValue(True)
        received = edits(settings)
        with caplog.at_level(logging.WARNING):
            bounds.child('lo').setValue(4.5)
            bounds.child('hi').setValue(1.0)
        assert received == [('bounds', (4.5, 5.0))]
        assert 'Min is above Max' in caplog.text

    def test_allowed_values_are_sent_by_value_and_all_ticked_is_none(self, controller):
        settings = gear(controller, 'mode')
        received = edits(settings)
        allowed = settings.tree.child('bounds')
        allowed.child('value2').setValue(False)
        allowed.child('value2').setValue(True)
        assert received == [('bounds', ['internal', 'external']), ('bounds', None)]

    def test_values_shown_from_elsewhere_are_not_sent(self, controller):
        settings = gear(controller, 'x')
        received = edits(settings)
        settings.show_values({'timeout': 9.0, 'epsilon': 0.3, 'wait_time': 20, 'bounds': (2.0, 3.0)})
        bounds = settings.tree.child('bounds')
        assert received == []
        assert settings.entry('timeout').value() == 9.0 and settings.entry('epsilon').value() == 0.3
        assert settings.entry('wait_time').value() == 20
        assert bounds.child('on').value() and bounds.child('hi').value() == 3.0
        settings.show_values({'bounds': None})
        assert not bounds.child('on').value() and received == []


class TestApply:

    def test_it_puts_timeout_epsilon_and_bounds_on_the_controller(self, controller):
        apply_quantity_settings(controller, 'x', {'timeout': 4.0, 'epsilon': 0.2, 'bounds': (1.0, 9.0)})
        assert controller.timeout('x') == 4.0 and controller.epsilon('x') == 0.2
        assert controller.bounds('x') == (1.0, 9.0)

    def test_none_gives_the_defaults_back(self, controller):
        apply_quantity_settings(controller, 'x', {'timeout': 4.0, 'epsilon': 0.2, 'bounds': (1.0, 9.0)})
        apply_quantity_settings(controller, 'x', {'timeout': None, 'epsilon': None, 'bounds': None})
        assert controller.timeout('x') == controller.default_timeout('x')
        assert controller.epsilon('x') == controller.default_epsilon('x') and controller.bounds('x') is None

    def test_the_wait_time_is_not_the_controller_s(self, controller):
        apply_quantity_settings(controller, 'power', {'wait_time': 20})  # nothing to do, nothing raised

    def test_what_a_quantity_cannot_have_is_left_out(self, controller):
        apply_quantity_settings(controller, 'power', {'epsilon': None, 'bounds': None})
        apply_quantity_settings(controller, 'gain', {'epsilon': None})  # no readback: no epsilon

    def test_a_refused_value_is_a_warning_and_the_others_still_apply(self, controller, caplog):
        with caplog.at_level(logging.WARNING):
            apply_quantity_settings(controller, 'x', {'bounds': (9.0, 1.0), 'timeout': 4.0}, label='stage/x')
        assert controller.bounds('x') is None and controller.timeout('x') == 4.0
        assert 'stage/x keeps its bounds' in caplog.text
