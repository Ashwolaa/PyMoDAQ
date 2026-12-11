"""What a plugin author writes to declare a device: its quantities and their actions.

    from pymodaq.devices import control, measurement

    class MyStage:
        x = control(units='mm', lo=0, hi=10, readback=True)
        power = measurement(units='W')

The code lives in :mod:`pymodaq.control_modules.devices`; this module only gives it a short, stable path.
"""
from pymodaq.control_modules.devices.capabilities import (
    STORED, Access, Action, Capabilities, Domain, control, instr_get, instr_set, measurement)

__all__ = ['control', 'measurement', 'Action', 'STORED', 'instr_get', 'instr_set', 'Access', 'Domain',
           'Capabilities']
