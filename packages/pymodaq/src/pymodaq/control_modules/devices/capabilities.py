"""Hardware capability declarations for PyMoDAQ plugins, written in the pymeasure style.

A device declares its quantities as class attributes::

    class SpectrometerCamera:
        spectrum = measurement(units='counts', shape=(1024,))
        temperature = measurement(units='K')
        exposure = control(units='ms', lo=1, hi=1000, epsilon=0.1)
        trigger = control(values=['internal', 'external'])

The attribute name is the quantity's name, which is the channel name used by
``read`` and ``write``.

Two independent properties describe a quantity:

- **access**: :attr:`Access.MEASUREMENT` (read only) or :attr:`Access.CONTROL` (read and write).
- **domain**: :attr:`Domain.CONTINUOUS` (a range, with optional limits and settling tolerance) or
  :attr:`Domain.DISCRETE` (a finite list of ``values``).

Either access can have either domain: a discrete measurement is a status readback.
"""
from __future__ import annotations

import copy
import numbers
import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field, replace
from enum import Enum
from typing import Any, Callable

import numpy as np

from pymodaq_data import Unit
from pymodaq_data.data import DataDim, DataRaw
from pymodaq.control_modules.devices.instrument_paths import InstrumentPath, instrument
from pymodaq.control_modules.devices.setting_domain import (
    count_param_entries, derive_setting_domain, find_param_entry, follow_setting, in_domain, param_resolves_a_domain,
    quantity_backed_by)


__all__ = [
    'Access',
    'Domain',
    'Quantity',
    'Capabilities',
    'STORED',
    'Action',
    'apply_write',
    'check_device_class',
    'store_pushed_readings',
    'measurement',
    'control',
    'instrument',
    'quantity_backed_by',
    'row_channels',
    'toolbar_widgets',
    'UI_WIDGETS',
]


class Access(str, Enum):
    """Whether a quantity can be written."""

    MEASUREMENT = 'measurement'
    CONTROL = 'control'


class Domain(str, Enum):
    """What values a quantity can take."""

    CONTINUOUS = 'continuous'
    DISCRETE = 'discrete'


class _Stored:
    """The type of :data:`STORED`: a marker, deliberately not a string (a string ``get=`` is a
    method name)."""

    def __repr__(self) -> str:
        return 'STORED'


STORED = _Stored()
"""``control(get=STORED)``: answer a read with the last value written, ``plugin.<name>``.

No device access happens: the value is the last command sent, not what the device reports. Right
for a control the device applies exactly and immediately; for one it rounds, clamps or applies with
a delay, read the device instead (``get=``/``read()``) or declare a ``readback=``.
"""

_IDENTIFIER = re.compile(r'^[A-Za-z_][A-Za-z0-9_]*$')

UI_WIDGETS = frozenset({
    'value', 'stop', 'show_controls', 'selector', 'label',
    'read', 'show_graph', 'snap', 'grab', 'save', 'history', 'slider',
})

# single-representation overrides: default widget -> the one alternative widget= may ask for instead.
# a two-valued discrete control's selector (a dropdown) is the only case so far; grows by one entry if
# a second one ever shows up, rather than a general mechanism built ahead of a second need.
_WIDGET_OVERRIDES = {'selector': 'toggle'}

_DEFAULT_WIDGETS = {
    (Access.CONTROL, Domain.CONTINUOUS): ('value', 'show_controls'),
    (Access.CONTROL, Domain.DISCRETE): ('selector',),
    (Access.MEASUREMENT, Domain.DISCRETE): ('label', 'grab'),
    (Access.MEASUREMENT, Domain.CONTINUOUS, 'scalar'): ('read', 'grab', 'show_graph'),
    (Access.MEASUREMENT, Domain.CONTINUOUS, 'array'): ('snap', 'grab', 'show_graph', 'save'),
}


@dataclass
class Action:
    """A quantity's one declared action: a callback, and how its button looks.

    ``icon`` is passed straight through to the GUI's own icon resolution
    (:func:`pymodaq_gui.utils.styling.create_icon`), so anything it accepts works here too: a Material
    icon name, a path to a png, a registered icon, a Qt theme icon, or a standard pixmap name. Left
    blank, the button shows text only. ``label`` defaults to the action's name, title-cased.

    ``opts`` reaches ``add_action`` directly for anything ``icon``/``label``/``checkable`` don't cover
    (e.g. ``icon_color``, ``icon_checked``, ``rotate``), without this class needing a field for every
    one of its keyword arguments.

    ``checkable=True`` makes the button stay pressed between clicks (e.g. a hardware dark-reference
    toggle, on until clicked again) instead of firing once (e.g. a one-shot calibration). The callback
    then takes the button's new checked state as a second argument, ``callback(plugin, checked)``,
    instead of just ``callback(plugin)`` - the plugin is never left to infer which way a checkable
    action just flipped.

    ``button=False`` registers the action (still callable through ``run_action``, scripting, or
    another trigger such as a ``merge_into`` row) without building a toolbar button for it - for an
    action you don't want cluttering a row but still want reachable. This is the action's own knob for
    that, separate from ``ui_add``/``ui_remove``: those only ever suppress or add a widget the
    declaration would otherwise get for free (see :func:`toolbar_widgets`), and an action is never one
    of those - you only get it by declaring it, so "declared but buttonless" belongs here, not there.

    ``interrupts=True`` means a successful run resolves any write still in flight for this control
    (pending, settling, or unanswered) - not just one named ``'stop'``. ``stop=`` sets it automatically.

    ``actions={'home': callback}`` is shorthand for ``actions={'home': Action(callback)}``. A string
    callback names a method of the plugin, called with the same arguments: ``'_home'`` is
    ``lambda plugin: plugin._home()`` (``plugin._home(checked)`` for a checkable action).
    """

    callback: Callable | str
    icon: str = ''
    label: str = ''
    checkable: bool = False
    button: bool = True
    interrupts: bool = False
    opts: dict = field(default_factory=dict)


def toolbar_widgets(quantity: 'Quantity') -> list[str]:
    """Widgets for a channel group: the defaults of the existing modules, adjusted by the declaration.

    Three different things can change this list, each through its own, single-purpose knob - not one
    shared mechanism wearing three hats:

    - The **representation** - how this quantity's value is shown/edited (``value``, ``selector``,
      ``toggle``, ``label``, ``read``/``snap``) - is exactly one widget, chosen for you from
      ``(access, domain)``. ``widget=`` (see :func:`control`) substitutes a supported alternative for
      it outright; there is nothing to add or remove, since there is only ever one at a time.
    - **Companion views** - ``slider``, ``show_graph``, ``save``, ``history``, ``show_controls`` - are
      additive and synced to the same value, never a replacement for the representation above.
      ``ui_add``/``ui_remove`` are for exactly this: suppressing or adding one of these, never a
      representation and never an action (see below) - a widget this declaration would otherwise get,
      or not get, for free.
    - **Actions** (``actions``/``stop``) aren't a representation of a value at all - they're
      device-specific commands (e.g. a motor axis's stop, or a spectrum's background capture), so they
      never default: a button only appears once the quantity declares one, and a measurement can
      declare one just as a control can - nothing about firing a callback requires a value to write.
      Whether a *declared* action gets a button is the action's own ``button=`` (see :class:`Action`),
      not ``ui_remove`` - you only have the action because you asked for it, so "declared but
      buttonless" belongs where it's declared, not in the same knob that suppresses a free default.
    """
    if quantity.access is Access.MEASUREMENT and quantity.domain is Domain.CONTINUOUS:
        scalar = quantity.dim is DataDim.Data0D
        defaults = _DEFAULT_WIDGETS[(Access.MEASUREMENT, Domain.CONTINUOUS, 'scalar' if scalar else 'array')]
    else:
        defaults = _DEFAULT_WIDGETS[(quantity.access, quantity.domain)]
    if quantity.widget is not None:
        defaults = tuple(quantity.widget if w in _WIDGET_OVERRIDES else w for w in defaults)
    widgets = [w for w in defaults if w not in quantity.ui_remove]
    widgets += [w for w in quantity.ui_add if w not in widgets]
    if 'read' in widgets and 'snap' in widgets:
        raise ValueError(
            f'{quantity.name!r}: read and snap are the same one-shot representation (scalar vs '
            f'array), never both at once - pick the one matching this quantity\'s shape')
    for name, action in quantity.actions.items():
        if action.button and name not in widgets:
            widgets.append(name)
    return widgets


