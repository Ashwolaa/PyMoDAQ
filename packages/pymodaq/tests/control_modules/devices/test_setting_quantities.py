"""Settings entries the user makes quantities at run time: Controller.add_setting_quantity and its removal."""
from __future__ import annotations

import numpy as np
import pytest

from pymodaq.control_modules.devices.capabilities import Access, measurement, quantity_from_setting
from pymodaq.control_modules.devices.controller import OutOfBounds, OwnershipError
from pymodaq.control_modules.devices.device_registry import DeviceKey, DeviceRegistry
from pymodaq.control_modules.devices.device import Device


class _Reading:
    def __init__(self, names):
        self._arrays = {name: np.arange(4.0) for name in names}

    def get_data_from_name(self, name):
        return self._arrays[name]


class Camera(Device):
    params = [
        {'title': 'Exposure:', 'name': 'exposure', 'type': 'float', 'value': 10.0, 'limits': [1, 1000],
         'suffix': 'ms'},
        {'title': 'Mode:', 'name': 'mode', 'type': 'list', 'limits': ['fast', 'slow'], 'value': 'fast'},
        {'title': 'Comment:', 'name': 'comment', 'type': 'str', 'value': ''},
        {'title': 'Amplifier', 'name': 'amplifier', 'type': 'group', 'children': [
            {'title': 'Gain:', 'name': 'gain', 'type': 'int', 'value': 1, 'limits': [1, 8]}]},
        {'title': 'A', 'name': 'a', 'type': 'group', 'children': [{'name': 'offset', 'type': 'float', 'value': 0.0}]},
        {'title': 'B', 'name': 'b', 'type': 'group', 'children': [{'name': 'offset', 'type': 'float', 'value': 0.0}]},
    ]
    spectrum = measurement(units='counts', shape=(4,))

    def open(self, settings):
        self.settings = settings

    def close(self):
        pass

    def read(self, names=None, fresh=True):
        return _Reading(names)


class CameraWithModels(Camera):
    """Only knows its cooler once open: the entry exists in the live tree, not in the class params."""

    def open(self, settings):
        super().open(settings)
        settings.addChild({'title': 'Cooler (°C):', 'name': 'cooler', 'type': 'float', 'value': -20.0,
                           'limits': [-80, 20]})


@pytest.fixture
def registry():
    registry = DeviceRegistry()
    yield registry
    registry.close_all()


def attach(registry, hardware_class=Camera, controller_id=0):
    return registry.attach(DeviceKey(hardware_class=hardware_class, controller_id=controller_id), hardware_class)


class TestQuantityFromSetting:

    def test_a_control_is_named_labelled_and_given_units_after_the_entry(self):
        quantity = quantity_from_setting(Camera.params, 'exposure', 'control')
        assert (quantity.name, quantity.access, quantity.setting) == ('exposure', Access.CONTROL, 'exposure')
        assert (quantity.label, quantity.units) == ('Exposure', 'ms')

    def test_an_entry_inside_a_group_is_found(self):
        assert quantity_from_setting(Camera.params, 'gain', Access.MEASUREMENT).access is Access.MEASUREMENT

    @pytest.mark.parametrize('setting, match', [('comment', 'no range or values'), ('nothing', 'not a settings entry'),
                                                ('offset', 'ambiguous'), ('amplifier', 'no range or values')])
    def test_an_entry_that_cannot_be_one_is_refused(self, setting, match):
        with pytest.raises(ValueError, match=match):
            quantity_from_setting(Camera.params, setting, 'control')


