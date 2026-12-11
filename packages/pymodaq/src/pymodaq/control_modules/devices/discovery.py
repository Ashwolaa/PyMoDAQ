"""Find the Capabilities devices of the installed plugin packages.

A plugin package lists its device classes in the ``[tool.pymodaq.devices]`` table of its
``pyproject.toml`` (see :mod:`pymodaq_utils.plugin_tools.devices`); installing it turns them into
entry points of the ``pymodaq.devices`` group. :func:`get_device_entries` reads them from the
package metadata without importing anything, so listing devices costs nothing at startup.
:func:`load_device_class` imports one class, when it is used.
"""
from __future__ import annotations

import importlib
import inspect
from dataclasses import dataclass
from functools import cache

from pymodaq_utils.logger import set_logger, get_module_name
from pymodaq_utils.plugin_tools.devices import DEVICE_ENTRYPOINT_GROUP, entry_problems
from pymodaq_utils.utils import get_entrypoints

logger = set_logger(get_module_name(__file__))

__all__ = ['DeviceEntry', 'get_device_entries', 'get_device_names', 'load_device_class']


@dataclass(frozen=True)
class DeviceEntry:
    """One declared device: the name it is listed under and where its class is.

    Parameters
    ----------
    name :
        The name in ``[tool.pymodaq.devices]``, unique among the installed packages.
    value :
        ``'module.path:ClassName'``.
    distribution :
        The name of the installed distribution declaring it (``''`` if unknown).
    """
    name: str
    value: str
    distribution: str = ''

    @property
    def module(self) -> str:
        return self.value.split(':')[0]

    @property
    def class_name(self) -> str:
        return self.value.split(':')[1]

    @property
    def package(self) -> str:
        """The top-level package holding the class, e.g. ``pymodaq_plugins_mock``."""
        return self.module.split('.')[0]


@cache
def get_device_entries() -> dict[str, DeviceEntry]:
    """Every installed device, by name. Nothing is imported. Computed once (cached).

    A malformed entry is skipped with a warning. Two packages declaring the same name: the first
    one found is kept, with a warning, so a name always means one class.
    """
    entries: dict[str, DeviceEntry] = {}
    for entrypoint in get_entrypoints(group=DEVICE_ENTRYPOINT_GROUP):
        distribution = entrypoint.dist.name if getattr(entrypoint, 'dist', None) is not None else ''
        problems = entry_problems(entrypoint.name, entrypoint.value)
        if problems:
            logger.warning(f'Device entry point {entrypoint.name} of {distribution or "?"} ignored: '
                           + '; '.join(problems))
            continue
        entry = DeviceEntry(entrypoint.name, entrypoint.value, distribution)
        known = entries.get(entry.name)
        if known is not None:
            if known.value != entry.value:
                logger.warning(f'Device {entry.name} is declared by {known.distribution or known.package} '
                               f'({known.value}) and {entry.distribution or entry.package} ({entry.value}): '
                               f'the first one is used')
            continue
        entries[entry.name] = entry
    return entries


def get_device_names() -> list[str]:
    """The names of the installed devices, sorted. Nothing is imported."""
    return sorted(get_device_entries())


def load_device_class(name: str) -> type:
    """Import the class of the device *name*.

    The plugin configurations are registered first, as for instrument plugins: a device module
    may read its package's config when it is imported.

    Raises
    ------
    KeyError
        if no installed package declares *name*.
    ImportError
        if the module cannot be imported, or does not define the class.
    TypeError
        if the entry does not name a class.
    """
    entry = get_device_entries().get(name)
    if entry is None:
        raise KeyError(f'No installed device named {name!r}; known devices: {get_device_names()}')
    from pymodaq.utils.daq_utils import register_plugin_configs  # imports pymodaq's data layer
    register_plugin_configs()
    module = importlib.import_module(entry.module)
    klass = getattr(module, entry.class_name, None)
    if klass is None:
        raise ImportError(f'Device {name}: {entry.module} defines no {entry.class_name}', name=entry.module)
    if not inspect.isclass(klass):
        raise TypeError(f'Device {name}: {entry.value} is a {type(klass).__name__}, not a class')
    return klass
