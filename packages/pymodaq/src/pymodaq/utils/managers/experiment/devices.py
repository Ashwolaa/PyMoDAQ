"""The Devices group of an experiment: one entry per Capabilities device.

Next to ``groupmove`` (Actuators) and ``groupdet`` (Detectors), a ``groupdevice`` group lists the devices
declared through the ``pymodaq.devices`` entry points (see
:mod:`pymodaq.control_modules.devices.discovery`). One entry holds:

- ``name``: the device's title, unique in the experiment. It is the ``origin`` of its data and the first half
  of its quantities' keys (``f'{title}/{quantity}'``), so it cannot hold a ``/``.
- ``info``: ``type`` (the device's discovery name), ``init`` (open it when the experiment loads) and
  ``controller_ID`` (tells apart two devices of the same class, as for actuators and detectors).
- ``settings``: the device class's **connection settings** (its params marked ``'connection': True``, see
  :mod:`pymodaq.control_modules.devices.connection`): what reaches the hardware. The other settings belong to
  the states. An older entry holding them all still loads: the Dashboard keeps the connection settings only.
- ``quantities``: one checkbox per row of the device (a measurement, or a control with its readback and the
  controls merged into it), ticked when its toolbar is shown in the Dashboard (see :func:`default_in_use`). The
  Instruments panel's ticks are written back here.
- ``quantity_settings``: the settings set for each row's quantity (a group by the quantity heading the row, then a
  value by setting, see :func:`~pymodaq.utils.managers.instruments.model.quantity_setting_defaults`); one at its
  default is left out. An older entry without it loads with defaults.
- ``setting_quantities``: the settings entries the user made quantities of the device (right-click in its settings
  tree), by name: ``control`` or ``measurement``; each has its line in ``quantities``. An older entry without it loads
  with none.
- ``hidden_parts``: the quantities not shown in the row holding them (a readback, a merged control), by name, ticked
  while hidden. Only the ones once hidden are there; an older entry without it shows them all.
- ``row_names``: the name given to each row, by the quantity heading it; empty for its default name (its
  device's title, then its quantity's label). Unique among all rows, legacy modules included. An older entry
  without it loads with default names.

The device class is imported when an entry is added, not when the menu is built: the menu lists the names
from the package metadata only. An older PyMoDAQ, unaware of the type, reads the group as a plain ``group``
(``ioxml.walk_xml_to_parameter``) and ignores it.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from pymodaq_gui.parameter import Parameter
from pymodaq_gui.parameter.pymodaq_ptypes import GroupParameter, registerParameterType
from pymodaq_utils.categorizing import find_last_index
from pymodaq_utils.logger import get_module_name, set_logger

from pymodaq.utils.managers.modules.utils import ModuleType

logger = set_logger(get_module_name(__file__))

DEVICE_GROUP = ModuleType.Device.value
DEVICE_GROUP_PARAM = {'title': 'Devices:', 'name': DEVICE_GROUP, 'type': 'groupdevice'}
ROW_NAMES = 'row_names'  # the group of the names given to a device's rows, in its entry
HIDDEN_PARTS = 'hidden_parts'  # the group of the quantities not shown in the row holding them, in its entry
QUANTITY_SETTINGS = 'quantity_settings'  # the group of the settings set for a device's quantities, in its entry
SETTING_QUANTITIES = 'setting_quantities'  # the group of the settings entries the user made quantities, in its entry
QUANTITY_SETTING_PARAMS = {  # how each setting is written in an entry
    'wait_time': {'title': 'Wait time (ms):', 'type': 'int', 'min': 0},
    'timeout': {'title': 'Timeout (s):', 'type': 'float', 'min': 0},
    'epsilon': {'title': 'Epsilon:', 'type': 'float', 'min': 0},
    'bounds': {'title': 'Bounds:', 'type': 'str'},  # JSON: [lo, hi] or the allowed values (quantity_setting_defaults)
}


@dataclass
class DeviceInfo:
    """One device of an experiment, as the Dashboard needs it to load the device"""

    title: str
    device: str  # its discovery name, see pymodaq.control_modules.devices.discovery
    controller_id: int = 0
    do_init: bool = True
    settings_state: dict | None = None  # for DeviceRegistry.attach's params_state
    in_use: set[str] = field(default_factory=set)  # the rows shown, by the name of the quantity heading each
    names: dict[str, str] = field(default_factory=dict)  # the names given to rows, by the quantity heading each
    quantity_settings: dict[str, dict[str, object]] = field(default_factory=dict)  # by heading quantity, then name
    setting_quantities: dict[str, str] = field(default_factory=dict)  # settings entries made quantities: 'control'...
    hidden_parts: set[str] = field(default_factory=set)  # the quantities not shown in the row holding them


def row_heads(capabilities) -> list:
    """The quantities heading a row, in order: a readback is shown in its control's row, a merged control in its
    target's"""
    return capabilities.rows()[0]


