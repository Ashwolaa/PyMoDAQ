"""Sources: what reads and writes the channels the :class:`ModulesManager` offers to extensions

A *channel* is something an extension scans (a control) or records (a measurement), known by its key:

- ``device/quantity`` for a Capabilities device's quantity, the full name of its data (``origin`` the device,
  ``name`` the quantity);
- the bare title for a legacy module: a ``DAQ_Move`` is one channel; a ``DAQ_Viewer`` is selected as a whole, its
  data arriving named ``title/data name``.

A *source* is one device (:class:`DeviceSource`, over its
:class:`~pymodaq.control_modules.hardware.controller.Controller`) or one legacy module (:class:`LegacyMoveSource`,
:class:`LegacyViewerSource`). All offer the same operations, in the new model's terms:

- :meth:`Source.read_step`: read some of its channels once, together, answering once with the readings and the
  channels that did not answer;
- :meth:`Source.write`: write a control, answering once it is done (settled) or failed;
- :meth:`Source.claim` / :meth:`Source.release`: who triggers a channel during a run. Enforced for a device (its
  Controller refuses another owner), only warned about for a legacy module, whose own buttons bypass it anyway.

Each source also publishes every reading of its channels to the :class:`~.channel_hub.ChannelHub`, whoever triggered
it: that is how passive reads and listeners get them. The hub creates the sources and shares them between the
managers; only the :class:`ModulesManager` uses them: an extension asks it, by key, and never knows which kind of source
answers. Wrapping legacy plugins into devices later only changes the legacy sources' insides.

A legacy module has no request tokens: a grab or move that timed out and answers late completes the next request of
that module. A device's step reads carry the Controller's tokens: a late answer completes nothing.
"""
from __future__ import annotations

import copy
import time
import weakref
from typing import TYPE_CHECKING, Callable, Optional

import numpy as np
from qtpy.QtCore import QObject, Signal

from pymodaq_utils.logger import get_module_name, set_logger
from pymodaq_utils.utils import ThreadCommand

from pymodaq_data.data import DataRaw, DataToExport, DataWithAxes

from pymodaq.control_modules.enums import MoveType
from pymodaq.control_modules.hardware.capabilities import Domain, Quantity
from pymodaq.control_modules.thread_commands import ControlToHardwareMove, ControlToHardwareViewer
from pymodaq.utils.data import DataActuator

if TYPE_CHECKING:
    from pymodaq.control_modules.daq_move import DAQ_Move
    from pymodaq.control_modules.daq_viewer import DAQ_Viewer
    from pymodaq.control_modules.hardware.controller import Controller, Listener
    from pymodaq.utils.managers.modules.channel_hub import ChannelHub

__all__ = ['DISCRETE_VALUES', 'DeviceSource', 'LegacyMoveSource', 'LegacyViewerSource', 'Source', 'is_discrete',
           'label_at', 'quantity_data', 'quantity_value', 'reading_to_data', 'scalar_of', 'value_in_units']

DISCRETE_VALUES = 'discrete_values'  # the extra attribute holding a discrete quantity's labels, its data being an index

logger = set_logger(get_module_name(__file__))

# (readings, missing): {name: DataWithAxes} (a legacy viewer's: {title: its whole DataToExport}), {name: message}
ReadDone = Callable[[dict, dict], None]
WriteDone = Callable[[DataActuator], None]
WriteFailed = Callable[[str], None]


# ── Data ─────────────────────────────────────────────────────────────────────


def scalar_of(reading: object) -> Optional[float]:
    """The number a reading holds (the first one if several), None if it holds none"""
    if isinstance(reading, DataWithAxes):
        return reading.value()
    values = np.atleast_1d(reading).ravel()
    if values.size == 0 or not np.issubdtype(values.dtype, np.number):
        return None
    return float(values[0])


def reading_to_data(reading: object, name: str, origin: str, units: str = '') -> Optional[DataWithAxes]:
    """A device's *reading* as data named *name* from *origin*; None if it holds no number

    A reading the plugin built as data is not copied: a shallow copy, renamed, shares its arrays (readings are
    read-only, see channel_hub)."""
    if isinstance(reading, DataWithAxes):
        if reading.name == name and reading.origin == origin:
            return reading
        dwa = copy.copy(reading)
        dwa.name = name
    else:
        values = np.atleast_1d(reading)
        if not np.issubdtype(values.dtype, np.number):
            return None
        dwa = DataRaw(name, data=[values], units=units, labels=[name])
    dwa.origin = origin
    return dwa


def is_discrete(quantity: Quantity) -> bool:
    return quantity.domain is Domain.DISCRETE


