"""What PyMoDAQ asks of a device class: derived from Device, its mandatory methods defined, its declarations sound"""
import logging

import pytest

from pymodaq.control_modules.devices.capabilities import Capabilities
from pymodaq.control_modules.devices.declaration_check import (
    check_device_class, declaration_problems, declaration_warnings)
from pymodaq.control_modules.devices.device_registry import DeviceKey, DeviceRegistry
from pymodaq.devices import STORED, Device, control, measurement


class Opened(Device):
    """The mandatory methods, for the devices below"""

    def open(self, settings):
        pass

    def close(self):
        pass


class Stage(Opened):
    params = [{'title': 'Gain:', 'name': 'gain', 'type': 'int', 'value': 1, 'limits': (0, 10)}]
    x = control(units='mm', lo=0, hi=10, set='move', readback=True)
    gain = control(setting='gain')
    trigger = control(values=['internal', 'external'], get=STORED)

    def move(self, value):
        pass

    def read(self, names):
        return {name: 1. for name in names}


def test_a_sound_device_passes():
    check_device_class(Stage)
    assert declaration_problems(Stage) == [] and declaration_warnings(Stage) == []


class TestReservedNames:
    @pytest.mark.parametrize('name', ['open', 'close', 'read', 'write', 'params', 'commit_settings', 'push_reading'])
    def test_a_quantity_named_as_a_part_of_the_plugin_is_refused_when_the_class_is_defined(self, name):
        with pytest.raises(ValueError, match=f'Bad: .*{name}.*reserved'):
            type('Bad', (Opened,), {name: measurement(units='V')})

    def test_a_reserved_name_from_a_class_that_is_no_device_is_refused_too(self):
        mixin = type('Mixin', (), {'params': measurement(units='V')})
        with pytest.raises(ValueError, match='params.*reserved'):
            type('Bad', (mixin, Opened), {})

    def test_a_quantity_named_as_a_controller_attribute_is_a_problem(self):
        class Clash(Opened):
            settled = measurement(units='V', push=True)
        [problem] = declaration_problems(Clash)
        assert 'settled' in problem and 'Controller' in problem


class TestMandatoryMethods:
    def test_a_device_derives_from_device(self):
        class Plain:
            a = measurement(units='V', push=True)
        [problem] = declaration_problems(Plain)
        assert 'pymodaq.devices.Device' in problem

    @pytest.mark.parametrize('missing', ['open', 'close'])
    def test_open_and_close_are_mandatory(self, missing):
        methods = {'open': lambda self, settings: None, 'close': lambda self: None}
        del methods[missing]
        [problem] = declaration_problems(type('Bad', (Device,), {'a': measurement(push=True), **methods}))
        assert f'{missing}()' in problem

    def test_a_parent_class_may_be_unfinished(self):
        class Base(Device):
            a = measurement(units='V', get=lambda plugin: 1.)

        class Finished(Base):
            def open(self, settings):
                pass

            def close(self):
                pass
        check_device_class(Finished)

    def test_read_is_mandatory_for_a_measurement_with_no_other_way(self):
        class NoRead(Opened):
            a = measurement(units='V')
        [problem] = declaration_problems(NoRead)
        assert "['a']" in problem and 'read()' in problem


