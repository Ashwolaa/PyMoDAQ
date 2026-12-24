"""``setting=``: resolving a ``Quantity``'s domain from the plugin's own settings tree, and finding
a quantity by the setting it's backed by.

Split out of ``capabilities.py`` to keep that module's own size down - self-contained (only
``Capabilities.__post_init__``'s ``setting=`` resolution calls into it, via ``capabilities.py``'s
own re-exports), and Qt-free the same way that module is.
"""
from __future__ import annotations

from typing import TYPE_CHECKING, Iterable

if TYPE_CHECKING:
    from pymodaq.control_modules.devices.capabilities import Quantity

__all__ = ['find_param_entry', 'count_param_entries', 'params_of', 'derive_setting_domain', 'in_domain',
           'param_resolves_a_domain', 'quantity_backed_by', 'follow_setting', 'changes_the_domain']


def find_param_entry(params: list, name: str) -> dict | None:
    """The ``params``-style dict named *name*, searched recursively through ``'group'`` children."""
    for entry in params:
        if not isinstance(entry, dict):
            continue
        if entry.get('name') == name:
            return entry
        children = entry.get('children')
        if children:
            found = find_param_entry(children, name)
            if found is not None:
                return found
    return None


def count_param_entries(params: list, name: str) -> int:
    """How many ``params``-style dicts are named *name*, ``'group'`` children included: settings are found
    by leaf name, so one found twice is ambiguous."""
    count = 0
    for entry in params:
        if not isinstance(entry, dict):
            continue
        count += entry.get('name') == name
        count += count_param_entries(entry.get('children') or [], name)
    return count


_ENTRY_OPTS = ('title', 'suffix', 'limits', 'min', 'max', 'readonly')


def _entry_of(param) -> dict:
    """One live ``Parameter`` as a ``params``-style dict (without its children)"""
    entry = {key: param.opts[key] for key in _ENTRY_OPTS if param.opts.get(key) is not None}
    entry['name'] = param.name()
    entry['type'] = param.type()
    return entry


def params_of(parameter) -> list:
    """The children of a live settings tree as ``params``-style dicts: what a plugin's class ``params``
    would be, entries added at run time (in ``open()``) included, so setting= resolution can use them."""
    params = []
    for child in parameter.children():
        entry = _entry_of(child)
        if child.children():
            entry['children'] = params_of(child)
        params.append(entry)
    return params


def _list_domain(entry: dict) -> list:
    """pyqtgraph's ``'list'`` shows a dict's keys as the choices (see ``parameter_ex.py``'s
    ``dict_list``), or a plain list as itself."""
    limits = entry.get('limits')
    if isinstance(limits, dict):
        return list(limits.keys())
    return list(limits or [])


def _bool_domain(_entry: dict) -> list:
    return [False, True]


def _numeric_bounds(entry: dict) -> tuple[float | None, float | None]:
    # pyqtgraph never cross-populates 'limits' and 'min'/'max' - either or both may be declared,
    # independently, so both are checked rather than assuming one implies the other. Shared by
    # 'float'/'int'/'slide': the extra presentation knobs 'slide' alone carries (log/linear, step,
    # siPrefix) are a representation concern, handled where Qt builds the widget, not here.
    limits = entry.get('limits')
    if limits is not None:
        return limits[0], limits[1]
    return entry.get('min'), entry.get('max')


_DOMAIN_FROM = {'list': _list_domain, 'bool': _bool_domain}
_BOUNDS_FROM = {'float': _numeric_bounds, 'int': _numeric_bounds, 'slide': _numeric_bounds}


def derive_setting_domain(quantity: Quantity, params: list) -> None:
    """Fill in *quantity*'s domain from the settings entry its own ``setting=`` names.

    ``Capabilities.from_device`` resolves copies of the declarations, so this runs once per copy.
    With no *params* (``Capabilities.from_dict``), the domain was serialized with the quantity
    and there is nothing to derive.
    """
    if not params:
        return
    entry = find_param_entry(params, quantity.setting)
    if entry is None:
        raise ValueError(
            f'{quantity.name!r} declares setting={quantity.setting!r}, which is not a param '
            f'name declared anywhere in the plugin')
    ptype = entry.get('type')
    domain_from = _DOMAIN_FROM.get(ptype)
    if domain_from is not None:
        quantity.values = domain_from(entry)
        return
    bounds_from = _BOUNDS_FROM.get(ptype)
    if bounds_from is not None:
        quantity.lo, quantity.hi = bounds_from(entry)
        return
    raise ValueError(
        f'{quantity.name!r} declares setting={quantity.setting!r}, a {ptype!r} param - that type '
        f'has no corresponding Quantity domain')


