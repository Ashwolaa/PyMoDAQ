"""Paths from a device to the attributes of the instrument object it holds, written as attribute access.

A device that composes its driver (``self.controller = Driver(...)`` in ``open()``) names it once in its
class body with :func:`instrument`, then reaches the driver's properties and methods, those of its
sub-objects included, as plain attribute access::

    class LakeShore340(Device):
        controller = instrument(LakeShore340Driver)

        setpoint = control(controller.output_1.setpoint, units='K')   # a property: read and written
        trigger = control(get=controller.get_trigger, set=controller.set_trigger)   # two methods

The path is walked on the classes when the class body runs: a name the class does not have raises
``AttributeError`` there, at import, instead of at the first read. On the device, after ``open()``, the
same path reads ``self.controller.output_1.setpoint``. The walk goes from one class to the next through:

- a pymeasure ``ChannelCreator`` (``output_1 = Instrument.ChannelCreator(HeaterChannel, 1)``): its channel
  class;
- a channel of a pymeasure ``MultiChannelCreator``, by the name pymeasure gives it on the instance, its
  prefix and id (``channels = Instrument.MultiChannelCreator(Output, ('A', 'B'))`` makes ``ch_A``, ``ch_B``);
- an annotation of the class (``axis: Axis``), for an attribute created in the driver's own ``__init__``.

What a path ends on decides how it is called, the way ``get=``/``set=`` call their callables,
``attribute(device)`` to read and ``attribute(device, value)`` to write:

- a property: read, or written;
- a method: called, with no argument or with the value;
- an annotated attribute: read, or assigned.

A pymeasure property tells more than how to read and write it: whether it can be read or written at all,
its values or its range (from its validator and ``values``, see :meth:`InstrumentPath.declared`) and its
docstring. :func:`~pymodaq.control_modules.devices.capabilities.control` and
:func:`~pymodaq.control_modules.devices.capabilities.measurement` take a property or an annotated
attribute as their first argument and use all of it (see :meth:`InstrumentPath.declared`). It is read
from the default arguments pymeasure gives its getter and setter, without importing pymeasure; a
property that does not have them (a plain Python one, or a pymeasure version that changed them) gives no
values, range or docs, and those are then declared on the quantity as usual. Checked on pymeasure 0.16:
every property of its 200 instrument classes can be declared this way, and about four in five of those
with a validator give their values or range.
"""
from __future__ import annotations

import inspect
import sys
import typing
from typing import Any, TypeVar

__all__ = ['instrument', 'InstrumentPath']

T = TypeVar('T')

_DISCRETE_VALIDATORS = ('strict_discrete_set', 'truncated_discrete_set')
_RANGE_VALIDATORS = ('strict_range', 'truncated_range', 'strict_discrete_range')
_NUMBER_CASTS = (float, int)
_PROPERTY, _METHOD, _VALUE = 'property', 'method', 'value'