class Quantity:
    """A declared readable (and possibly settable) quantity.

    Created by :func:`measurement` or :func:`control` and assigned as a class attribute,
    which sets :attr:`name`.  Limits, tolerance and ``values`` are validated on construction.
    """

    def __init__(
        self,
        access: Access,
        *,
        units: str = '',
        label: str = '',
        dtype: str = 'float64',
        shape: tuple[int | None, ...] = (1,),
        lo: float | None = None,
        hi: float | None = None,
        epsilon: float = 0.0,
        values: tuple | list = (),
        docs: str = '',
        ui_add: tuple | list = (),
        ui_remove: tuple | list = (),
        widget: str | None = None,
        widget_class: type | None = None,
        push: bool = False,
        readback: bool | str = False,
        get: Callable[[Any], Any] | _Stored | str | None = None,
        set: Callable[[Any, Any], None] | str | None = None,
        pre_set: Callable[[Any, Any], None] | str | None = None,
        post_set: Callable[[Any, Any], None] | str | None = None,
        stop: Callable[[Any], None] | str | None = None,
        actions: dict[str, Callable | str | Action] | None = None,
        merge_into: str | None = None,
        setting: str | None = None,
        timeout: float | None = None,
        settle_timeout: float | None = None,
    ) -> None:
        self.access = Access(access)
        self.units = units
        self._label = label  # '' leaves it to the name, see the label property
        self.dtype = dtype
        self.shape = _shape_of(shape)
        self.lo = lo
        self.hi = hi
        self.epsilon = float(epsilon)
        self.values = list(values)
        self.docs = docs
        self.ui_add = tuple(ui_add)
        self.ui_remove = tuple(ui_remove)
        # None: the default representation for (access, domain). Otherwise, the one alternative
        # representation to substitute for it - see _WIDGET_OVERRIDES and toolbar_widgets.
        self.widget = widget
        # None: the representation's own default Qt class. Otherwise, a class DeviceWindow builds
        # instead - see control()'s docstring for why this isn't checked here.
        self.widget_class = widget_class
        self.push = bool(push)
        # True, or the name of the measurement that reports the device's actual value; resolved by Capabilities
        self.readback = readback
        # An explicit (self) -> value getter / (self, value) -> None setter, read()/write() otherwise
        self.get = get
        self.set = set
        # Optional hooks around a write that otherwise needs nothing but storing the value: pre_set
        # runs first (raise to reject, same as set=/write() raising); the value is then stored as
        # plugin.<name> - always, for every control, regardless of set=/write()/neither, see
        # DeviceThread.request_write; post_set runs after, so it can rely on plugin.<name> already
        # holding the new value. Mutually exclusive with set=, the escape hatch for a control that
        # needs to replace this whole shape instead of just hooking into it.
        self.pre_set = pre_set
        self.post_set = post_set
        # Named actions, each its own button in this control's own row (see Action).
        self.actions: dict[str, Action] = {
            name: value if isinstance(value, Action) else Action(callback=value)
            for name, value in (actions or {}).items()
        }
        if stop is not None:
            if self.access is not Access.CONTROL:
                raise ValueError('only a control can have a stop callback')
            self.actions.setdefault(
                'stop', Action(callback=stop, icon='stop_circle', label='Stop', interrupts=True))
        # The name of another control whose own row this one's two values render into, as a checkable
        # action, instead of this control getting a row of its own (e.g. an axis's enable button, right
        # next to its move controls). Resolved against the sibling controls by Capabilities.
        self.merge_into = merge_into
        # Name of a param in the plugin's own settings tree this value lives in, instead of a
        # plugin attribute - its domain is derived by Capabilities, its reads and writes go to the
        # settings tree (see measurement()/control()).
        # Mutual-exclusivity checks live there too, against the raw kwargs, not here: this
        # constructor also runs for Quantity.from_dict()'s reconstruction, which passes the
        # already-derived domain alongside setting= at once.
        self.setting = setting
        # Seconds this quantity's reads and writes may take (settle_timeout: a control's settle
        # wait), instead of the [device_window] config defaults; None keeps the default.
        self.timeout = None if timeout is None else float(timeout)
        self.settle_timeout = None if settle_timeout is None else float(settle_timeout)
        self.name: str | None = None
        self._validate()

    def _validate(self) -> None:
        if any(dim is not None and dim < 1 for dim in self.shape):
            raise ValueError(f'shape dimensions must be positive or None, got {self.shape}')
        if self.values and (self.lo is not None or self.hi is not None or self.epsilon != 0.0):
            raise ValueError('a quantity has either values (discrete) or lo/hi/epsilon (continuous), not both')
        if self.lo is not None and self.hi is not None and self.lo > self.hi:
            raise ValueError(f'lo ({self.lo}) is greater than hi ({self.hi})')
        for keyword in ('get', 'set', 'pre_set', 'post_set'):
            value = getattr(self, keyword)
            if not (value is None or isinstance(value, str) or callable(value)
                    or (keyword == 'get' and value is STORED)):
                accepted = 'a callable, a method name or STORED' if keyword == 'get' else 'a callable or a method name'
                raise ValueError(f'{keyword}= must be {accepted}, got {value!r}')
        for name, action in self.actions.items():
            if not (isinstance(action.callback, str) or callable(action.callback)):
                raise ValueError(f'action {name!r}: the callback must be a callable or a method name, '
                                 f'got {action.callback!r}')
        if self.get is STORED and self.access is not Access.CONTROL:
            raise ValueError(
                'get=STORED is only for a control: nothing writes a measurement, so nothing stores '
                'its value - use get=<callable or method name>, read(), or push=True')
        if self.readback and self.access is not Access.CONTROL:
            raise ValueError('only a control can have a readback')
        if self.set is not None and self.access is not Access.CONTROL:
            raise ValueError('only a control can have a set callback')
        if (self.pre_set is not None or self.post_set is not None) and self.access is not Access.CONTROL:
            raise ValueError('only a control can have a pre_set/post_set hook')
        if (self.pre_set is not None or self.post_set is not None) and self.set is not None:
            raise ValueError('a control cannot have both pre_set=/post_set= and a set callback: pick one')
        if self.push and self.access is not Access.MEASUREMENT:
            raise ValueError('only a measurement can be pushed by the plugin')
        if self.access is not Access.CONTROL and any(action.interrupts for action in self.actions.values()):
            raise ValueError(
                'only a control can have an interrupts=True action - a measurement has no write to interrupt')
        if self.epsilon < 0:
            raise ValueError(f'epsilon must be non-negative, got {self.epsilon}')
        for keyword in ('timeout', 'settle_timeout'):
            value = getattr(self, keyword)
            if value is not None and not value > 0:
                raise ValueError(f'{keyword}= must be a positive number of seconds, got {value}')
        if self.settle_timeout is not None and self.access is not Access.CONTROL:
            raise ValueError('only a control settles: settle_timeout= is for control()')
        unknown = (set(self.ui_add) | set(self.ui_remove)) - UI_WIDGETS
        if unknown:
            raise ValueError(f'unknown widgets: {sorted(unknown)}; allowed: {sorted(UI_WIDGETS)}')
        if self.widget is not None:
            if self.access is not Access.CONTROL or len(self.values) != 2:
                raise ValueError("widget= only overrides a two-valued discrete control's representation")
            if self.widget != 'toggle':
                raise ValueError(
                    f"widget={self.widget!r}: 'toggle' is the only supported override, "
                    f"replacing the default 'selector'"
                )
        if self.widget_class is not None:
            if self.access is not Access.CONTROL:
                raise ValueError('only a control has a representation widget to override with widget_class')
            if not isinstance(self.widget_class, type):
                raise ValueError(f'widget_class must be a class, got {self.widget_class!r}')
        if self.merge_into is not None:
            if self.access is not Access.CONTROL:
                raise ValueError('only a control can be merged into another row')
            if len(self.values) != 2:
                raise ValueError(f'a control merged into another row needs exactly two values, got {self.values}')

    def __set_name__(self, owner: type, name: str) -> None:
        if not _IDENTIFIER.match(name):
            raise ValueError(f'{owner.__name__}.{name}: quantity names must be identifiers')
        self.name = name

    def __get__(self, instance: Any, owner: type | None = None) -> Any:
        """Makes every quantity an attribute of the plugin: ``plugin.position`` is the last value written
        (by :func:`apply_write`, before the hardware confirms it) or pushed.
        It is not read from the hardware: ``get=STORED`` answers a read with it, for a device that cannot
        read a value back. Class-level access (``Plugin.position``) returns the declaration
        itself, which is what ``Capabilities.from_device`` collects.

        Unconditional, for every quantity: a never-written ``plugin.<name>`` returns ``None``, never
        the declaration object, so a plugin doesn't have to initialize every quantity first.
        """
        if instance is None:
            return self
        return instance.__dict__.get(self.name)

    def __set__(self, instance: Any, value: Any) -> None:
        instance.__dict__[self.name] = value

    def copy(self) -> 'Quantity':
        """A copy to resolve or change without touching this one (a declaration, or a quantity handed out)"""
        duplicate = copy.copy(self)
        duplicate.values = list(self.values)
        duplicate.actions = dict(self.actions)
        return duplicate

    @property
    def label(self) -> str:
        """The text naming the quantity to the user: the label it was given, else its name made readable
        (``heater_output``: "Heater output")."""
        return self._label or (self.name or '').replace('_', ' ').capitalize()

    @label.setter
    def label(self, label: str) -> None:
        self._label = label

    @property
    def domain(self) -> Domain:
        return Domain.DISCRETE if self.values else Domain.CONTINUOUS

    @property
    def dim(self) -> DataDim:
        """The PyMoDAQ dimensionality of this quantity's readings, from :attr:`shape`.

        ``(1,)`` is ``Data0D``, any other one-dimensional shape ``Data1D``, a two-dimensional one
        ``Data2D``, anything more ``DataND`` - the same split as ``DataDim.from_data_array``.
        """
        if len(self.shape) == 1:
            return DataDim.Data0D if self.shape[0] == 1 else DataDim.Data1D
        return DataDim.Data2D if len(self.shape) == 2 else DataDim.DataND

    def __repr__(self) -> str:
        return f'Quantity({self.name!r}, access={self.access.value!r}, domain={self.domain.value!r})'

    def to_dict(self) -> dict:
        """Serialize to a JSON-compatible dict."""
        return {
            'name': self.name,
            'access': self.access.value,
            'domain': self.domain.value,
            'units': self.units,
            'label': self._label,
            'readback': self.readback,
            'merge_into': self.merge_into,
            'dtype': self.dtype,
            'shape': list(self.shape),
            'lo': self.lo,
            'hi': self.hi,
            'epsilon': self.epsilon,
            'values': list(self.values),
            'docs': self.docs,
            'ui_add': list(self.ui_add),
            'ui_remove': list(self.ui_remove),
            'widget': self.widget,
            'push': self.push,
            'setting': self.setting,
            'timeout': self.timeout,
            'settle_timeout': self.settle_timeout,
        }

    @classmethod
    def from_dict(cls, d: dict) -> Quantity:
        """Rebuild a quantity from a dict produced by :meth:`to_dict`."""
        quantity = cls(
            Access(d['access']),
            units=d.get('units', ''),
            label=d.get('label', ''),
            readback=d.get('readback', False),
            merge_into=d.get('merge_into'),
            dtype=d.get('dtype', 'float64'),
            shape=tuple(d.get('shape', (1,))),
            lo=d.get('lo'),
            hi=d.get('hi'),
            epsilon=d.get('epsilon', 0.0),
            values=d.get('values', []),
            docs=d.get('docs', ''),
            ui_add=d.get('ui_add', []),
            ui_remove=d.get('ui_remove', []),
            widget=d.get('widget'),
            push=d.get('push', False),
            setting=d.get('setting'),
            timeout=d.get('timeout'),
            settle_timeout=d.get('settle_timeout'),
        )
        quantity.name = d['name']
        return quantity