def default_in_use(capabilities) -> set[str]:
    """The rows ticked in a new entry: every measurement's and every continuous control's.

    A discrete control (declared with ``values=``) with a row of its own is left unticked: a selector or a
    switch, it is rarely what a scan or a viewer is about.
    """
    from pymodaq.control_modules.devices.capabilities import Access
    return {q.name for q in row_heads(capabilities) if q.access is Access.MEASUREMENT or not q.values}


def device_entry(device: str, title: str, name: str, controller_id: int = 0, device_class: type | None = None) -> dict:
    """The parameter dict of one entry of the Devices group, for the device class named *device*

    Parameters
    ----------
    device : str
        The discovery name of the device.
    title : str
        The title of the device in the experiment.
    name : str
        The name of the entry's parameter (``device00``, ``device01`` ...).
    controller_id : int
        Tells apart two devices of the same class.
    device_class : type, optional
        The class, if already imported; by default it is loaded from its entry point.
    """
    from pymodaq.control_modules.devices.capabilities import Capabilities
    from pymodaq.control_modules.devices.connection import connection_params
    from pymodaq.control_modules.devices.discovery import load_device_class
    from pymodaq.utils.managers.instruments.model import quantity_label

    klass = load_device_class(device) if device_class is None else device_class
    capabilities = Capabilities.from_device(klass)
    in_use = default_in_use(capabilities)
    return {
        'title': title, 'name': name, 'type': 'group', 'removable': True,
        'children': [
            {'title': 'Name:', 'name': 'name', 'type': 'str', 'value': title},
            {'title': 'Info:', 'name': 'info', 'type': 'group', 'expanded': False, 'children': [
                {'title': 'Type:', 'name': 'type', 'type': 'str', 'value': device, 'readonly': True},
                {'title': 'Init?:', 'name': 'init', 'type': 'bool', 'value': True},
                {'title': 'Controller ID:', 'name': 'controller_ID', 'type': 'int', 'value': controller_id},
            ]},
            {'title': 'Settings:', 'name': 'settings', 'type': 'group', 'expanded': False,
             'children': connection_params(getattr(klass, 'params', []))},
            {'title': 'Rows shown:', 'name': 'quantities', 'type': 'group', 'children': [
                {'title': quantity_label(q), 'name': q.name, 'type': 'bool', 'value': q.name in in_use}
                for q in row_heads(capabilities)]},
            {'title': 'Row names:', 'name': ROW_NAMES, 'type': 'group', 'expanded': False, 'children': [
                row_name_param(quantity_label(q), q.name) for q in row_heads(capabilities)]},
        ]}


def row_name_param(label: str, head: str, name: str = '') -> dict:
    """The entry of a row's name in a device entry: empty for its default name"""
    return {'title': label, 'name': head, 'type': 'str', 'value': name,
            'tip': 'The name of the row: empty for its default one (the device, then the quantity)'}


def add_device_entry(group: Parameter, device: str, title: str, controller_id: int) -> Parameter:
    """Add an entry to the Devices group *group* of an experiment, for the device class named *device*"""
    index = find_last_index(group.children(), DEVICE_GROUP, format_string='02.0f')
    return group.addChild(device_entry(device, title=title, name=f'{DEVICE_GROUP}{index}',
                                       controller_id=controller_id))


