"""pymodaq.devices: the short path plugin authors import from"""
import pymodaq.devices
from pymodaq.control_modules.devices import capabilities


def test_public_path_gives_the_declarations():
    for name in pymodaq.devices.__all__:
        assert getattr(pymodaq.devices, name) is getattr(capabilities, name)