def measurement(
    source: Any = None,
    /,
    *,
    units: str = '',
    label: str = '',
    dtype: str = 'float64',
    shape: tuple[int | None, ...] = (1,),
    values: tuple | list = (),
    docs: str = '',
    ui_add: tuple | list = (),
    ui_remove: tuple | list = (),
    push: bool = False,
    get: Callable[[Any], Any] | str | None = None,
    actions: dict[str, Callable | str | Action] | None = None,
    setting: str | None = None,
    timeout: float | None = None,
) -> Quantity:
    """Declare a read-only quantity: a sensor reading, a detector channel, a status.

    *source*, the only positional argument, is a property of the device's instrument, named by a path:
    ``measurement(controller.output_1.output, units='%')`` with ``controller = instrument(Driver)`` in
    the class body. It answers the reads (``get=`` and ``setting=`` cannot be given with it), and a
    pymeasure property also gives its ``values`` and ``docs``; see
    :mod:`~pymodaq.control_modules.devices.instrument_paths` and :func:`control`.

    *source* can also be several paths, readings that belong together: an iterable
    (``[controller.input_A.kelvin, controller.input_B.kelvin]``) or a dict naming each one
    (``{'sample': controller.input_A.kelvin, ...}``). In a comprehension, the class body's names
    (``controller``) are only seen in the first ``for`` clause, as anywhere in Python:
    ``[channel.kelvin for channel in (controller.input_A, controller.input_B)]`` works,
    ``[getattr(controller, name).kelvin for name in names]`` does not. A read reads them one after the other and
    returns one ``DataRaw``, one array per path, shown as one curve each on one plot. The curves are
    labelled by the dict's keys, otherwise by where the paths differ (``input_A``, ``input_B``). All share
    ``units``; a group is continuous, so ``values=`` cannot be given with it, and it is read on its own,
    not through ``read()``. Readings that share a query, or that settings choose, still belong in
    ``read()``.

    ``push=True`` means the plugin sends its readings with ``push_reading`` instead of being polled.

    ``setting=<name>`` means this quantity's value lives in the plugin's own settings tree, at the
    entry named *name* (found by leaf name - see ``devices/README.md``, "setting="), instead of a
    plugin attribute; ``DeviceThread`` reads the ``Parameter`` directly, so ``get=`` isn't needed
    and raises if given. Also implies ``push=True`` - the settings-tree listener already fires on
    every real change - so an explicit ``push=`` alongside it raises too.

    ``get``, when given, answers a read of this quantity on its own: ``get(plugin)`` returns the value,
    instead of going through ``read(names)``. A single-channel read (Read, Snap, a one-shot
    subscription) always uses it. A periodic read groups it with other channels sharing the same period
    only for channels without their own ``get``; channels with one are read individually, so declaring
    it opts a channel out of the plugin's batching.

    A string is sugar for calling a plugin method: ``get='_read_temperature'`` is
    ``lambda plugin: plugin._read_temperature()``, called with no arguments. Still needs a real
    callback (or ``read()``) for anything needing more than one plain call - a value built from
    several internal pieces, or one taking an argument of its own. :data:`STORED` is rejected here: a
    measurement is never written, so nothing stores its value.

    What ``get``/``read`` return is normally a plain array or scalar, which ``DeviceWindow`` wraps
    into a single-array, single-label :class:`~pymodaq_data.data.DataWithAxes` on the way to the
    viewer. Either may instead return an already-built ``DataWithAxes``/``DataRaw`` directly - e.g.
    ``DataRaw(name, data=[ch_a, ch_b], labels=['ch_a', 'ch_b'])`` for two channels a spectrometer
    reports together, shown as two labeled curves sharing one plot and legend instead of one dock
    per channel. Nothing is declared here for this: the plotted shape (how many arrays, their
    labels, real axes if any) is exactly whatever the plugin's own return value says, the same way
    ``read()``'s ``DataToExport`` already works - not a separate keyword that would just have to
    repeat what the return value already carries. ``shape`` still describes the single-curve default
    case, used to pick the right dock before the first reading ever arrives.

    ``shape`` is a tuple of sizes, ``None`` for a size not known in advance: ``(1,)`` (the default)
    for a scalar, ``(1024,)`` or ``(None,)`` for a spectrum, ``(480, 640)`` for an image. Only the
    number of dimensions is used so far (see :attr:`Quantity.dim`).

    ``actions`` adds a button per entry, same as on :func:`control` (see there for the full shape,
    including ``checkable`` and ``button=False``): a measurement can trigger a plugin-side operation
    just as a control can - e.g. a spectrum measurement's one-shot background capture, or a genuine
    hardware toggle such as a firmware dark-reference mode - there is nothing write-specific about an
    action, it needs no value of its own to write.

    ``timeout`` is how many seconds a read of this quantity may take before it fails, instead of
    the ``read_timeout_s`` config default: e.g. ``timeout=10`` for a camera with long exposures.
    """
    group = None
    if source is not None and _is_group(source):
        group = _GroupReading(source, get=get, setting=setting, values=values)
        get = group
    elif source is not None:
        bound = _from_instrument(source, Access.MEASUREMENT, get=get, setting=setting, values=values, docs=docs)
        get, values, docs = bound['get'], bound['values'], bound['docs']
    if setting is not None:
        if get is not None:
            raise ValueError('setting= and get= are mutually exclusive: setting= already answers a read')
        if push:
            raise ValueError('setting= already implies push=True; giving both is redundant')
        if values:
            raise ValueError('setting= is mutually exclusive with values=: its domain is derived '
                             'from the matching settings entry, never declared twice')
    quantity = Quantity(Access.MEASUREMENT, units=units, label=label, dtype=dtype, shape=shape,
                        values=values, docs=docs, ui_add=ui_add, ui_remove=ui_remove,
                        push=push or setting is not None, get=get, actions=actions, setting=setting,
                        timeout=timeout)
    if group is not None:
        group.quantity = quantity  # its name and units, known once the class body assigns it
    return quantity


