import pytest

from pymodaq.control_modules.devices.capabilities import control, measurement
from pymodaq.control_modules.devices.controller import Controller, controller_class
from pymodaq.control_modules.devices.device import Device


def test_quantity_named_like_a_controller_attribute_is_rejected():
    class Clashing(Device):
        poll = measurement(units='V')

    with pytest.raises(ValueError, match="'poll'"):
        controller_class(Clashing)


def test_quantity_named_like_an_instance_attribute_is_rejected():
    class Clashing(Device):
        settings = control(units='V')

    with pytest.raises(ValueError, match="'settings'"):
        controller_class(Clashing)


def test_controller_class_is_cached_per_device_class():
    class Device:
        position = control(units='mm')

    assert controller_class(Device) is controller_class(Device)
    assert issubclass(controller_class(Device), Controller)
    assert isinstance(controller_class(Device).position, property)


def test_status_is_a_valid_quantity_name():
    from pymodaq.control_modules.devices.capabilities import measurement

    class Device:
        status = measurement(values=['idle', 'running'])

    assert isinstance(getattr(controller_class(Device), 'status'), property)


def test_a_name_clash_leaves_no_device_thread_behind():
    from pymodaq.control_modules.devices.capabilities import measurement
    from pymodaq.control_modules.devices.device_registry import DeviceKey, DeviceRegistry

    class Clashing(Device):
        poll = measurement(push=True)  # 'poll' is a Controller method

        def open(self, settings):
            pass

        def close(self):
            pass

    registry = DeviceRegistry()
    key = DeviceKey(hardware_class=Clashing, controller_id=0)
    with pytest.raises(ValueError, match='clash'):
        registry.attach(key, Clashing)
    assert not registry.is_known(key)