class ExperimentScalableGroupDevice(GroupParameter):
    """The Devices group of an experiment: its Add menu lists the installed devices"""

    def __init__(self, **opts):
        from pymodaq.control_modules.devices.discovery import get_device_names

        opts['type'] = 'groupdevice'
        opts['addText'] = 'Add'
        opts['addMenu'] = get_device_names()
        super().__init__(**opts)

    def addNew(self, typ):
        device = typ[-1] if isinstance(typ, (tuple, list)) else typ
        index = find_last_index(self.children(), DEVICE_GROUP, format_string='02.0f')
        taken = [child['info', 'controller_ID'] for child in self.children()
                 if child['info', 'type'] == device]
        add_device_entry(self, device, title=f'{device}_{index}', controller_id=max(taken, default=-1) + 1)


registerParameterType('groupdevice', ExperimentScalableGroupDevice, override=True)


def ensure_device_group(settings: Parameter) -> None:
    """Add an empty Devices group to an experiment saved before devices existed"""
    if DEVICE_GROUP not in [child.name() for child in settings.children()]:
        settings.addChild(dict(DEVICE_GROUP_PARAM))


def _settings_state(settings: Parameter) -> dict:
    """The state of an entry's settings, without the group's own name and title (make_plugin_settings keeps its
    own)"""
    return {'children': settings.saveState(filter='user').get('children', {})}


def device_entry_of(settings: Parameter, title: str) -> Parameter | None:
    """The entry of the device titled *title* in an experiment, if any"""
    if DEVICE_GROUP not in [child.name() for child in settings.children()]:
        return None
    for child in settings.child(DEVICE_GROUP).children():
        if child['name'] == title:
            return child
    return None


def _row_names_of(entry: Parameter) -> list[Parameter]:
    """The row names of a device *entry*: none in an entry saved before rows had names"""
    if ROW_NAMES not in [child.name() for child in entry.children()]:
        return []
    return entry.child(ROW_NAMES).children()


def set_row_name_in_entry(entry: Parameter, head: str, name: str) -> None:
    """Write the name given to the row *head* ('' for its default one) in a device *entry*, adding the group or
    the row's line to an entry saved without them"""
    if ROW_NAMES not in [child.name() for child in entry.children()]:
        if not name:
            return
        entry.addChild({'title': 'Row names:', 'name': ROW_NAMES, 'type': 'group', 'expanded': False})
    group = entry.child(ROW_NAMES)
    if head in [child.name() for child in group.children()]:
        group.child(head).setValue(name)
    elif name:
        label = entry.child('quantities', head).title() if head in [
            child.name() for child in entry.child('quantities').children()] else head
        group.addChild(row_name_param(label, head, name))


def _hidden_parts_of(entry: Parameter) -> set[str]:
    """The quantities of a device *entry* not shown in their row: none in an entry saved before"""
    if HIDDEN_PARTS not in [child.name() for child in entry.children()]:
        return set()
    return {part.name() for part in entry.child(HIDDEN_PARTS).children() if part.value()}


def set_part_hidden_in_entry(entry: Parameter, name: str, label: str, hidden: bool) -> None:
    """Write whether the quantity *name* is hidden in its row in a device *entry*; one shown is taken out"""
    if HIDDEN_PARTS not in [child.name() for child in entry.children()]:
        if not hidden:
            return
        entry.addChild({'title': 'Hidden in their row:', 'name': HIDDEN_PARTS, 'type': 'group', 'expanded': False})
    group = entry.child(HIDDEN_PARTS)
    if name in [child.name() for child in group.children()]:
        group.removeChild(group.child(name))
    if hidden:
        group.addChild({'title': label, 'name': name, 'type': 'bool', 'value': True})
    elif not group.children():
        entry.removeChild(group)  # as before anything was hidden: not an unsaved change


def _quantity_settings_of(entry: Parameter) -> dict[str, dict[str, object]]:
    """The settings set for the quantities of a device *entry*: none in an entry saved before"""
    if QUANTITY_SETTINGS not in [child.name() for child in entry.children()]:
        return {}
    return {group.name(): {leaf.name(): leaf.value() for leaf in group.children()}
            for group in entry.child(QUANTITY_SETTINGS).children() if group.children()}