def control(
    source: Any = None,
    /,
    *,
    units: str = '',
    label: str = '',
    lo: float | None = None,
    hi: float | None = None,
    epsilon: float = 0.0,
    values: tuple | list = (),
    docs: str = '',
    ui_add: tuple | list = (),
    ui_remove: tuple | list = (),
    widget: str | None = None,
    widget_class: type | None = None,
    readback: bool | str = False,
    get: Callable[[Any], Any] | _Stored | str | None = None,
    set: Callable[[Any, Any], None] | str | None = None,
    pre_set: Callable[[Any, Any], None] | str | None = None,
    post_set: Callable[[Any, Any], None] | str | None = None,
    stop: Callable[[Any], None] | str | None = None,
    actions: dict[str, Callable | str | Action] | None = None,
    merge_into: str | None = None,
    setting: str | None = None,
    timeout: float | None = None,
    settle_timeout: float | None = None,
) -> Quantity:
    """Declare a readable and writable quantity: a target, with the device's actual value as a readback.

    *source*, the only positional argument, is a property of the device's instrument, named by a path:
    ``control(controller.output_1.setpoint, units='K')`` with ``controller = instrument(Driver)`` in the
    class body (see :mod:`~pymodaq.control_modules.devices.instrument_paths`). It answers the reads and
    the writes, so ``get=``/``set=``/``pre_set=``/``post_set=``/``setting=`` cannot be given with it, and
    a read-only property raises. A write-only one (pymeasure's ``setting()``) is read as with
    ``get=STORED``: the last value written. A pymeasure property also gives what it declares: ``values`` (a
    ``map_values`` dict or a discrete-set validator), ``lo``/``hi`` (a range validator) and ``docs``.
    As with ``setting=``, a domain is declared once: ``values=``/``lo=``/``hi=`` raise when the property
    declares them, and are declared as usual when it does not; an explicit ``docs=`` wins. A method of
    the instrument is not a source: name it with ``get=controller.get_x``/``set=controller.set_x``.

    ``lo``, ``hi`` and ``epsilon`` describe a continuous range (``epsilon`` is the settling tolerance: see ``readback``).
    ``values`` describes a discrete set instead.

    ``widget`` substitutes the one alternative representation for the default a two-valued discrete
    control otherwise gets: ``'toggle'`` in place of the usual dropdown ``selector``, for a control
    whose two values read better as on/off than as a labelled list (e.g. ``values=['disabled',
    'enabled']``). It replaces the default outright, rather than adding alongside it - unlike
    ``ui_add``/``ui_remove`` below, which are for additive companion widgets, never the representation
    itself. A row has one representation and any number of companions: ``widget='toggle'`` shows a
    toggle *instead of* the dropdown; ``ui_add=('slider',)`` shows a slider *next to* the spinbox, which
    stays.

    ``widget_class`` substitutes the Qt class :mod:`~pymodaq.control_modules.devices.gui.device_window` builds for
    this control's representation (the ``value`` spinbox, or the ``selector``/``toggle`` a discrete
    control gets) - e.g. a styled ``QDoubleSpinBox`` subclass, or a custom-painted slider-like widget
    for a two-valued control. Not checked here: this module stays Qt-free on purpose (see
    :mod:`~pymodaq.control_modules.devices.controller`'s own "no GUI" boundary), and a Qt *property*'s name
    doesn't always match its Python getter method (``QPushButton``'s ``checked`` property reads through
    ``isChecked()``, not ``checked()``), so there's nothing reliable to check without an actual Qt
    instance in hand. The real compatibility check - does the class actually expose the property and
    signal the representation needs - happens where Qt is already in scope, when
    :mod:`~pymodaq.control_modules.devices.gui.device_window` builds the widget. Not serialized (a live class
    reference, same as ``get``/``set``/``actions``). A ``slider`` companion widget (``ui_add=('slider',)``)
    isn't covered by this yet - it's a different slot from the representation, an easy follow-up with
    the same mechanism once something needs it.

    ``get`` and ``set`` answer a read or a write of this quantity directly: ``get(plugin)`` returns the
    value, ``set(plugin, value)`` applies it, instead of ``read``/``write``. See :func:`measurement` for
    how ``get`` interacts with periodic batching. ``get=STORED`` (:data:`STORED`) answers the read from
    ``plugin.<name>``, the value the write side below stores: the last command sent, with no device
    access - right only for a control the device applies exactly and immediately.

    A write is never only ``write()``/``set()``, though: whichever of ``set`` or ``write()`` actually
    applies the value (if either does - see below), the device thread then always stores it as
    ``plugin.<name>`` too - live immediately, thanks to ``Quantity.__get__``/``__set__``, no
    ``__init__`` assignment needed, so ``plugin.position = 15`` then ``print(plugin.position)`` just
    works. A control declaring none of ``set``/``pre_set``/``post_set`` and backed by no ``write()``
    method needs nothing else at all: the value is stored and nothing more happens, the "just an
    attribute" case. ``write()`` itself is only called when the plugin actually defines it; a plugin
    with nothing left for it to do can simply not define it.

    ``pre_set``/``post_set`` hook into that same write, for the common case that needs a little more
    than plain storage but not a whole ``set=``/``write()`` of its own: ``pre_set(plugin, value)`` runs
    first - raise to reject the write (``write_failed``, same as ``set``/``write()`` raising would);
    ``post_set(plugin, value)`` runs after the value has already been stored, for a side effect that
    can rely on ``plugin.<name>`` already holding it (e.g. turning another setting off above some
    threshold). Either may be given alone. Mutually exclusive with ``set``, which replaces this shape
    entirely instead of hooking into it - needed for a control whose write does something the stored
    value alone can't express (e.g. storing under a different name), or one that must share a single
    hardware transaction with other channels.

    A string on ``get``/``set``/``pre_set``/``post_set`` is sugar for calling a plugin method by name
    instead of writing a lambda that does nothing but forward to it: ``post_set='_clamp_averaging'``
    is ``lambda plugin, value: plugin._clamp_averaging(value)``; ``get``'s string form takes no
    argument instead (``getattr(plugin, name)()``), same as its own string form on :func:`measurement`.
    Still needs a real callback for anything the method call alone doesn't cover - a different
    argument shape, or logic that belongs inline rather than behind a named method.

    ``readback`` declares the measurement that reports the actual value, which the GUI shows in the same row.
    ``True`` names it ``<name>_readback``: a measurement of that name is used if declared; otherwise,
    if a settings entry of that name exists, it is auto-created as ``setting=<name>`` (see below);
    otherwise it is created with the units, shape and values of the control, and answered through
    ``read()`` (see :func:`_readback_of`). A string must name a declared measurement or a settings
    entry (a ``ValueError`` otherwise, so a typo is caught when the device class is collected). It
    never reuses the control's own ``get``: a readback reports what the device does, and a control
    with no settling lag needs no readback.

    ``setting=<name>`` means this control's value - read and write - lives in that settings entry
    instead of a plugin attribute: a toolbar write, a Settings-dock edit, or the plugin changing it
    internally all keep each other in sync (see ``devices/README.md``, "setting="). Mutually
    exclusive with ``get=``/``set=``/``pre_set=``/``post_set=``/``values=``/``lo=``/``hi=`` - fully
    derived from the entry's own type and limits. Can still have a real ``readback=``/``epsilon=``:
    the setpoint's storage and the device's physical response lag are unrelated.

    ``actions`` adds a button per entry, named after its key, calling ``callback(plugin)``: opt-in,
    for the controls that need one (e.g. a motor axis) - the same kwarg exists on :func:`measurement`
    too, for an action with nothing to write (e.g. a spectrum's background capture). A value can be a
    bare callback (label: the key, title-cased), or an :class:`Action` for an icon, a different label,
    ``checkable=True`` (the callback then also takes the button's new state,
    ``callback(plugin, checked)``), and/or ``button=False`` to register the action without a toolbar
    button for it. ``stop=`` is shorthand for a conventionally-iconed ``'stop'`` entry in ``actions``;
    both may be given together. A string callback, on ``stop=`` as in ``actions``, names a plugin
    method, as on ``get``/``set``: ``stop='_stop'`` is ``lambda plugin: plugin._stop()``. With
    ``readback`` and ``epsilon`` set, a write's pending state also waits for the readback to settle, so ``stop`` has something meaningful to interrupt - see
    ``control_modules/devices/README.md`` (sections 13 and 16) for the full
    action/settle/LED interaction and why only ``stop`` clears a pending row.

    ``merge_into`` folds this control into another quantity's own row (a control's or a measurement's)
    as a checkable action, instead of giving it a row of its own - e.g. an axis's enable button next to
    its move controls. Needs exactly two ``values``, the same requirement as ``widget='toggle'`` above;
    still dispatches through the normal write path, only where it is drawn changes. See
    ``control_modules/devices/README.md`` (section 17, ``merge_into``) for the rendering details.

    ``timeout`` is how many seconds a write (and a read) of this control may take before it fails,
    instead of the ``write_timeout_s``/``read_timeout_s`` config defaults. ``settle_timeout`` is how
    long a write may take to settle (see ``devices/README.md``, "Settling"), instead of
    ``settle_timeout_s``: e.g. ``settle_timeout=60`` for a slow translation stage.
    """
    if source is not None:
        bound = _from_instrument(source, Access.CONTROL, get=get, set=set, pre_set=pre_set, post_set=post_set,
                                 setting=setting, values=values, lo=lo, hi=hi, docs=docs)
        get, set, values, lo, hi, docs = (bound[k] for k in ('get', 'set', 'values', 'lo', 'hi', 'docs'))
    if setting is not None:
        if get is not None or set is not None or pre_set is not None or post_set is not None:
            raise ValueError(
                'setting= is mutually exclusive with get=/set=/pre_set=/post_set=: '
                'it already answers both the read and the write')
        if values or lo is not None or hi is not None:
            raise ValueError(
                'setting= is mutually exclusive with values=/lo=/hi=: its domain is derived '
                'from the matching settings entry, never declared twice')
    return Quantity(Access.CONTROL, units=units, label=label, lo=lo, hi=hi, epsilon=epsilon,
                    values=values, docs=docs, ui_add=ui_add, ui_remove=ui_remove, widget=widget,
                    widget_class=widget_class, readback=readback, get=get, set=set,
                    pre_set=pre_set, post_set=post_set, stop=stop, actions=actions,
                    merge_into=merge_into, setting=setting, timeout=timeout,
                    settle_timeout=settle_timeout)


