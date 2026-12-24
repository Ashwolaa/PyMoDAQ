"""A quantity's settings a user chooses for the device (its row's gear): what reaches the :class:`Controller`

Timeout, epsilon and bounds hold for every writer of the quantity (a row, a scan, a script), so they live on the
Controller; :func:`apply_quantity_settings` puts them there, with no widget: the Dashboard applies an experiment's
saved ones before any gear is shown. Wait time is not among them: it is one reader's poll period (a row's grab), so
each host gives it to its row.
"""
from __future__ import annotations

from pymodaq_utils.logger import get_module_name, set_logger

from pymodaq.control_modules.devices.capabilities import Access
from pymodaq.control_modules.devices.controller import Controller

__all__ = ['CONTROLLER_SETTINGS', 'apply_quantity_settings']

logger = set_logger(get_module_name(__file__))

CONTROLLER_SETTINGS = ('timeout', 'epsilon', 'bounds')  # the quantity settings the Controller holds


def apply_quantity_settings(controller: Controller, name: str, values: dict, label: str | None = None) -> None:
    """Put *values* on *controller* for the quantity *name*: ``timeout`` (s), ``epsilon`` (its units), ``bounds``
    (``(lo, hi)`` or the allowed values), each None for its default. ``wait_time`` and what the quantity cannot have
    (an epsilon without a readback, bounds on a measurement) are left out. A value the controller refuses leaves the
    one in force and is logged, under *label* (default: *name*); the others still apply."""
    quantity = controller.capabilities.quantity(name)
    is_control = quantity.access is Access.CONTROL
    setters = {'timeout': controller.set_timeout}
    if is_control and quantity.readback:
        setters['epsilon'] = controller.set_epsilon
    if is_control:
        setters['bounds'] = controller.set_bounds
    for entry, value in values.items():
        setter = setters.get(entry)
        if setter is None:
            continue
        if entry == 'bounds' and value == controller.bounds(name):
            continue  # unchanged: no quantity_updated for nothing
        try:
            setter(name, value)
        except ValueError as error:
            logger.warning(f'{label or name} keeps its {entry}: {error}')
