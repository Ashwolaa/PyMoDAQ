"""A Capabilities device in PyMoDAQ's data terms

A :class:`~pymodaq.control_modules.devices.controller.Controller` speaks the device's raw values, by bare quantity
name: a float in the quantity's units, a discrete control's label, whatever the plugin's ``read`` returns.
:class:`DataDevice` puts PyMoDAQ data on top of it, once, for everything that drives a device from outside its own
widgets (the extensions' sources, the modules of the compatibility shim, a script):

- a write takes a :class:`DataActuator` or a number, absolute or relative, in the quantity's units (data in other
  units is converted); a discrete control is written by index into its ``values``, its label going to the device;
- a step read answers with :class:`DataWithAxes`, named after the quantity, ``origin`` the device's title; a discrete
  quantity's reading is its index, the labels going with it as the :data:`DISCRETE_VALUES` extra attribute: data stays
  numeric (scannable, savable), and readers can still show the label.

Names stay the device's own (bare quantity names): keys like ``device/quantity`` belong to whoever lists several
devices. Ownership is the Controller's: every call takes the *owner* it passes on.
"""
from __future__ import annotations

import copy
from typing import TYPE_CHECKING, Callable, Optional

import numpy as np

from pymodaq_data.data import DataRaw, DataWithAxes

from pymodaq.control_modules.devices.capabilities import Domain, Quantity
from pymodaq.utils.data import DataActuator

if TYPE_CHECKING:
    from pymodaq.control_modules.devices.controller import Controller

__all__ = ['DISCRETE_VALUES', 'DataDevice', 'is_discrete', 'label_at', 'quantity_data', 'quantity_value',
           'reading_to_data', 'scalar_of', 'value_in_units']

DISCRETE_VALUES = 'discrete_values'  # the extra attribute holding a discrete quantity's labels, its data being an index

# (data, failed): {name: DataWithAxes}, {name: message}
ReadDone = Callable[[dict, dict], None]
WriteDone = Callable[[DataActuator], None]
WriteFailed = Callable[[str], None]