def _from_instrument(source: Any, access: Access, **given: Any) -> dict:
    """The keyword arguments of ``control()``/``measurement()`` for a quantity declared from *source*.

    *source* is a property of the device's instrument, named by a path such as
    ``controller.output_1.setpoint`` (see :mod:`~pymodaq.control_modules.devices.instrument_paths`). It
    answers the reads, and a control's writes too; what it declares about itself (values, range, docs)
    fills the matching arguments. *given* are the arguments as the device class gave them.
    """
    if access is Access.CONTROL and _is_group(source):
        raise TypeError('several paths are only a measurement: a control writes one property')
    if not isinstance(source, InstrumentPath) or source.is_root:
        raise TypeError(f'{access.value}() takes as first argument a property of the instrument, such as '
                        f'controller.output_1.setpoint with controller = instrument(Driver) in the class body; '
                        f'got {source!r}')
    if source.is_method:
        raise TypeError(f'{source.path} is a method: give it as get= or set=')
    answers = 'reads and writes' if access is Access.CONTROL else 'reads'
    for keyword in ('get', 'set', 'pre_set', 'post_set', 'setting'):
        if given.get(keyword) is not None:
            raise ValueError(f'{source.path} already answers the {answers}: {keyword}= cannot be given with it')
    if not source.readable and access is Access.MEASUREMENT:
        raise ValueError(f'{source.path} cannot be read: a write-only property can only be a control')
    if access is Access.CONTROL and not source.writable:
        raise ValueError(f'{source.path} cannot be written: declare it with measurement()')
    declared = source.declared()
    if 'values' in declared and given.get('values'):
        raise ValueError(f'{source.path} already declares its values {declared["values"]}: '
                         f'values= cannot be given with it')
    if 'lo' in declared and (given.get('lo') is not None or given.get('hi') is not None):
        raise ValueError(f'{source.path} already declares its range [{declared["lo"]}, {declared["hi"]}]: '
                         f'lo=/hi= cannot be given with it')
    # a write-only property (pymeasure's setting()): answered by the last value written, as get=STORED
    bound = dict(given, get=source if source.readable else STORED)
    if access is Access.CONTROL:
        bound['set'] = source
    bound.update({keyword: declared[keyword] for keyword in ('values', 'lo', 'hi') if keyword in declared})
    if not given.get('docs') and 'docs' in declared:
        bound['docs'] = declared['docs']
    return bound


