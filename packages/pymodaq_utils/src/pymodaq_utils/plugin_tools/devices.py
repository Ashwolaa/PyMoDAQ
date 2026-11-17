"""How a plugin package declares its Capabilities devices: the ``[tool.pymodaq.devices]`` table.

One entry per device class, the name PyMoDAQ lists it under and where the class is::

    [tool.pymodaq.devices]
    fake_stage = "pymodaq_plugins_mock.devices.stage:FakeStage"

The build hook (:mod:`pymodaq_utils.resources.hatch_build_plugins`) turns the table into entry points of the
``pymodaq.devices`` group. PyMoDAQ lists the names from the package metadata without importing anything, and imports
a class only when it is used. This module is the single place where the group name and the format are defined: the
hook, the ``check_plugin`` command and PyMoDAQ's discovery read them from here.
"""
from __future__ import annotations

import re

DEVICE_ENTRYPOINT_GROUP = 'pymodaq.devices'

# no '/': a device's quantities are keyed 'device/quantity'
DEVICE_NAME_RE = re.compile(r'^[A-Za-z_][\w-]*$')
DEVICE_VALUE_RE = re.compile(r'^[A-Za-z_]\w*(\.[A-Za-z_]\w*)*:[A-Za-z_]\w*$')


def declared_devices(pyproject: dict) -> dict[str, str]:
    """The ``[tool.pymodaq.devices]`` table of a parsed ``pyproject.toml``: {name: 'module:Class'}, empty if none"""
    devices = pyproject.get('tool', {}).get('pymodaq', {}).get('devices', {})
    return dict(devices) if isinstance(devices, dict) else {}


def entry_problems(name: str, value, package: str | None = None) -> list[str]:
    """What is wrong with one entry of the table, from its text alone (nothing is imported)

    ``package``, if given, is the package the class must be in: a plugin declares its own devices.
    """
    problems = []
    if not DEVICE_NAME_RE.match(name):
        problems.append(f"device name '{name}' should start with a letter or '_' and hold only letters, digits, "
                        f"'_' and '-'")
    if not isinstance(value, str) or not DEVICE_VALUE_RE.match(value):
        problems.append(f"device '{name}': {value!r} should be 'module.path:ClassName'")
    elif package is not None and value.split(':')[0].split('.')[0] != package:
        problems.append(f"device '{name}': {value} is not in the package {package}")
    return problems