class TestAddSettingQuantity:

    def test_a_control_is_added_with_its_domain_and_announced(self, registry, qtbot):
        ctrl = attach(registry, controller_id=1)
        changes = []
        ctrl.quantities_changed.connect(lambda added, removed: changes.append((added, removed)))
        quantity = ctrl.add_setting_quantity('exposure')
        assert (quantity.lo, quantity.hi) == (1, 1000)
        assert ctrl.capabilities.control('exposure') is quantity
        assert ctrl.setting_quantities == [quantity]
        assert changes == [([quantity], [])]

    def test_it_is_written_and_read_in_the_settings_tree(self, registry, qtbot):
        ctrl = attach(registry, controller_id=2)
        ctrl.add_setting_quantity('exposure')
        ctrl.thread.ini_hardware()
        with qtbot.waitSignal(ctrl.written, timeout=2000) as blocker:
            ctrl.write('exposure', 50.0)
        assert blocker.args == ['exposure', 50.0]
        assert ctrl.thread._plugin.settings.child('exposure').value() == 50.0
        received = []
        ctrl.read('exposure', received.append)
        qtbot.waitUntil(lambda: bool(received), timeout=2000)
        assert float(np.asarray(received[0]).ravel()[0]) == 50.0

    def test_a_value_out_of_its_range_is_refused(self, registry, qtbot):
        ctrl = attach(registry, controller_id=3)
        ctrl.add_setting_quantity('exposure')
        ctrl.thread.ini_hardware()
        with pytest.raises(OutOfBounds):  # before it reaches the device
            ctrl.write('exposure', 5000.0)

    def test_a_dock_edit_of_it_goes_through_the_write(self, registry, qtbot):
        ctrl = attach(registry, controller_id=4)
        ctrl.add_setting_quantity('exposure')
        ctrl.thread.ini_hardware()
        with qtbot.waitSignal(ctrl.written, timeout=2000) as blocker:
            ctrl.settings.child('exposure').setValue(20.0)
        assert blocker.args == ['exposure', 20.0]

    def test_a_measurement_gets_each_change_of_its_entry(self, registry, qtbot):
        ctrl = attach(registry, controller_id=5)
        ctrl.add_setting_quantity('gain', Access.MEASUREMENT)
        ctrl.thread.ini_hardware()
        readings = []
        ctrl.listen('gain', lambda data, read_time: readings.append(data), policy='all')
        ctrl.poll('gain', 100)  # a pushed measurement: its readings come to whoever subscribed
        ctrl.thread._plugin.settings.child('amplifier', 'gain').setValue(4)  # as the plugin would
        qtbot.waitUntil(lambda: bool(readings), timeout=2000)
        assert readings[-1] == 4

    def test_an_entry_added_in_open_can_be_one_once_open(self, registry, qtbot):
        ctrl = attach(registry, CameraWithModels, controller_id=6)
        with pytest.raises(ValueError, match='not a settings entry'):
            ctrl.add_setting_quantity('cooler')
        ctrl.thread.ini_hardware()
        qtbot.waitUntil(lambda: 'cooler' in ctrl.settings.names, timeout=2000)
        quantity = ctrl.add_setting_quantity('cooler')
        assert (quantity.lo, quantity.hi, quantity.units) == (-80, 20, '')
        with qtbot.waitSignal(ctrl.written, timeout=2000):
            ctrl.write('cooler', -40.0)

    @pytest.mark.parametrize('setting', ['exposure', 'spectrum'])
    def test_a_name_already_a_quantity_is_refused(self, registry, setting):
        Camera.params.append({'name': 'spectrum', 'type': 'float', 'value': 0.0})
        try:
            ctrl = attach(registry, controller_id=7)
            ctrl.add_setting_quantity('exposure')
            with pytest.raises(ValueError, match='already'):
                ctrl.add_setting_quantity(setting)
        finally:
            Camera.params.pop()


class TestRemoveSettingQuantity:

    def test_it_is_removed_and_announced(self, registry, qtbot):
        ctrl = attach(registry, controller_id=10)
        ctrl.add_setting_quantity('exposure')
        changes = []
        ctrl.quantities_changed.connect(lambda added, removed: changes.append((added, removed)))
        ctrl.remove_setting_quantity('exposure')
        assert changes == [([], ['exposure'])]
        assert ctrl.capabilities.control('exposure') is None and ctrl.setting_quantities == []
        with pytest.raises(ValueError):
            ctrl.listen('exposure', lambda data, read_time: None)

    def test_its_poll_stops(self, registry, qtbot):
        ctrl = attach(registry, controller_id=11)
        ctrl.add_setting_quantity('exposure')
        ctrl.thread.ini_hardware()
        ctrl.poll('exposure', 50)
        ctrl.remove_setting_quantity('exposure')
        assert not ctrl.is_polled('exposure')

    def test_it_is_refused_while_someone_drives_it(self, registry):
        ctrl = attach(registry, controller_id=12)
        ctrl.add_setting_quantity('exposure')
        ctrl.claim(['exposure'], 'scan')
        with pytest.raises(OwnershipError):
            ctrl.remove_setting_quantity('exposure')
        ctrl.release(['exposure'], 'scan')
        ctrl.remove_setting_quantity('exposure')

    def test_a_declared_quantity_stays(self, registry):
        ctrl = attach(registry, controller_id=13)
        with pytest.raises(ValueError, match='not a settings entry made a quantity'):
            ctrl.remove_setting_quantity('spectrum')

    def test_the_device_thread_no_longer_writes_it(self, registry, qtbot):
        ctrl = attach(registry, controller_id=14)
        ctrl.add_setting_quantity('exposure')
        ctrl.thread.ini_hardware()
        ctrl.remove_setting_quantity('exposure')
        qtbot.waitUntil(lambda: ctrl.thread._caps.control('exposure') is None, timeout=2000)


class TestExtensionsFollow:
    """What the extensions see of a device (its DeviceSource in the hub) follows its quantities"""

    def test_an_added_quantity_reaches_the_hub_and_a_removed_one_leaves_it(self, registry, qtbot):
        from pymodaq.utils.managers.modules.channel_hub import ChannelHub
        from pymodaq.utils.managers.modules.sources import DeviceSource
        ctrl = attach(registry, controller_id=6)
        hub = ChannelHub()
        source = DeviceSource(ctrl, 'camera', hub=hub)
        ctrl.thread.ini_hardware()
        ctrl.add_setting_quantity('gain', Access.MEASUREMENT)
        ctrl.poll('gain', 100)
        ctrl.thread._plugin.settings.child('amplifier', 'gain').setValue(4)
        qtbot.waitUntil(lambda: hub.latest('camera/gain') is not None, timeout=2000)
        ctrl.stop_poll('gain')
        ctrl.remove_setting_quantity('gain')
        assert hub.latest('camera/gain') is None and 'gain' not in source._listeners
        source.dispose()