def _is_group(source: Any) -> bool:
    """Whether *source* is several instrument paths (an iterable, or a dict naming them), not one."""
    return not isinstance(source, (InstrumentPath, str, bytes)) and isinstance(source, (Iterable, Mapping))


class _GroupReading:
    """``get=`` of a measurement declared from several instrument paths: one ``DataRaw``, one array per path.

    See :func:`measurement`. Not serialized, as any ``get=``.
    """

    def __init__(self, source: Iterable | Mapping, **given: Any) -> None:
        for keyword, value in given.items():
            if value is not None and (keyword != 'values' or value):
                raise ValueError(f'several paths already answer the reads, as one continuous reading: '
                                 f'{keyword}= cannot be given with them')
        if isinstance(source, Mapping):
            labels, paths = [str(key) for key in source], list(source.values())
        else:
            paths = list(source)
            labels = None
        if not paths:
            raise ValueError('measurement() was given an empty group of paths')
        for path in paths:
            if not isinstance(path, InstrumentPath) or path.is_root:
                raise TypeError(f'a group holds properties of the instrument, such as controller.input_A.kelvin; '
                                f'got {path!r}')
            if path.is_method:
                raise TypeError(f'{path.path} is a method: a group holds properties or attributes')
            if not path.readable:
                raise ValueError(f'{path.path} cannot be read')
        if len({path.path for path in paths}) != len(paths):
            raise ValueError('a group names the same path twice')
        self.paths = paths
        self.labels = labels if labels is not None else _distinct_parts([path.path for path in paths])
        self.quantity: Quantity | None = None

    def __call__(self, plugin: Any) -> DataRaw:
        arrays = []
        for path in self.paths:
            value = path(plugin)
            try:
                arrays.append(np.atleast_1d(np.asarray(value, dtype=float)))
            except (TypeError, ValueError):
                raise ValueError(f'{path.path}: {value!r} is not a number') from None
        quantity = self.quantity
        return DataRaw(quantity.name if quantity is not None else 'group', data=arrays, labels=list(self.labels),
                       units=quantity.units if quantity is not None else '')


def _distinct_parts(paths: list[str]) -> list[str]:
    """Each dotted path without the segments all of them share at the start and at the end."""
    parts = [path.split('.') for path in paths]
    start = 0
    while all(len(p) > start + 1 for p in parts) and len({p[start] for p in parts}) == 1:
        start += 1
    end = 0
    while all(len(p) - end - 1 > start for p in parts) and len({p[-1 - end] for p in parts}) == 1:
        end += 1
    return ['.'.join(p[start:len(p) - end]) for p in parts]


def _shape_of(shape: tuple[int | None, ...]) -> tuple[int | None, ...]:
    """*shape* as a tuple of sizes, None for a size not known in advance."""
    if isinstance(shape, DataDim) or not all(size is None or isinstance(size, numbers.Integral) for size in shape):
        raise ValueError(f'shape= is a tuple of sizes, None for an unknown one (e.g. (None,) for a spectrum), '
                         f'got {shape!r}')
    return tuple(shape)


def same_units(a: str, b: str) -> bool:
    """Whether the units *a* and *b* are the same: as written, or as pint reads them ('mm' and 'millimeter');
    no units on both sides is the same, a prefix makes them differ ('mm' and 'um')"""
    if (a or '') == (b or ''):
        return True
    if not a or not b:
        return False
    try:
        return Unit(a) == Unit(b)
    except Exception:  # pint cannot read one of them: only the same text is the same
        return False


def _readback_of(control: Quantity, params: list) -> Quantity:
    """The measurement that reports *control*'s actual value - same units/shape/dtype either way.

    Only auto-created when nothing of that name was declared already (see the loop that calls
    this). If *params* has a settings entry named ``control.readback`` that
    :func:`~pymodaq.control_modules.devices.setting_domain.param_resolves_a_domain` can use, it's
    backed by that entry (``setting=``). Otherwise the plugin answers it through ``read()``.

    Never copies the control's own ``get``: with ``get=STORED`` that would make the readback the
    setpoint itself, so settling within ``epsilon`` would compare the setpoint with itself and always
    pass.
    """
    setting = control.readback if param_resolves_a_domain(params, control.readback) else None
    readback = Quantity(Access.MEASUREMENT, units=control.units,
                        label=f'{control._label} readback' if control._label else '',
                        dtype=control.dtype, shape=control.shape,
                        values=() if setting else control.values,
                        setting=setting, push=bool(setting))
    readback.name = control.readback
    return readback

def quantity_from_setting(params: list, setting: str, access: Access | str) -> Quantity:
    """A quantity backed by the settings entry named *setting*, chosen at run time instead of declared: a
    ``control(setting=...)`` or a ``measurement(setting=...)`` (*access*), named after the entry, its label
    the entry's title and its units the entry's suffix. Its domain is derived from the entry when it joins
    a :class:`Capabilities`, as a declared one's.

    Raises ValueError if no entry or more than one is named *setting* (entries are found by name), or if
    the entry's type has no domain (only numbers, lists and booleans have one).
    """
    access = Access(access)
    found = count_param_entries(params, setting)
    if found != 1:
        raise ValueError(f'{setting!r} is not a settings entry' if found == 0 else
                         f'{setting!r} names {found} settings entries: which one is ambiguous')
    if not param_resolves_a_domain(params, setting):
        raise ValueError(f'the settings entry {setting!r} has no range or values: it cannot be a quantity')
    entry = find_param_entry(params, setting)
    label = str(entry.get('title') or '').strip().rstrip(':').strip()
    declare = control if access is Access.CONTROL else measurement
    quantity = declare(setting=setting, label=label, units=str(entry.get('suffix') or ''))
    quantity.name = setting
    return quantity