class InstrumentPath:
    """A path from the device to its instrument, or to an attribute of it: ``controller``,
    ``controller.output_1``, ``controller.output_1.setpoint``...

    Made by :func:`instrument`, then by attribute access; see the module docstring.
    """

    def __init__(self, parent: InstrumentPath | None, name: str | None, kind: str = _VALUE,
                 cls: type | None = None, target: Any = None, annotation: str | None = None) -> None:
        self._parent = parent
        self._name = name    # the root's: the device attribute, from __set_name__ unless given
        self._kind = kind
        self._cls = cls      # the class to walk on, when there is one
        self._target = target  # what the parent's class holds under this name, as getattr_static gives it
        self._annotation = annotation  # an annotation naming a class not found from the driver's module

    # The root is a class attribute of the device, named by __set_name__. It is only a non-data
    # descriptor: once open() assigns self.controller, the instance's own attribute wins

    def __set_name__(self, owner: type, name: str) -> None:
        if self._parent is None and self._name is None:
            self._name = name

    def __get__(self, instance: Any, owner: type | None = None) -> Any:
        if instance is None or self._parent is not None:
            return self
        raise AttributeError(f'{type(instance).__name__}.{self._name} is the instrument, assigned in open(): '
                             f'it does not exist before')

    def __getattr__(self, name: str) -> InstrumentPath:
        cls = self.__dict__.get('_cls')  # not self._cls: a half-built copy would recurse
        if name.startswith('__'):
            raise AttributeError(name)
        if cls is None:
            annotation = self.__dict__.get('_annotation')
            if annotation is not None:
                raise AttributeError(f'{self.path}.{name}: the annotation {annotation!r} of {self.path} names no '
                                     f'class found from its module, so the path cannot go further')
            raise AttributeError(name)
        try:
            target = inspect.getattr_static(cls, name)
        except AttributeError:
            channel = _multi_channel(cls, name)
            if channel is not None:
                return InstrumentPath(self, name, _VALUE, channel)
            annotated = _annotation(cls, name)
            if annotated is None:
                raise AttributeError(f'{self.path}.{name}: {cls.__name__} has no attribute {name!r}; one created '
                                     f'in __init__ needs an annotation in the class, e.g. {name}: float') from None
            if isinstance(annotated, str):  # not resolved: it can still be read and written, not walked into
                return InstrumentPath(self, name, _VALUE, None, annotation=annotated)
            return InstrumentPath(self, name, _VALUE, annotated if isinstance(annotated, type) else None)
        pairs = getattr(target, 'pairs', None)  # a pymeasure ChannelCreator or MultiChannelCreator
        if pairs is not None and not callable(target):
            if type(target).__name__ == 'MultiChannelCreator':
                prefix = getattr(target, 'kwargs', {}).get('prefix') or ''
                names = ', '.join(f'{self.path}.{prefix}{id}' for _, id in pairs) if prefix else ''
                raise AttributeError(f'{self.path}.{name}: a MultiChannelCreator; name one of its channels'
                                     + (f': {names}' if names else ' (it has no prefix, so none has a name)'))
            return InstrumentPath(self, name, _VALUE, pairs[0][0])
        if isinstance(target, property):
            return InstrumentPath(self, name, _PROPERTY, target=target)
        if callable(target) or isinstance(target, (staticmethod, classmethod)):
            return InstrumentPath(self, name, _METHOD, target=target)
        return InstrumentPath(self, name, _VALUE, type(target), target)

    def __repr__(self) -> str:
        return f'<instrument path {self.path}>'

    @property
    def path(self) -> str:
        """The path as written in the device class, e.g. ``'controller.output_1.setpoint'``."""
        if self._parent is None:
            return self._name or f'instrument({self._cls.__name__})'
        return f'{self._parent.path}.{self._name}'

    @property
    def is_root(self) -> bool:
        return self._parent is None

    @property
    def is_method(self) -> bool:
        return self._kind == _METHOD

    @property
    def readable(self) -> bool:
        """Whether it can be read: not a method, nor a property without a getter (or a get command)."""
        if self._kind == _METHOD or self._parent is None:
            return False
        if self._kind == _VALUE:
            return True
        return self._target.fget is not None and (
            not _is_pymeasure(self._target) or _default(self._target.fget, 'get_command') is not None)

    @property
    def writable(self) -> bool:
        """Whether it can be written: not a method, nor a property without a setter (or a set command)."""
        if self._kind == _METHOD or self._parent is None:
            return False
        if self._kind == _VALUE:
            return True
        return self._target.fset is not None and (
            not _is_pymeasure(self._target) or _default(self._target.fset, 'set_command') is not None)

    def resolve(self, device: Any) -> Any:
        """The object this path names on *device*, an instance of the device class."""
        if self._parent is None:
            if self._name is None:
                raise AttributeError(f'{self.path} is not assigned to an attribute of the device class, so '
                                     f'nothing says where the instrument is: give instrument(..., attr=)')
            return getattr(device, self._name)
        return getattr(self._parent.resolve(device), self._name)

    def __call__(self, device: Any, *value: Any) -> Any:
        if self._parent is None:
            raise TypeError(f'{self.path} is the instrument itself: name one of its attributes')
        obj = self._parent.resolve(device)
        if self._kind == _METHOD:
            return getattr(obj, self._name)(*value)
        if value:
            setattr(obj, self._name, *value)
            return None
        reading = getattr(obj, self._name)
        if isinstance(reading, str) and self._kind == _PROPERTY and _casts_to_number(self._target):
            # pymeasure keeps a reply it cannot cast as a string: an empty or garbled reply
            raise ValueError(f'{self.path}: the instrument answered {reading!r}, not a number')
        return reading

    def declared(self) -> dict:
        """What a pymeasure property says about itself, as arguments of ``control()``/``measurement()``.

        ``docs`` (its docstring), and its domain when its validator and values give one:

        - ``values``: the keys of a ``map_values`` dict, the values of a ``map_values`` list, or the values
          of a discrete-set validator (``strict_discrete_set``, ``truncated_discrete_set``, or
          ``joined_validators`` of those);
        - ``lo`` and ``hi``: the bounds of a range validator (``strict_range``, ``truncated_range``,
          ``strict_discrete_range``, whose step is not kept).

        Anything else gives no domain. A ``dynamic=True`` property uses what its class sets, e.g.
        ``voltage_values = [0, 20]`` in a model's subclass, but not what an instance sets at run time.
        """
        target = self._target
        if self._kind != _PROPERTY or not _is_pymeasure(target):
            return {}
        found = {}
        docs = inspect.cleandoc(target.fget.__doc__ or '') if target.fget is not None else ''
        if docs:
            found['docs'] = docs.removesuffix('(dynamic)').rstrip()
        found.update(_domain(self._pymeasure_argument('validator'), self._pymeasure_argument('values'),
                             self._pymeasure_argument('map_values') is True))
        return found

    def _pymeasure_argument(self, name: str) -> Any:
        """The pymeasure property's argument *name*, as its class sets it for a dynamic property."""
        target = self._target
        if type(target).__name__ == 'DynamicProperty' and self._parent._cls is not None:
            try:  # pymeasure reads <property>_<argument> on the class (and on the instance)
                return inspect.getattr_static(self._parent._cls, f'{self._name}_{name}')
            except AttributeError:
                pass
        for accessor in (target.fset, target.fget) if name == 'validator' else (target.fget, target.fset):
            if accessor is not None:
                value = _default(accessor, name)
                if value is not inspect.Parameter.empty:
                    return value
        return None