def quantity_value(quantity: Quantity, reading: object) -> Optional[float]:
    """The number standing for *reading*: a discrete quantity's index into its ``values`` (from its label), the
    reading's own number otherwise; None if there is none"""
    if is_discrete(quantity):
        labels = [str(value) for value in quantity.values]
        if isinstance(reading, DataWithAxes):
            return reading.value()  # already an index
        values = np.atleast_1d(reading).ravel()
        if values.size == 0:
            return None
        if str(values[0]) in labels:
            return float(labels.index(str(values[0])))
        return float(values[0]) if np.issubdtype(values.dtype, np.number) else None
    return scalar_of(reading)


def label_at(quantity: Quantity, index: float) -> object:
    """The label of a discrete *quantity* at *index* (rounded). Raises ValueError outside its ``values``"""
    position = int(round(index))
    if not 0 <= position < len(quantity.values):
        raise ValueError(f'{quantity.name}: no value at index {position} (0 to {len(quantity.values) - 1}: '
                         f'{", ".join(str(value) for value in quantity.values)})')
    return quantity.values[position]


def quantity_data(reading: object, quantity: Quantity, origin: str) -> Optional[DataWithAxes]:
    """A device's *reading* of *quantity* as data (see :func:`reading_to_data`). A discrete quantity's reading, a label,
    becomes its index into ``values``, the labels going with it as the :data:`DISCRETE_VALUES` extra attribute: data
    stays numeric (scannable, savable), and readers can still show the label."""
    if not is_discrete(quantity):
        return reading_to_data(reading, quantity.name, origin, quantity.units)
    index = quantity_value(quantity, reading)
    if index is None:
        return None
    dwa = DataRaw(quantity.name, data=[np.array([index])], labels=[quantity.name])
    dwa.add_extra_attribute(**{DISCRETE_VALUES: [str(value) for value in quantity.values]})
    dwa.origin = origin
    return dwa


def value_in_units(value: DataActuator | float, units: str) -> float:
    """*value* in *units*. Data without units is taken as in them, as a ``DAQ_Move`` does"""
    if isinstance(value, DataActuator):
        return value.value(units) if units and value.units else value.value()
    return float(value)


# ── The interface ────────────────────────────────────────────────────────────


class Source(QObject):
    """One device or one legacy module, reading and writing its channels (see the module's docstring)

    *names* are the source's own channel names; :meth:`key` turns one into the key the manager uses.
    """

    ownership_lost = Signal(list, str, str)  # (keys, previous owner, new owner): a forced takeover

    title: str = ''

    def __init__(self, hub: ChannelHub) -> None:
        super().__init__()
        self.hub = hub

    def key(self, name: str) -> str:
        raise NotImplementedError

    def read_step(self, names: list[str], on_done: ReadDone, owner: Optional[str] = None) -> None:
        """Read *names* once, together; *on_done(readings, missing)* is called exactly once"""
        raise NotImplementedError

    def write(self, name: str, value: DataActuator, on_done: WriteDone, on_failed: WriteFailed,
              mode: MoveType = MoveType.ABS, owner: Optional[str] = None) -> None:
        """Write the control *name*; *on_done(position)* once done, or *on_failed(message)*, exactly once"""
        raise NotImplementedError(f'{self.title}: {name} cannot be written')

    def claim(self, names: list[str], owner: str, force: bool = False) -> None:
        raise NotImplementedError

    def release(self, names: list[str], owner: str) -> None:
        raise NotImplementedError

    def owner_of(self, name: str) -> Optional[str]:
        raise NotImplementedError

    def dispose(self) -> None:
        """Stop following the device or module"""


# ── Native: a device ─────────────────────────────────────────────────────────