@dataclass
class Capabilities:
    """The quantities a device offers: measurements (read) and controls (read and write).

    Built from a device class with :meth:`from_device`, or from a dict with :meth:`from_dict`.
    """

    measurements: list[Quantity] = field(default_factory=list)
    controls: list[Quantity] = field(default_factory=list)
    # The device class's own params, for setting= resolution below - a transient input, not part
    # of this object's identity (excluded from equality/repr/to_dict). from_dict's reconstruction
    # has none to give; see setting_domain.derive_setting_domain's own idempotency guard for why.
    params: list = field(default_factory=list, compare=False, repr=False)

    def __post_init__(self) -> None:
        names = [q.name for q in self.quantities]
        duplicates = sorted({n for n in names if names.count(n) > 1})
        if duplicates:
            raise ValueError(f'quantity names must be unique, duplicated: {duplicates}')
        # get=STORED answers a read from the quantity's own attribute; a string on
        # get/set/pre_set/post_set or on an action's callback is sugar for calling a plugin method by
        # name instead of writing a one-line lambda just to forward to it - all resolved here into
        # plain callables.
        for quantity in self.quantities:
            if quantity.get is STORED:
                quantity.get = lambda plugin, name=quantity.name: getattr(plugin, name)
            elif isinstance(quantity.get, str):
                quantity.get = lambda plugin, method=quantity.get: getattr(plugin, method)()
            if isinstance(quantity.set, str):
                quantity.set = lambda plugin, value, method=quantity.set: getattr(plugin, method)(value)
            if isinstance(quantity.pre_set, str):
                quantity.pre_set = lambda plugin, value, method=quantity.pre_set: getattr(plugin, method)(value)
            if isinstance(quantity.post_set, str):
                quantity.post_set = lambda plugin, value, method=quantity.post_set: getattr(plugin, method)(value)
            for name, action in quantity.actions.items():
                if isinstance(action.callback, str):  # a new Action: the declaration's own keeps the string
                    quantity.actions[name] = replace(
                        action, callback=lambda plugin, *args, method=action.callback: getattr(plugin, method)(*args))
        measured = {q.name for q in self.measurements}
        controlled = {q.name for q in self.controls}
        readback_owner: dict[str, str] = {}
        for control in self.controls:
            if not control.readback:
                continue
            auto_named = control.readback is True
            if auto_named:
                control.readback = f'{control.name}_readback'
            if control.readback in readback_owner:
                raise ValueError(
                    f'readback {control.readback!r} is declared by both '
                    f'{readback_owner[control.readback]!r} and {control.name!r}'
                )
            if control.readback in controlled:
                # a readback can reuse an existing *measurement* (see the docstring on `control`),
                # but reusing a control's name would silently alias a writable quantity as if it
                # were this control's read-only readback - almost certainly not what either
                # declaration intended, and not caught by the checks above since this name only
                # exists once this loop generates it, after the blanket duplicate-name check already ran
                raise ValueError(
                    f'{control.name!r} declares readback {control.readback!r}, which is itself a '
                    f'declared control'
                )
            readback_owner[control.readback] = control.name
            if control.readback in measured:
                continue
            if not auto_named and not param_resolves_a_domain(self.params, control.readback):
                # only readback=True creates a plain measurement: a string must name a declared one
                # (or a settings entry, backing the readback), so a typo fails here instead of
                # becoming a measurement nothing answers
                raise ValueError(
                    f'{control.name!r} declares readback {control.readback!r}, which is neither a '
                    f'declared measurement nor a settings entry: declare it, or use readback=True for '
                    f'{control.name + "_readback"!r}'
                )
            self.measurements.append(_readback_of(control, self.params))
            measured.add(control.readback)
        # setting= resolution: a quantity's value lives in a settings entry instead of a plugin
        # attribute. Two quantities (any mix of measurement/control) can't share one setting, same
        # reasoning as readback_owner above - one Parameter, one confirmed value, one owner.
        setting_owner: dict[str, str] = {}
        for quantity in self.quantities:
            if not quantity.setting:
                continue
            if quantity.setting in setting_owner:
                raise ValueError(
                    f'setting {quantity.setting!r} is declared by both '
                    f'{setting_owner[quantity.setting]!r} and {quantity.name!r}'
                )
            setting_owner[quantity.setting] = quantity.name
            derive_setting_domain(quantity, self.params)
        # a control settles once its readback is within epsilon of its target, plain numbers compared as they are:
        # a readback declared apart (a measurement, a settings entry) must report in the control's units
        by_name = {q.name: q for q in self.quantities}
        for control in self.controls:
            if control.readback and not same_units(control.units, by_name[control.readback].units):
                raise ValueError(
                    f'{control.name!r} is in {control.units or "no units"!r} but its readback '
                    f'{control.readback!r} in {by_name[control.readback].units or "no units"!r}: a readback reports '
                    f'in its control\'s units (its epsilon compares the two as they are)'
                )
        # the target's own row is just where this control's button is drawn; a measurement's row
        # is as good a home for it as another control's, since the write still goes through this
        # control's own set path either way (e.g. a channel's enable, merged into that
        # measurement's row rather than getting a row of its own)
        by_name = {q.name: q for q in self.quantities}
        for control in self.controls:
            if control.merge_into is None:
                continue
            if control.merge_into == control.name:
                raise ValueError(f'{control.name!r} cannot merge into its own row')
            target = by_name.get(control.merge_into)
            if target is None:
                raise ValueError(
                    f'{control.name!r} merges into {control.merge_into!r}, which is not a declared quantity'
                )
            if target.merge_into is not None:
                raise ValueError(
                    f'{control.name!r} merges into {control.merge_into!r}, which itself merges into '
                    f'{target.merge_into!r}: merges cannot chain'
                )

    @classmethod
    def from_device(cls, device: type | Any) -> Capabilities:
        """Collect the quantities declared on *device* and its base classes.

        Works on copies: resolving them (method names, ``readback=True``...) never changes the
        declarations on the class, which every subclass shares. Each call returns new objects, and
        a subclass is resolved against itself, not against whichever class was collected first.
        """
        klass = device if isinstance(device, type) else type(device)
        quantities = [q.copy() for q in _declared_quantities(klass).values()]
        return cls(
            measurements=[q for q in quantities if q.access is Access.MEASUREMENT],
            controls=[q for q in quantities if q.access is Access.CONTROL],
            params=getattr(klass, 'params', []),
        )

    def to_dict(self) -> dict:
        return {
            'measurements': [q.to_dict() for q in self.measurements],
            'controls': [q.to_dict() for q in self.controls],
        }

    @classmethod
    def from_dict(cls, d: dict) -> Capabilities:
        return cls(
            measurements=[Quantity.from_dict(q) for q in d.get('measurements', [])],
            controls=[Quantity.from_dict(q) for q in d.get('controls', [])],
        )

    @property
    def quantities(self) -> list[Quantity]:
        """Every quantity: the measurements, then the controls."""
        return self.measurements + self.controls

    def quantity(self, name: str) -> Quantity:
        """The quantity called *name*. Raises ValueError if there is none."""
        for quantity in self.quantities:
            if quantity.name == name:
                return quantity
        raise ValueError(f'no quantity {name!r}')

    def rows(self) -> tuple[list[Quantity], dict[str, list[Quantity]]]:
        """The quantities that get a row of their own, in declaration order (measurements first), and
        the controls merged into each row (``merge_into``). A readback is shown in its control's row and
        a merged control in its target's, so neither gets one."""
        merged_into: dict[str, list[Quantity]] = {}
        for control in self.controls:
            if control.merge_into:
                merged_into.setdefault(control.merge_into, []).append(control)
        merged_names = {c.name for controls in merged_into.values() for c in controls}
        linked = {q.readback for q in self.controls if q.readback} | merged_names
        return [q for q in self.quantities if q.name not in linked], merged_into

    def channels(self, head: str) -> list[str]:
        """The quantities the row headed by *head* shows (see :meth:`rows`): see :func:`row_channels`.

        Raises KeyError for a name that heads no row (a readback, a merged control, an unknown name)."""
        heads, merged_into = self.rows()
        quantity = next((q for q in heads if q.name == head), None)
        if quantity is None:
            raise KeyError(head)
        return row_channels(quantity, merged_into.get(head, []))

    def control(self, name: str) -> Quantity | None:
        """The declared control named *name*, or ``None``."""
        return next((q for q in self.controls if q.name == name), None)