def instrument(cls: type[T], attr: str | None = None) -> T:
    """The instrument a device holds, named in its class body: ``controller = instrument(Driver)``.

    *cls* is the instrument's class: paths from it are checked against it (see the module docstring).
    *attr* is the device attribute ``open()`` assigns the instrument to; it defaults to the name this is
    assigned to in the class body, so it is only needed for a path used without such an assignment.

    Typed as returning a *cls* instance, so that an IDE completes ``controller.output_1.`` in the class
    body and ``self.controller.`` in the methods; it actually returns an :class:`InstrumentPath`.
    """
    if not isinstance(cls, type):
        raise TypeError(f'instrument() takes the instrument class, got {cls!r}')
    return typing.cast(T, InstrumentPath(None, attr, _VALUE, cls))


def _multi_channel(cls: type, name: str) -> type | None:
    """The channel class of *cls*'s channel *name*, when a ``MultiChannelCreator`` makes it: prefix + id."""
    for klass in cls.__mro__:
        for creator in vars(klass).values():
            if type(creator).__name__ != 'MultiChannelCreator':
                continue
            prefix = getattr(creator, 'kwargs', {}).get('prefix') or ''
            for channel_class, id in getattr(creator, 'pairs', ()):
                if prefix and f'{prefix}{id}' == name:
                    return channel_class
    return None


def _as_list(values: Any) -> list | None:
    """*values* as a plain list (numpy items made Python ones), None if it is not a collection of values."""
    if hasattr(values, 'tolist') and not isinstance(values, (str, bytes)):
        values = values.tolist()  # a numpy array
    if isinstance(values, (list, tuple, range)):
        return list(values)
    if isinstance(values, (set, frozenset)):
        try:
            return sorted(values)
        except TypeError:  # unorderable items: a set has no order of its own to keep
            return list(values)
    return None