class DeviceSource(Source):
    """A Capabilities device, through its :class:`Controller`

    Parameters
    ----------
    controller: Controller
    title: str
        The device's title, the ``origin`` of its data and the first half of its keys.
    """

    def __init__(self, controller: Controller, title: str, hub: ChannelHub) -> None:
        super().__init__(hub)
        self.controller = controller
        self.title = title
        self._writes: dict[str, tuple[WriteDone, WriteFailed]] = {}  # the pending write of each control
        self._settled: dict[str, float] = {}  # where each control's last write settled
        controller.settled.connect(self._on_settled)
        controller.write_failed.connect(self._on_write_failed)
        controller.ownership_lost.connect(self._on_ownership_lost)
        capabilities = controller.capabilities
        self._listeners: list[Listener] = [  # every reading reaching the Controller, to the hub
            controller.listen(q.name, lambda reading, read_time, q=q: self._publish(q, reading, read_time),
                              policy='all')
            for q in capabilities.controls + capabilities.measurements]

    def _publish(self, quantity: Quantity, reading: object, read_time: float) -> None:
        dwa = quantity_data(reading, quantity, self.title)
        if dwa is not None:
            self.hub.publish(self.key(quantity.name), dwa, read_time, self.controller.owner_of(quantity.name))

    def key(self, name: str) -> str:
        return f'{self.title}/{name}'

    def quantity(self, name: str) -> Quantity:
        capabilities = self.controller.capabilities
        return next(q for q in capabilities.controls + capabilities.measurements if q.name == name)

    def read_step(self, names: list[str], on_done: ReadDone, owner: Optional[str] = None) -> None:
        if not names:
            on_done({}, {})
            return

        def done(readings: dict, missing: list) -> None:
            data, failed = {}, {name: 'no reading' for name in missing}
            for name, reading in readings.items():
                dwa = quantity_data(reading, self.quantity(name), self.title)
                if dwa is None:
                    failed[name] = 'not a number'
                else:
                    data[name] = dwa
            on_done(data, failed)

        try:
            self.controller.read_step(names, done, owner=owner)
        except (RuntimeError, ValueError) as e:  # closed, undeclared, or driven by another owner
            on_done({}, {name: str(e) for name in names})

    def write(self, name: str, value: DataActuator, on_done: WriteDone, on_failed: WriteFailed,
              mode: MoveType = MoveType.ABS, owner: Optional[str] = None) -> None:
        """A discrete control is written by index into its ``values``: its label goes to the device"""
        quantity = self.quantity(name)
        target = value_in_units(value, '' if is_discrete(quantity) else quantity.units)
        if mode == MoveType.REL:
            current = self._settled.get(name)
            if current is None:
                current = quantity_value(quantity, getattr(self.controller, quantity.readback or name))
            if current is None:
                on_failed(f'{self.key(name)}: no current value to move from, read it first')
                return
            target += current
        previous = self._writes.pop(name, None)
        if previous is not None:
            previous[1]('superseded by a new write')
        try:
            self.controller.write(name, label_at(quantity, target) if is_discrete(quantity) else target, owner=owner)
        except (RuntimeError, ValueError) as e:
            on_failed(str(e))
            return
        self._writes[name] = (on_done, on_failed)

    def _position(self, name: str, reading: object) -> DataActuator:
        quantity = self.quantity(name)
        value = quantity_value(quantity, reading)
        position = DataActuator(name, data=value if value is not None else 0., units=quantity.units, origin=self.title)
        if is_discrete(quantity):
            position.add_extra_attribute(**{DISCRETE_VALUES: [str(label) for label in quantity.values]})
        return position

    def _on_settled(self, name: str, reading: object) -> None:
        value = quantity_value(self.quantity(name), reading)
        if value is not None:
            self._settled[name] = value
        pending = self._writes.pop(name, None)
        if pending is not None:
            pending[0](self._position(name, reading))

    def _on_write_failed(self, name: str, message: str) -> None:
        pending = self._writes.pop(name, None)
        if pending is not None:
            pending[1](message)

    def claim(self, names: list[str], owner: str, force: bool = False) -> None:
        self.controller.claim(names, owner, force=force)

    def release(self, names: list[str], owner: str) -> None:
        self.controller.release(names, owner)

    def owner_of(self, name: str) -> Optional[str]:
        return self.controller.owner_of(name)

    def _on_ownership_lost(self, names: list, previous: str, owner: str) -> None:
        self.ownership_lost.emit([self.key(name) for name in names], previous, owner)

    def dispose(self) -> None:
        for listener in self._listeners:
            listener.close()
        self._listeners = []
        for signal, slot in ((self.controller.settled, self._on_settled),
                             (self.controller.write_failed, self._on_write_failed),
                             (self.controller.ownership_lost, self._on_ownership_lost)):
            try:
                signal.disconnect(slot)
            except (TypeError, RuntimeError):
                pass
        for _done, failed in self._writes.values():
            failed('the device was removed')
        self._writes.clear()


# ── Legacy: a DAQ_Move or a DAQ_Viewer ───────────────────────────────────────

# who claimed each legacy module, shared by every manager (extensions each have their own): {module: owner}
_legacy_owners: 'weakref.WeakKeyDictionary[QObject, str]' = weakref.WeakKeyDictionary()