def set_quantity_setting_in_entry(entry: Parameter, head: str, name: str, value) -> None:
    """Write the setting *name* of the quantity heading the row *head* in a device *entry*; None (its default)
    takes it out. The group and the quantity's line are added to an entry saved without them."""
    if QUANTITY_SETTINGS not in [child.name() for child in entry.children()]:
        if value is None:
            return
        entry.addChild({'title': 'Quantity settings:', 'name': QUANTITY_SETTINGS, 'type': 'group',
                        'expanded': False})
    settings = entry.child(QUANTITY_SETTINGS)
    if head not in [child.name() for child in settings.children()]:
        if value is None:
            return
        label = entry.child('quantities', head).title() if head in [
            child.name() for child in entry.child('quantities').children()] else head
        settings.addChild({'title': label, 'name': head, 'type': 'group'})
    group = settings.child(head)
    if name in [child.name() for child in group.children()]:
        if value is None:
            group.removeChild(group.child(name))
        else:
            group.child(name).setValue(value)
    elif value is not None:
        group.addChild(dict(QUANTITY_SETTING_PARAMS[name], name=name, value=value))


def _setting_quantities_of(entry: Parameter) -> dict[str, str]:
    """The settings entries made quantities in a device *entry*, by name: 'control' or 'measurement'"""
    if SETTING_QUANTITIES not in [child.name() for child in entry.children()]:
        return {}
    return {child.name(): child.value() for child in entry.child(SETTING_QUANTITIES).children()}


def set_setting_quantities_in_entry(entry: Parameter, quantities: dict[str, tuple[str, str]]) -> None:
    """Write the settings entries made quantities in a device *entry*: by name, (``'control'`` or
    ``'measurement'``, label). A new one also gets its line in the rows shown, ticked; one no longer there takes its
    lines out of the rows shown, the row names and the quantity settings."""
    names = [child.name() for child in entry.children()]
    before = _setting_quantities_of(entry)
    if SETTING_QUANTITIES not in names:
        if not quantities:
            return
        entry.addChild({'title': 'Settings used as quantities:', 'name': SETTING_QUANTITIES, 'type': 'group',
                        'expanded': False})
    group = entry.child(SETTING_QUANTITIES)
    group.clearChildren()
    group.addChildren([{'title': label, 'name': name, 'type': 'list', 'limits': ['control', 'measurement'],
                        'value': access} for name, (access, label) in quantities.items()])
    shown = entry.child('quantities')
    for name, (access, label) in quantities.items():
        if name not in [child.name() for child in shown.children()]:
            shown.addChild({'title': label, 'name': name, 'type': 'bool', 'value': True})
    for name in set(before) - set(quantities):
        for group_name in ('quantities', ROW_NAMES, QUANTITY_SETTINGS):
            if group_name in [child.name() for child in entry.children()]:
                group = entry.child(group_name)
                if name in [child.name() for child in group.children()]:
                    group.removeChild(group.child(name))


def devices_from_experiment(settings: Parameter) -> list[DeviceInfo]:
    """The devices of an experiment, in their order in the Devices group

    Raises
    ------
    ValueError
        if two devices share a title, or a title holds a '/'
    """
    if DEVICE_GROUP not in [child.name() for child in settings.children()]:
        return []
    devices = []
    for child in settings.child(DEVICE_GROUP).children():
        title = child['name']
        if '/' in title:
            raise ValueError(f"The device title {title!r} cannot hold a '/': it separates device and quantity "
                             f"in the keys")
        if title in [device.title for device in devices]:
            raise ValueError(f'Two devices of the experiment are titled {title!r}: a title must be unique')
        devices.append(DeviceInfo(
            title=title,
            device=child['info', 'type'],
            controller_id=child['info', 'controller_ID'],
            do_init=child['info', 'init'],
            settings_state=_settings_state(child.child('settings')),
            in_use={quantity.name() for quantity in child.child('quantities').children() if quantity.value()},
            names={row.name(): row.value() for row in _row_names_of(child) if row.value()},
            quantity_settings=_quantity_settings_of(child),
            setting_quantities=_setting_quantities_of(child),
            hidden_parts=_hidden_parts_of(child),
        ))
    return devices