_DOMAIN_OPTS = ('suffix', 'limits', 'min', 'max')


def changes_the_domain(change: str, data: object) -> bool:
    """Whether a settings tree change (*change*, *data* as in ``sigTreeStateChanged``) can change the range or
    the unit of a quantity backed by that setting: new limits, or new options among suffix, limits, min, max"""
    if change == 'limits':
        return True
    return change == 'options' and isinstance(data, dict) and any(key in data for key in _DOMAIN_OPTS)


def follow_setting(quantity: Quantity, param, suffix_changed: bool = False) -> Quantity | None:
    """*quantity* with its domain (``values``, or ``lo``/``hi``) in line with its backing *param* (a live
    ``Parameter``), and its units with the param's suffix if *suffix_changed*: the value of the setting is in
    the unit of its suffix (``param_from_q(..., update_units=True)`` changes it). A changed copy, or None when it
    is in line already: *quantity* itself is left as it is.

    The units follow only a change of the suffix: a quantity declared with units of its own keeps them
    otherwise.
    """
    followed = quantity.copy()
    derive_setting_domain(followed, [_entry_of(param)])
    if suffix_changed:
        followed.units = str(param.opts.get('suffix') or '')
    changed = (followed.units, followed.lo, followed.hi, list(followed.values or [])) != \
        (quantity.units, quantity.lo, quantity.hi, list(quantity.values or []))
    return followed if changed else None


def param_resolves_a_domain(params: list, name: str) -> bool:
    """Soft check for ``readback``'s auto-creation: unlike declaring ``setting=`` directly, naming
    a readback isn't an explicit request for it, so a miss here falls through to the laggy case
    instead of raising."""
    entry = find_param_entry(params, name)
    if entry is None:
        return False
    ptype = entry.get('type')
    return ptype in _DOMAIN_FROM or ptype in _BOUNDS_FROM


def quantity_backed_by(quantities: Iterable[Quantity], setting: str) -> Quantity | None:
    """The quantity among *quantities* whose ``setting=`` is *setting*, if any.

    Takes the collection as an argument rather than reading off a fixed object: a plugin's
    *instance* capabilities can replace ``Controller.capabilities`` wholesale after ``open()``,
    while ``DeviceWindow``'s own rows stay built from whatever it was at construction - callers
    pass whichever collection actually matches what they're resolving against.
    """
    for quantity in quantities:
        if quantity.setting == setting:
            return quantity
    return None


def in_domain(quantity: Quantity, value: object) -> bool:
    """Whether *value* is within *quantity*'s own declared domain (``values``, or ``lo``/``hi``).

    Needed only for a ``setting=``-backed control: its write goes straight to the backing
    ``Parameter`` (see ``capabilities.apply_write``), never through a plugin ``set=``/``write()`` callback
    that could reject an out-of-range value itself, and pyqtgraph's own ``setValue`` doesn't clip
    to ``limits`` or reject a value outside them - it only coerces the value's type.

    ``not value >= lo`` / ``not value <= hi``, never the seemingly-equivalent ``value < lo`` /
    ``value > hi``: a comparison against ``float('nan')`` is always ``False``, so the ``<``/``>``
    form would never catch it and this would silently call a NaN in-domain; negating ``>=``/``<=``
    instead makes that same comparison reject it, same as any other out-of-domain value. May also
    raise (e.g. comparing an incompatible type) - left to the caller, see ``apply_write``.
    """
    if quantity.values:
        return value in quantity.values
    if quantity.lo is not None and not value >= quantity.lo:
        return False
    if quantity.hi is not None and not value <= quantity.hi:
        return False
    return True
