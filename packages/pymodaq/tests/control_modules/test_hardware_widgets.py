"""Tests for the pieces of a device's GUI (hardware_widgets.py), each over a real Controller."""
from __future__ import annotations

import numpy as np
import pytest

from pymodaq.control_modules.hardware.capabilities import control, measurement
from pymodaq.control_modules.hardware.hardware_registry import HardwareKey, HardwareRegistry
from pymodaq.control_modules.hardware_widgets import QuantityViewer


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
