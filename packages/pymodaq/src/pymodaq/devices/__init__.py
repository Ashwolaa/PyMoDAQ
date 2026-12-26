"""What a plugin author writes to declare a device: its class, its quantities and their actions.

    from pymodaq.devices import Device, control, measurement

    class MyStage(Device):
        x = control(units='mm', lo=0, hi=10, readback=True)
        power = measurement(units='W')

:class:`Device` says which methods the class defines, and when each is called.

The code lives in :mod:`pymodaq.control_modules.devices`; this module only gives it a short, stable path.
"""
from pymodaq.control_modules.devices.capabilities import (
    STORED, Access, Action, Capabilities, Domain, control, instrument, measurement)
from pymodaq.control_modules.devices.device import Device

__all__ = ['Device', 'control', 'measurement', 'Action', 'STORED', 'instrument', 'Access', 'Domain',
           'Capabilities']
