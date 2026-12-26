"""A Capabilities device shared by the tests of the ModulesManager's channels (quantity_modules_test, channels_test)

``device`` is its Controller, opened; ``device_reads`` lists the names of each plugin read() call, to see batching.
"""
from __future__ import annotations

import numpy as np
import pytest

from pymodaq.control_modules.devices.capabilities import control, measurement
from pymodaq.control_modules.devices.device_registry import DeviceKey, DeviceRegistry
from pymodaq.control_modules.devices.device import Device
from pymodaq.utils.managers.instruments.model import DeviceInstrument


class _Reading:
    def __init__(self, values: dict):
        self._values = values

    def get_data_from_name(self, name):
        return np.array([self._values[name]])


class ChannelStage(Device):
    params: list = [{'title': 'Speed:', 'name': 'speed', 'type': 'float', 'value': 1.}]
    reads: list = []
    mode = control(values=['slow', 'fast', 'turbo'])  # discrete: moved by index, the label written
    x = control(units='mm', lo=0, hi=10, readback=True, epsilon=0.01)
    power = measurement(units='W')
    temperature = measurement(units='K')

    writes: list = []  # (name, value) of each write() call

    def open(self, settings):
        self._x = 0.
        self._mode = 'slow'

    def close(self):
        pass

    def read(self, names=None, fresh=True):
        ChannelStage.reads.append(sorted(names))
        values = {'x': self._x, 'x_readback': self._x, 'power': 2.5, 'temperature': 300., 'mode': self._mode}
        return _Reading({name: values[name] for name in names})

    def write(self, name, value):
        ChannelStage.writes.append((name, value))
        if name == 'x':
            self._x = value
        elif name == 'mode':
            self._mode = value


@pytest.fixture
def device_registry():
    registry = DeviceRegistry()
    yield registry
    registry.close_all()


@pytest.fixture
def device(device_registry, qtbot):
    """The opened Controller of a ChannelStage titled 'stage'"""
    controller = device_registry.attach(DeviceKey(hardware_class=ChannelStage, controller_id=0), ChannelStage)
    DeviceInstrument(controller, 'stage').initialize(True)
    qtbot.waitUntil(lambda: controller.connected, timeout=3000)
    ChannelStage.reads = []
    ChannelStage.writes = []
    return controller


@pytest.fixture
def device_writes(device):
    return ChannelStage.writes


@pytest.fixture
def device_reads(device):
    return ChannelStage.reads
