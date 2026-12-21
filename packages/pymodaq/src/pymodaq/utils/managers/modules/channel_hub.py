"""The ChannelHub: every channel's readings, whoever triggered them, shared by everyone in the process

One hub per process (:meth:`ChannelHub.get`, like the
:class:`~pymodaq.control_modules.devices.device_registry.DeviceRegistry`); a :class:`ModulesManager` uses it unless
given another one (tests). It holds the :mod:`sources <.sources>`, one per device or legacy module, shared by every
manager - the Dashboard's, each extension's, a script's - and, for each channel key:

- its latest reading, the time it was read, and who drove the channel then (its owner, if any);
- a counter, incremented by each reading: a passive read made at counter ``n`` takes the first reading after ``n``;
- the passive reads waiting for that reading, and the listeners of every reading.

The sources publish every reading of their channels (:meth:`publish`), whoever triggered it: a scan's step, a PID's
iteration, the module's own Grab button. Readings are shared by reference and are read-only: a consumer that wants to
change one copies it first.

A source goes when its legacy module or its device's controller is destroyed, or when :meth:`forget` is called
(removing a device or a module from the Dashboard).
"""
from __future__ import annotations

import weakref
import functools
from dataclasses import dataclass, field
from typing import Any, Callable, Optional

from qtpy.QtCore import QObject

from pymodaq_utils.logger import get_module_name, set_logger

from pymodaq.utils.managers.modules.sources import DeviceSource, LegacyMoveSource, LegacyViewerSource, Source

__all__ = ['ChannelHub', 'Reading']

logger = set_logger(get_module_name(__file__))

Callback = Callable[['Reading'], Any]


@dataclass
class Reading:
    """One reading of a channel, as the hub shares it (never to be modified)"""

    key: str
    data: Any  # DataWithAxes; a legacy detector's: its whole DataToExport
    read_time: float
    driver: Optional[str]  # who drove the channel then (its owner), None if nobody claimed it
    counter: int


@dataclass
class _Channel:
    latest: Optional[Reading] = None
    counter: int = 0
    waiting: list = field(default_factory=list)  # [(after counter, callback)]
    listeners: list = field(default_factory=list)


def _forget_from(hub_ref: 'weakref.ref[ChannelHub]', owner_id: int, *_args) -> None:
    hub = hub_ref()
    if hub is not None:
        hub._forget(owner_id)


class ChannelHub(QObject):
    """Every channel's readings, and the sources producing them (see the module's docstring)"""

    _instance: Optional['ChannelHub'] = None

    @classmethod
    def get(cls) -> 'ChannelHub':
        """The process's hub"""
        if cls._instance is None:
            cls._instance = cls()
        return cls._instance

    def __init__(self) -> None:
        super().__init__()
        self._sources: dict[int, Source] = {}  # by id of its legacy module, or of its device's controller
        self._channels: dict[str, _Channel] = {}

    # ── Sources ──────────────────────────────────────────────────────────────

    def source(self, module, actuator: bool) -> Source:
        """The source of *module* - a legacy module (an actuator if *actuator*), or a device's quantity module -
        created on first use and shared afterwards"""
        from pymodaq.utils.managers.modules.quantity_modules import QuantityModule

        owner = module.controller if isinstance(module, QuantityModule) else module
        source = self._sources.get(id(owner))
        if source is None:
            if isinstance(module, QuantityModule):
                source = DeviceSource(module.controller, module.device, hub=self)
            elif actuator:
                source = LegacyMoveSource(module, hub=self)
            else:
                source = LegacyViewerSource(module, hub=self)
            self._sources[id(owner)] = source
            try:  # the hub held weakly: a hub of its own (a test's) may be gone before the module
                owner.destroyed.connect(functools.partial(_forget_from, weakref.ref(self), id(owner)))
            except (AttributeError, RuntimeError):
                pass
        return source

    def forget(self, owner) -> None:
        """Drop the source of *owner* (a legacy module, or a device's controller): its pending requests fail, its
        channels' readings are forgotten"""
        self._forget(id(owner))

    def drop(self, key: str) -> None:
        """Forget the channel *key*: its source no longer has it (a quantity the user stopped using)"""
        self._channels.pop(key, None)

    def _forget(self, owner_id: int) -> None:
        source = self._sources.pop(owner_id, None)
        if source is None:
            return
        prefix = f'{source.title}/'
        for key in [key for key in self._channels if key == source.title or key.startswith(prefix)]:
            del self._channels[key]
        source.dispose()

    # ── Readings ─────────────────────────────────────────────────────────────

    def publish(self, key: str, data: Any, read_time: float, driver: Optional[str] = None) -> None:
        """A source's new reading of *key*: it becomes the latest, wakes the passive reads waiting for it and goes to
        the listeners"""
        channel = self._channels.setdefault(key, _Channel())
        channel.counter += 1
        reading = Reading(key, data, read_time, driver, channel.counter)
        channel.latest = reading
        if channel.waiting:
            waiting, channel.waiting = channel.waiting, []
            for after, callback in waiting:
                if reading.counter > after:
                    callback(reading)
                else:
                    channel.waiting.append((after, callback))
        for callback in list(channel.listeners):
            callback(reading)

    def latest(self, key: str) -> Optional[Reading]:
        """The latest reading of *key*, None if there was none"""
        channel = self._channels.get(key)
        return None if channel is None else channel.latest

    def counter(self, key: str) -> int:
        """How many readings of *key* the hub has seen"""
        channel = self._channels.get(key)
        return 0 if channel is None else channel.counter

    def wait_next(self, key: str, callback: Callback, after: Optional[int] = None) -> Callable[[], None]:
        """Call *callback(reading)* once, with the first reading of *key* after the counter *after* (by default,
        now). Returns the function that cancels the wait."""
        channel = self._channels.setdefault(key, _Channel())
        entry = (channel.counter if after is None else after, callback)
        channel.waiting.append(entry)

        def cancel() -> None:
            if entry in channel.waiting:
                channel.waiting.remove(entry)
        return cancel

    def listen(self, key: str, callback: Callback) -> Callable[[], None]:
        """Call *callback(reading)* with every reading of *key*. Returns the function that stops it."""
        channel = self._channels.setdefault(key, _Channel())
        channel.listeners.append(callback)

        def stop() -> None:
            if callback in channel.listeners:
                channel.listeners.remove(callback)
        return stop