class TestCheckDeviceClass:
    """check_device_class catches at attach what would otherwise fail at the first read or write."""

    def test_a_complete_plugin_passes(self):
        class Plugin(Opened):
            temperature = measurement(get='_read_temperature')
            exposure = control(lo=1, hi=10, post_set='_after')

            def _read_temperature(self):
                return 300.0

            def _after(self, value):
                pass

        check_device_class(Plugin)

    def test_a_misnamed_method_is_reported_with_quantity_and_keyword(self):
        class Plugin(Opened):
            exposure = control(lo=1, hi=10, post_set='_aftr')

            def _after(self, value):
                pass

        with pytest.raises(ValueError, match=r"Plugin: exposure: post_set='_aftr' is not a method"):
            check_device_class(Plugin)

    def test_a_misnamed_action_method_is_reported(self):
        class Plugin(Opened):
            position = control(lo=0, hi=1, stop='_stpo')

            def _stop(self):
                pass

        with pytest.raises(ValueError, match=r"position: action 'stop' callback '_stpo' is not a method"):
            check_device_class(Plugin)

    def test_still_caught_after_from_device_resolved_the_strings(self):
        class Plugin(Opened):
            temperature = measurement(get='_missing')

        Capabilities.from_device(Plugin)
        with pytest.raises(ValueError, match="get='_missing'"):
            check_device_class(Plugin)

    def test_a_name_that_is_a_quantity_not_a_method_is_reported(self):
        class Plugin(Opened):
            gain = control(lo=0, hi=1)
            exposure = control(lo=1, hi=10, set='gain')

        with pytest.raises(ValueError, match="set='gain'"):
            check_device_class(Plugin)

    def test_a_polled_measurement_needs_read(self):
        class Plugin(Opened):
            temperature = measurement(units='K')

        with pytest.raises(ValueError, match=r"\['temperature'\] .* need a read\(\) method"):
            check_device_class(Plugin)

    def test_a_laggy_auto_created_readback_needs_read(self):
        class Plugin(Opened):
            position = control(lo=0, hi=10, readback=True)

        with pytest.raises(ValueError, match='position_readback'):
            check_device_class(Plugin)

    def test_get_or_push_measurements_and_write_only_controls_need_no_read(self):
        class Plugin(Opened):
            uptime = measurement(get=lambda plugin: 0.0)
            frames = measurement(push=True)
            trigger = control(values=['internal', 'external'], set='set_trigger')

            def set_trigger(self, value):
                pass

        check_device_class(Plugin)


class TestAControlNothingWrites:
    def test_it_is_a_problem(self):
        class Silent(Opened):
            a = control(units='V', lo=0, hi=1)
        [problem] = declaration_problems(Silent)
        assert "['a']" in problem and 'write()' in problem and 'STORED' in problem

    @pytest.mark.parametrize('declared', [
        dict(set=lambda plugin, value: None), dict(get=STORED), dict(post_set=lambda plugin, value: None),
        dict(pre_set=lambda plugin, value: None)])
    def test_a_control_the_plugin_gets_the_value_of_is_not(self, declared):
        assert declaration_problems(type('Fine', (Opened,), {'a': control(units='V', **declared)})) == []

    def test_a_plugin_with_a_write_is_not(self):
        fine = type('Fine', (Opened,), {'a': control(units='V'), 'write': lambda self, name, value: None})
        assert declaration_problems(fine) == []


@pytest.mark.parametrize('params', [[], [{'title': 'Gain:', 'name': 'gain', 'type': 'int', 'value': 1}]])
def test_a_setting_with_no_entry_in_the_params_is_a_problem(params):
    [problem] = declaration_problems(type('Typo', (Opened,), {'params': params, 'a': measurement(setting='gian')}))
    assert "'gian'" in problem


def test_every_problem_is_given_at_once():
    class Many(Device):
        a = control(units='V')
        b = measurement(units='V')
        c = measurement(setting='nope')

        def open(self, settings):
            pass
    with pytest.raises(ValueError) as error:
        check_device_class(Many)
    message = str(error.value)
    assert message.startswith('Many: ')
    assert all(part in message for part in ('close()', 'write()', 'read()', "'nope'"))


def test_a_unit_pint_does_not_know_is_only_a_warning(caplog):
    class Odd(Opened):
        a = measurement(units='vlots', push=True)
        b = measurement(units='V', push=True)
    [warning] = declaration_warnings(Odd)
    assert 'a' in warning and 'vlots' in warning
    with caplog.at_level(logging.WARNING):
        check_device_class(Odd)


def test_attaching_a_faulty_device_raises_before_its_thread_starts():
    class Bad(Opened):
        a = control(units='V')
    registry = DeviceRegistry()
    key = DeviceKey(hardware_class=Bad, controller_id=501)
    with pytest.raises(ValueError, match='Bad: '):
        registry.attach(key, Bad)
    assert not registry.is_known(key)