class _LegacySource(Source):
    """What both legacy sources share: one module, one channel named by its title, claims only warned about"""

    def __init__(self, module, hub: ChannelHub) -> None:
        super().__init__(hub)
        self.module = module
        self.title = module.title

    def _publish(self, data) -> None:
        self.hub.publish(self.title, data, time.time(), _legacy_owners.get(self.module))

    def key(self, name: str) -> str:
        return self.title

    def claim(self, names: list[str], owner: str, force: bool = False) -> None:
        previous = _legacy_owners.get(self.module)
        if previous not in (None, owner):
            logger.warning(f'{self.title} is driven by {previous}, now also by {owner}: legacy modules are not '
                           f'protected, the two may interfere')
        _legacy_owners[self.module] = owner

    def release(self, names: list[str], owner: str) -> None:
        if _legacy_owners.get(self.module) == owner:
            del _legacy_owners[self.module]

    def owner_of(self, name: str) -> Optional[str]:
        return _legacy_owners.get(self.module)


class LegacyMoveSource(_LegacySource):
    """A ``DAQ_Move``: one control, moved through ``command_hardware``, done on ``move_done_signal`` only (never on
    ``current_value_signal``, which also fires while moving)"""

    def __init__(self, module: DAQ_Move, hub: ChannelHub) -> None:
        super().__init__(module, hub)
        self._pending: Optional[tuple[WriteDone, WriteFailed]] = None
        module.move_done_signal.connect(self._on_move_done)
        if hasattr(module, 'move_failed_signal'):  # not every actuator announces failures
            module.move_failed_signal.connect(self._on_move_failed)
        if hasattr(module, 'current_value_signal'):
            module.current_value_signal.connect(self._publish)

    def read_step(self, names: list[str], on_done: ReadDone, owner: Optional[str] = None) -> None:
        """Its current value, as last reported"""
        on_done({name: self.module.current_value for name in names}, {})

    def write(self, name: str, value: DataActuator, on_done: WriteDone, on_failed: WriteFailed,
              mode: MoveType = MoveType.ABS, owner: Optional[str] = None) -> None:
        if self._pending is not None:
            self._pending[1]('superseded by a new move')
        self._pending = (on_done, on_failed)
        command = ControlToHardwareMove.MOVE_REL if mode == MoveType.REL else ControlToHardwareMove.MOVE_ABS
        self.module.command_hardware.emit(ThreadCommand(command=command, attribute=[value, True]))

    def _on_move_done(self, position: DataActuator) -> None:
        self._publish(position)
        pending, self._pending = self._pending, None
        if pending is not None:
            pending[0](position)

    def _on_move_failed(self, _title: str, message: str) -> None:
        pending, self._pending = self._pending, None
        if pending is not None:
            pending[1](message)

    def dispose(self) -> None:
        _disconnect_from(self.module, 'move_done_signal', self._on_move_done)
        _disconnect_from(self.module, 'move_failed_signal', self._on_move_failed)
        _disconnect_from(self.module, 'current_value_signal', self._publish)
        if self._pending is not None:
            self._pending[1]('the module was removed')
            self._pending = None


class LegacyViewerSource(_LegacySource):
    """A ``DAQ_Viewer``, selected as a whole: one grab (with the module's own Naverage) answers with all its data"""

    def __init__(self, module: DAQ_Viewer, hub: ChannelHub) -> None:
        super().__init__(module, hub)
        self._pending: list[ReadDone] = []  # in request order: the next grab answers the first one
        module.grab_done_signal.connect(self._on_grab_done)

    def read_step(self, names: list[str], on_done: ReadDone, owner: Optional[str] = None,
                  naverage: Optional[int] = None, **grab_kwargs) -> None:
        """One grab, with the module's own Naverage unless *naverage*; *grab_kwargs* go with the grab command"""
        if not names:
            on_done({}, {})
            return
        self._pending.append(on_done)
        self.module.command_hardware.emit(ThreadCommand(
            ControlToHardwareViewer.SINGLE,
            dict(grab_kwargs, Naverage=naverage if naverage is not None else self.module.Naverage)))

    def forget(self, on_done: ReadDone) -> None:
        """A request that timed out: its grab, if it comes, will answer the next one"""
        if on_done in self._pending:
            self._pending.remove(on_done)

    def _on_grab_done(self, dte: DataToExport) -> None:
        self._publish(dte)
        if self._pending:
            self._pending.pop(0)({self.title: dte}, {})

    def dispose(self) -> None:
        _disconnect_from(self.module, 'grab_done_signal', self._on_grab_done)
        pending, self._pending = self._pending, []
        for on_done in pending:
            on_done({}, {self.title: 'the module was removed'})


def _disconnect(signal, slot) -> None:
    try:
        signal.disconnect(slot)
    except (TypeError, RuntimeError):
        pass


def _disconnect_from(module, signal_name: str, slot) -> None:
    """Disconnect *slot* from *module*'s signal, *module* possibly deleted already (its C++ part)"""
    try:
        _disconnect(getattr(module, signal_name), slot)
    except (RuntimeError, AttributeError):  # the module was deleted (its connections went with it), or has no such signal
        pass
