"""Tests for the pieces of a device's GUI (hardware_widgets.py), each over a real Controller."""
from __future__ import annotations

import numpy as np
import pytest

from pymodaq.control_modules.hardware.capabilities import control, measurement
from pymodaq.control_modules.hardware.hardware_registry import HardwareKey, HardwareRegistry
from pymodaq.control_modules.hardware_widgets import QuantityRow, QuantityViewer, rows_of


class _Reading:
    def __init__(self, names):
        self._arrays = {name: np.array([2.5]) for name in names}

    def get_data_from_name(self, name):
        return self._arrays[name]


class Sensor:
    params: list = []
    temperature = measurement(units='K')
    gain = control(lo=0, hi=10)

    def open(self, settings):
        pass

    def close(self):
        pass

    def read(self, names=None, fresh=True):
        return _Reading(names)

    def write(self, name, value):
        pass


@pytest.fixture
def registry():
    registry = HardwareRegistry()
    yield registry
    registry.close_all()


@pytest.fixture
def ctrl(registry):
    ctrl = registry.attach(HardwareKey(hardware_class=Sensor, controller_id=0), Sensor)
    ctrl.thread.ini_hardware()
    return ctrl


def make_row(ctrl, name):
    quantities = {q.name: q for q in ctrl.capabilities.measurements + ctrl.capabilities.controls}
    rows, merged = rows_of(ctrl.capabilities)
    quantity = next(q for q in rows if q.name == name)
    return QuantityRow(ctrl, quantity, quantities, merged.get(name, []))


class TestQuantityRow:
    """One row, driven by its Controller only and minding its own channels only."""

    def test_rows_of_two_devices_with_the_same_quantity_name_do_not_collide(self, registry, qtbot):
        first = registry.attach(HardwareKey(hardware_class=Sensor, controller_id=1), Sensor)
        second = registry.attach(HardwareKey(hardware_class=Sensor, controller_id=2), Sensor)
        for ctrl in (first, second):
            ctrl.thread.ini_hardware()
        row_1, row_2 = make_row(first, 'temperature'), make_row(second, 'temperature')
        requests_2 = []
        second.subscribe_requested.connect(requests_2.append)
        row_1.get_action('temperature_read').trigger()  # each row has its own 'temperature_read'
        qtbot.waitUntil(lambda: row_1.displays['temperature'].text() == '2.5 K', timeout=2000)
        assert requests_2 == []
        assert row_2.displays['temperature'].text() == '-'

    def test_a_row_ignores_another_rows_channels(self, ctrl):
        temperature = make_row(ctrl, 'temperature')
        ctrl.write_failed.emit('gain', 'rejected')
        assert temperature.failed == set()
        assert temperature.led_state() == 'idle'

    def test_a_failure_goes_out_as_a_message_for_the_host(self, ctrl):
        gain = make_row(ctrl, 'gain')
        messages = []
        gain.message.connect(messages.append)
        ctrl.write_failed.emit('gain', 'rejected')
        assert messages == ['error: gain: rejected']
        assert gain.led_state() == 'rejected'

    def test_show_graph_is_the_hosts_to_place(self, ctrl):
        temperature = make_row(ctrl, 'temperature')
        toggled = []
        temperature.show_graph_toggled.connect(lambda channel, shown: toggled.append((channel, shown)))
        temperature.get_action('temperature_show_graph').trigger()
        assert toggled == [('temperature', True)]
        temperature.set_graph_checked('temperature', False)  # the host closed the view itself
        assert toggled == [('temperature', True)]
        assert not temperature.get_action('temperature_show_graph').isChecked()

    def test_a_row_is_disabled_until_its_device_opens(self, registry):
        ctrl = registry.attach(HardwareKey(hardware_class=Sensor, controller_id=3), Sensor)
        row = make_row(ctrl, 'gain')
        assert not row.toolbar.isEnabled()
        ctrl.thread.ini_hardware()
        assert row.toolbar.isEnabled()

    def test_a_detached_row_writes_nothing(self, ctrl):
        gain = make_row(ctrl, 'gain')
        requests = []
        ctrl.write_requested.connect(lambda name, value: requests.append(name))
        gain.detach()
        gain._write('gain', 1.0)
        assert requests == []


class TestQuantityViewer:
    """A viewer subscribed to one quantity: shows what reaches the Controller, triggers nothing."""

    @pytest.fixture
    def viewer(self, ctrl):
        viewer = QuantityViewer(ctrl, ctrl.capabilities.measurements[0])
        shown = []
        viewer.viewer.show_data = shown.append
        return viewer, shown

    def test_it_does_not_listen_until_started(self, viewer, ctrl, qtbot):
        viewer, shown = viewer
        assert not viewer.listening
        ctrl._publish('temperature', 1.0, 0.0)
        qtbot.wait(20)
        assert shown == []

    def test_once_started_it_shows_every_reading_that_reaches_the_controller(self, viewer, ctrl, qtbot):
        viewer, shown = viewer
        viewer.start()
        ctrl.read('temperature', lambda data: None)  # someone else's read: the viewer only listens
        qtbot.waitUntil(lambda: bool(shown), timeout=2000)
        assert shown[0].name == 'temperature' and shown[0].units == 'K'

    def test_starting_triggers_no_acquisition(self, viewer, ctrl, qtbot):
        viewer, shown = viewer
        requests = []
        ctrl.subscribe_requested.connect(requests.append)
        viewer.start()
        qtbot.wait(20)
        assert requests == []

    def test_once_stopped_it_shows_nothing_more(self, viewer, ctrl, qtbot):
        viewer, shown = viewer
        viewer.start()
        viewer.stop()
        assert not viewer.listening
        ctrl._publish('temperature', 1.0, 0.0)
        qtbot.wait(20)
        assert shown == []

    def test_starting_twice_subscribes_once(self, viewer, ctrl):
        viewer, shown = viewer
        viewer.start()
        viewer.start()
        assert len(ctrl._listeners['temperature']) == 1

    def test_a_label_reading_has_no_trace(self, viewer):
        viewer, shown = viewer
        viewer.show_reading('idle')
        assert shown == []
