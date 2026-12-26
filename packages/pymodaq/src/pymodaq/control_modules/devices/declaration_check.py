"""What PyMoDAQ asks of a device class, checked at once: before its device is attached, and by ``check_plugin``

What is always wrong in a declaration by itself raises where it is written: ``control()`` and ``measurement()`` check
their arguments, :class:`~pymodaq.control_modules.devices.device.Device` the quantities' names. This module checks what
needs the whole class, which a parent class may leave unfinished.
"""
from __future__ import annotations

import inspect

from pymodaq_data import Unit
from pymodaq_utils.logger import get_module_name, set_logger

from pymodaq.control_modules.devices.capabilities import STORED, Access, Capabilities, declared_quantities
from pymodaq.control_modules.devices.controller import clashing_names
from pymodaq.control_modules.devices.device import RESERVED_NAMES, Device

logger = set_logger(get_module_name(__file__))

__all__ = ['check_device_class', 'declaration_problems', 'declaration_warnings']


def check_device_class(plugin_class: type) -> None:
    """Raise a ``ValueError`` listing every problem of *plugin_class*; log its warnings"""
    problems = declaration_problems(plugin_class)
    if problems:
        raise ValueError(f'{plugin_class.__name__}: ' + '; '.join(problems))
    for warning in declaration_warnings(plugin_class):
        logger.warning(f'{plugin_class.__name__}: {warning}')


def declaration_problems(plugin_class: type) -> list[str]:
    """What would make *plugin_class* fail once used, or silently do nothing; empty if it is sound

    The methods' signatures are not checked: ``inspect.signature`` fails on many driver methods (C extensions,
    decorated or pymeasure ``fget`` methods).
    """
    if not issubclass(plugin_class, Device):
        return ['a device derives from pymodaq.devices.Device']
    declared = declared_quantities(plugin_class)
    if reserved := sorted(RESERVED_NAMES & set(declared)):  # set on the class after its definition
        return [f'no quantity can be named {", ".join(reserved)}: reserved']

    problems = [f'{method}() is mandatory: define it' for method in ('open', 'close')
                if inspect.getattr_static(plugin_class, method) is vars(Device)[method]]
    for name, quantity in declared.items():
        for keyword in ('get', 'set', 'pre_set', 'post_set'):
            method = getattr(quantity, keyword)
            if isinstance(method, str) and not _defines(plugin_class, method):
                problems.append(f'{name}: {keyword}={method!r} is not a method of the class')
        for action_name, action in quantity.actions.items():
            if isinstance(action.callback, str) and not _defines(plugin_class, action.callback):
                problems.append(f'{name}: action {action_name!r} callback {action.callback!r} is not a method '
                                f'of the class')
        if quantity.setting and not plugin_class.params:  # with some, Capabilities says it below
            problems.append(f'{name}: setting={quantity.setting!r}, but the plugin has no params')

    # as declared: Capabilities resolves STORED into a callable
    unwritten = [name for name, q in declared.items() if q.access is Access.CONTROL and q.get is not STORED
                 and not (q.set or q.pre_set or q.post_set or q.setting)]
    if unwritten and not _defines(plugin_class, 'write'):
        problems.append(f'nothing writes {unwritten}: give them a set=, define write(), or say get=STORED if the plugin '
                        f'uses the value itself')
    try:
        capabilities = Capabilities.from_device(plugin_class)
    except (TypeError, ValueError) as error:
        return problems + [str(error)]
    polled = [q.name for q in capabilities.measurements if q.get is None and not q.push]
    if polled and not _defines(plugin_class, 'read'):
        problems.append(f'{polled} have no get= and are not push=True, so they need a read() method')
    clashing = clashing_names(q.name for q in capabilities.quantities)
    if clashing:
        problems.append(f'quantity names {clashing} clash with Controller attributes')
    return problems


def declaration_warnings(plugin_class: type) -> list[str]:
    """What is probably a mistake in *plugin_class*, but works: units pint does not know"""
    return [f'{name}: unknown units {quantity.units!r}, they will not be converted'
            for name, quantity in declared_quantities(plugin_class).items()
            if quantity.units and not _is_unit(quantity.units)]


def _defines(plugin_class: type, method: str) -> bool:
    return callable(getattr(plugin_class, method, None))


def _is_unit(units: str) -> bool:
    try:
        Unit(units)
    except Exception:  # pint raises many kinds
        return False
    return True