def row_channels(head: Quantity, merged: list[Quantity]) -> list[str]:
    """The quantities a row headed by *head* shows, in order: itself, its readback, the controls merged into it
    (*merged*). The one rule for a row's quantities, the Instruments panel's and the row widget's."""
    return [head.name] + ([head.readback] if head.readback and head.readback != head.name else []) + \
        [quantity.name for quantity in merged]


def _declared_quantities(klass: type) -> dict[str, Quantity]:
    """The ``Quantity`` declarations of *klass* and its base classes, by name, unresolved."""
    declared: dict[str, Quantity] = {}
    # __mro__ runs most-derived class first, object last; reversed() walks it base-to-derived
    # so a subclass's own Quantity overwrites same-named dict entry last, same as normal
    # attribute lookup - a subclass redeclaring a parent's control/measurement wins.
    for base in reversed(klass.__mro__):
        for name, value in vars(base).items():
            if isinstance(value, Quantity):
                declared[name] = value
    return declared


def check_device_class(plugin_class: type) -> None:
    """Raise a ``ValueError`` now for what would otherwise fail at the first read or write.

    Checks that every method name given as a string to ``get=``/``set=``/``pre_set=``/``post_set=``
    is a callable attribute of *plugin_class*, and that the plugin defines ``read()`` if a
    measurement (an auto-created readback included) has no ``get=`` and is not ``push=True``, since
    it is polled through ``read()``. ``write()``, ``open()`` and ``close()`` are not required here:
    ``write()`` is optional by design, and a missing ``open()`` already fails the connection.

    Signatures are not checked: ``inspect.signature`` fails on many driver methods (C extensions,
    decorated or pymeasure ``fget`` methods).
    """
    problems = []
    for name, quantity in _declared_quantities(plugin_class).items():
        for keyword in ('get', 'set', 'pre_set', 'post_set'):
            method = getattr(quantity, keyword)
            if isinstance(method, str) and not callable(getattr(plugin_class, method, None)):
                problems.append(f'{name}: {keyword}={method!r} is not a method of the class')
        for action_name, action in quantity.actions.items():
            if isinstance(action.callback, str) and not callable(getattr(plugin_class, action.callback, None)):
                problems.append(f'{name}: action {action_name!r} callback {action.callback!r} is not a method '
                                f'of the class')
    caps = Capabilities.from_device(plugin_class)
    polled = [q.name for q in caps.measurements if q.get is None and not q.push]
    if polled and not callable(getattr(plugin_class, 'read', None)):
        problems.append(f'{polled} have no get= and are not push=True, so they need a read() method')
    if problems:
        raise ValueError(f'{plugin_class.__name__}: ' + '; '.join(problems))


def apply_write(plugin: Any, caps: Capabilities, name: str, value: Any, settings: Any = None) -> Any:
    """Write *value* to *plugin*'s channel *name*: the full write, with no thread and no Qt.
    Returns the confirmed value.

    ``pre_set``, then ``set`` (or ``write(name, value)`` if the plugin defines it), then
    ``plugin.<name> = value``, then ``post_set``; the confirmed value is *value*. Any of them
    raising stops the write and propagates. This is what ``DeviceThread.request_write`` runs on
    the device thread; call it directly to drive a plugin from a plain script or test. A bare
    ``plugin.<name> = value`` only stores the value and runs none of the hooks.

    A ``setting=``-backed control writes the ``Parameter`` of that name in *settings* (the tree
    given to ``open()``) instead: *value* is checked against the control's domain first
    (pyqtgraph's ``setValue`` only coerces the type, it doesn't clip or reject), then set with the
    tree's signals blocked (a listener, such as the device thread, must not take it for the plugin
    changing its own setting), then ``commit_settings(param)`` runs if the plugin defines it. The
    confirmed value is the ``Parameter``'s own afterwards (e.g. an ``'int'`` entry truncates a float).

    A *name* that is not a declared control (e.g. one only in the instance's own capabilities)
    gets the same treatment as a control without hooks: ``write()`` if defined, then storage.
    """
    control = caps.control(name)
    if control is not None and control.setting:
        return _write_setting(plugin, control, value, settings)
    pre_set = control.pre_set if control is not None else None
    setter = control.set if control is not None else None
    post_set = control.post_set if control is not None else None
    if pre_set is not None:
        pre_set(plugin, value)
    if setter is not None:
        setter(plugin, value)
    else:
        write = getattr(plugin, 'write', None)
        if write is not None:
            write(name, value)
    setattr(plugin, name, value)
    if post_set is not None:
        post_set(plugin, value)
    return value


def _write_setting(plugin: Any, control: Quantity, value: Any, settings: Any) -> Any:
    """``apply_write`` for a ``setting=``-backed control - see there."""
    from pymodaq_gui.parameter.utils import get_param_from_name  # pyqtgraph: imported only when used
    if settings is None:
        raise ValueError(f'{control.name!r} is backed by setting {control.setting!r}: '
                         f'apply_write needs the settings tree')
    param = get_param_from_name(settings, control.setting)
    live = follow_setting(control, param) or control  # the entry decides its range: as it is now
    if not in_domain(live, value):
        raise ValueError(f"{value!r} is outside {control.name!r}'s domain")
    was_blocked = settings.blockSignals(True)
    try:
        param.setValue(value)
    finally:
        settings.blockSignals(was_blocked)
    commit = getattr(plugin, 'commit_settings', None)
    if commit is not None:
        commit(param)
    return param.value()


def store_pushed_readings(plugin: Any) -> None:
    """Give *plugin* a ``push_reading`` that stores each reading as ``plugin.<channel>``.

    ``push_reading`` is not a method of the plugin: whoever runs the plugin provides it. The hardware
    thread provides its own (delivering the reading to subscribers); this one is for a plain script or
    test, with no thread and no Qt, so that a ``push=True`` measurement can be checked as an attribute
    like any other. Safe to call from the plugin's own threads (an SDK callback): it is one attribute
    assignment.
    """
    plugin.push_reading = lambda channel, data: setattr(plugin, channel, data)