# ── Conversions ──────────────────────────────────────────────────────────────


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
    becomes its index into ``values``, the labels going with it as the :data:`DISCRETE_VALUES` extra attribute."""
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


# ── The device ───────────────────────────────────────────────────────────────



SUPERSEDED = 'superseded by a new write'  # why a pending write failed: a new one to the same control replaced it

class DataDevice:
    """A device's :class:`Controller` read and written in PyMoDAQ data

    Parameters
    ----------
    controller: Controller
    title: str
        The device's title: the ``origin`` of its data.

    Call :meth:`dispose` when done with it: it stops following the controller, and fails the writes still pending.
    """

    def __init__(self, controller: Controller, title: str) -> None:
        self.controller = controller
        self.title = title
        self._writes: dict[str, tuple[WriteDone, WriteFailed]] = {}  # the pending write of each control
        self._at: dict[str, float] = {}  # each control's last target, then where it settled
        controller.written.connect(self._on_written)
        controller.action_done.connect(self._on_action_done)
        controller.settled.connect(self._on_settled)
        controller.write_failed.connect(self._on_write_failed)

    # ── Quantities and data ──

    def quantity(self, name: str) -> Quantity:
        """The quantity declared as *name*. Raises ValueError if the device declares none"""
        try:
            return self.controller.capabilities.quantity(name)
        except ValueError:
            raise ValueError(f'{self.title} declares no quantity {name}') from None

    def labels(self, name: str) -> Optional[list[str]]:
        """A discrete quantity's labels, its positions being their indices; None for a continuous one"""
        quantity = self.quantity(name)
        return [str(value) for value in quantity.values] if is_discrete(quantity) else None

    def to_data(self, name: str, reading: object) -> Optional[DataWithAxes]:
        """*reading* of *name* as data (a discrete one's: its index, with the labels); None if it holds no number"""
        return quantity_data(reading, self.quantity(name), self.title)

    def value_of(self, name: str, reading: object) -> Optional[float]:
        """The number standing for *reading* of *name* (a discrete one's: its index); None if there is none"""
        return quantity_value(self.quantity(name), reading)

    def position(self, name: str, value: float) -> DataActuator:
        """*value* of the control *name* as a position: in its units, a discrete one's index with the labels"""
        quantity = self.quantity(name)
        position = DataActuator(name, data=value, units=quantity.units, origin=self.title)
        if is_discrete(quantity):
            position.add_extra_attribute(**{DISCRETE_VALUES: [str(label) for label in quantity.values]})
        return position

    def current_value(self, name: str) -> Optional[float]:
        """Where *name* is, or is going: where its last write settled, or its target while it moves; its last
        reading (its readback's, if it has one and it was read, else its own) if it was not written, was stopped or
        did not get there; None if none is known"""
        if name in self._at:
            return self._at[name]
        measured = self.measured_value(name)
        return measured if measured is not None else self.value_of(name, self.controller.last_value(name))

    def measured_value(self, name: str) -> Optional[float]:
        """Where the last reading of *name*'s readback says it is, even while it moves; None without a readback, or if
        it was not read"""
        readback = self.quantity(name).readback
        reading = self.controller.last_value(readback) if readback else None
        return self.value_of(name, reading) if reading is not None else None

    # ── Writes ──

    def target(self, name: str, value: DataActuator | float, relative: bool = False,
               from_reading: bool = False) -> object:
        """What writing *value* to *name* sends to the device: a number in its units, a discrete one's label.

        A *relative* one starts from :meth:`current_value`: while the control moves, its target, so that steps add up.
        With *from_reading*, it starts from :meth:`measured_value` if there is one: a feedback loop faster than the
        control would otherwise send its target far ahead of it.

        Raises ValueError for an index outside a discrete control's values, or for a relative move from an unknown
        position."""
        quantity = self.quantity(name)
        target = value_in_units(value, '' if is_discrete(quantity) else quantity.units)
        if relative:
            current = self.measured_value(name) if from_reading else None
            if current is None:
                current = self.current_value(name)
            if current is None:
                raise ValueError(f'{self.title}/{name}: no current value to move from, read it first')
            target += current
        return label_at(quantity, target) if is_discrete(quantity) else target

    def write_value(self, name: str, value: DataActuator | float, relative: bool = False,
                    owner: Optional[str] = None) -> None:
        """Write *value* to the control *name* (see :meth:`target`); the Controller's ``settled`` follows.

        Raises what :meth:`target` and :meth:`Controller.write` raise: the device closed, another owner driving the
        control, a value it can't take."""
        self.controller.write(name, self.target(name, value, relative), owner=owner)

    def write(self, name: str, value: DataActuator | float, on_done: WriteDone, on_failed: WriteFailed,
              relative: bool = False, owner: Optional[str] = None, from_reading: bool = False) -> None:
        """Write *value* to the control *name* (see :meth:`target`), then call *on_done* with its position once it
        settled, or *on_failed* with a message. Never raises: a refused write calls *on_failed*. A newer write to the same control
        fails the pending one; a write refused before reaching the device (an undeclared control, a value it can't
        take) leaves it pending."""
        try:
            target = self.target(name, value, relative, from_reading)
        except ValueError as e:
            on_failed(str(e))
            return
        previous = self._writes.pop(name, None)
        if previous is not None:
            previous[1](SUPERSEDED)
        try:
            self.controller.write(name, target, owner=owner)
        except (RuntimeError, ValueError) as e:  # closed, or driven by another owner
            on_failed(str(e))
            return
        self._writes[name] = (on_done, on_failed)

    def _on_written(self, name: str, value: object) -> None:
        target = self.value_of(name, value)
        if target is not None:
            self._at[name] = target

    def _on_action_done(self, name: str, action_name: str, _result: object) -> None:
        action = self.quantity(name).actions.get(action_name)
        if action is not None and action.interrupts:
            self._at.pop(name, None)  # stopped on its way

    def _on_settled(self, name: str, reading: object) -> None:
        value = self.value_of(name, reading)
        if value is not None:
            self._at[name] = value
        pending = self._writes.pop(name, None)
        if pending is not None:
            pending[0](self.position(name, value if value is not None else 0.))

    def _on_write_failed(self, name: str, message: str) -> None:
        self._at.pop(name, None)
        pending = self._writes.pop(name, None)
        if pending is not None:
            pending[1](message)

    # ── Reads ──

    def read_step(self, names: list[str], on_done: ReadDone, owner: Optional[str] = None) -> None:
        """Read *names* once, together, then call ``on_done(data, failed)``: ``{name: DataWithAxes}`` and
        ``{name: message}`` for those that gave no reading. Never raises: a refused read fails every name."""
        if not names:
            on_done({}, {})
            return

        def done(readings: dict, missing: list) -> None:
            data, failed = {}, {name: 'no reading' for name in missing}
            for name, reading in readings.items():
                dwa = self.to_data(name, reading)
                if dwa is None:
                    failed[name] = 'not a number'
                else:
                    data[name] = dwa
            on_done(data, failed)

        try:
            self.controller.read_step(names, done, owner=owner)
        except (RuntimeError, ValueError) as e:  # closed, undeclared, or driven by another owner
            on_done({}, {name: str(e) for name in names})

    def dispose(self, reason: str = 'the device was removed') -> None:
        """Stop following the controller; the writes still pending fail with *reason*"""
        for signal, slot in ((self.controller.written, self._on_written),
                             (self.controller.action_done, self._on_action_done),
                             (self.controller.settled, self._on_settled),
                             (self.controller.write_failed, self._on_write_failed)):
            try:
                signal.disconnect(slot)
            except (TypeError, RuntimeError):
                pass
        writes, self._writes = self._writes, {}
        for _done, failed in writes.values():
            failed(reason)

    def __repr__(self) -> str:
        return f'<DataDevice {self.title}>'