def _domain(validator: Any, values: Any, map_values: bool) -> dict:
    """``values`` or ``lo``/``hi`` from a pymeasure validator and its values (see ``InstrumentPath.declared``)."""
    if map_values:
        if isinstance(values, dict):
            return {'values': list(values)} if values else {}
        listed = _as_list(values)
        return {'values': listed} if listed else {}
    function = getattr(validator, 'func', validator)  # functools.partial(strict_discrete_range, step=...)
    name = getattr(function, '__name__', '')
    if name == 'validate' and getattr(function, '__qualname__', '').startswith('joined_validators'):
        try:
            validators = inspect.getclosurevars(function).nonlocals['validators']
        except (TypeError, ValueError, KeyError):
            return {}
        parts = [_domain(v, vs, False) for v, vs in zip(validators, values or ())]
        if not parts or any('values' not in part for part in parts):
            return {}  # a discrete set joined with a range: neither describes it alone
        return {'values': list(dict.fromkeys(value for part in parts for value in part['values']))}
    if isinstance(values, dict):
        values = list(values)  # a discrete set validator checks the keys
    listed = _as_list(values)
    if not listed:
        return {}
    if name in _DISCRETE_VALIDATORS:
        return {'values': listed}
    if name in _RANGE_VALIDATORS:
        try:
            return {'lo': min(listed), 'hi': max(listed)}
        except TypeError:
            return {}
    return {}


def _annotation(cls: type, name: str) -> Any:
    """*cls*'s annotation of *name* (its base classes' too), resolved; the string itself if it cannot be.

    One at a time, so that one annotation not found (``from __future__ import annotations`` naming a
    class of another module) does not hide the others, as ``typing.get_type_hints`` would.
    """
    for klass in cls.__mro__:
        annotations = _class_annotations(klass)
        if name not in annotations:
            continue
        annotation = annotations[name]
        forward = getattr(annotation, '__forward_arg__', None)  # Python 3.14: a name not defined (yet)
        if isinstance(forward, str):
            annotation = forward
        if isinstance(annotation, str):
            module = sys.modules.get(klass.__module__)
            try:
                return eval(annotation, dict(vars(module)) if module else {}, dict(vars(klass)))
            except Exception:
                return annotation
        return annotation
    return None


def _class_annotations(klass: type) -> dict:
    """*klass*'s own annotations, without evaluating a name that is not defined (Python 3.14 evaluates lazily)."""
    try:
        return inspect.get_annotations(klass)
    except NameError:
        try:
            import annotationlib  # Python 3.14+
            return annotationlib.get_annotations(klass, format=annotationlib.Format.FORWARDREF)
        except Exception:
            return {}
    except Exception:
        return {}


def _default(function: Any, name: str) -> Any:
    """The default of *function*'s argument *name*, ``inspect.Parameter.empty`` if it has none."""
    try:
        parameter = inspect.signature(function).parameters.get(name)
    except (TypeError, ValueError):
        return inspect.Parameter.empty
    return inspect.Parameter.empty if parameter is None else parameter.default


def _is_pymeasure(target: Any) -> bool:
    """Whether *target* is a property made by pymeasure's ``control``/``measurement``/``setting``."""
    return isinstance(target, property) and (
        (target.fget is not None and _default(target.fget, 'get_command') is not inspect.Parameter.empty)
        or (target.fset is not None and _default(target.fset, 'set_command') is not inspect.Parameter.empty))


def _casts_to_number(target: property) -> bool:
    """Whether a pymeasure property casts its replies to a number, so that a string reply is a failure."""
    if not _is_pymeasure(target) or target.fget is None or _default(target.fget, 'map_values') is True:
        return False  # a mapped property answers the keys of its values, strings included
    try:
        cast = inspect.getclosurevars(target.fget).nonlocals.get('cast')
    except (TypeError, ValueError):
        return False
    return cast in _NUMBER_CASTS
