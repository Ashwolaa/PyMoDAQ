"""pymodaq.devices: the short path plugin authors import from"""
import pymodaq.devices
from pymodaq.control_modules.devices import capabilities, device


def test_public_path_gives_the_declarations():
    for name in pymodaq.devices.__all__:
        home = device if name == 'Device' else capabilities
        assert getattr(pymodaq.devices, name) is getattr(home, name)
