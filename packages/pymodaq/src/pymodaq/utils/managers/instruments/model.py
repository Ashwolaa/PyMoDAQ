"""What the Instruments panel shows, in one model its views share.

An :class:`Instrument` is what one opens and closes: a Capabilities device (:class:`DeviceInstrument`), or a
legacy controller - a master ``DAQ_Move``/``DAQ_Viewer`` with the slaves sharing its controller
(:class:`LegacyInstrument`). Its :class:`Item` children are what one scans and records: a device's quantities,
or the legacy modules. Each item has a role (control or measurement), a status and the owner triggering it.

:class:`InstrumentsModel` holds the instruments and, for the devices, which rows are in use (ticked: their
toolbar is shown in the Dashboard) and where each row is placed. Only a quantity heading a row is ticked: a
readback is shown in its control's row, a merged control in its target's. A view only reads the model and asks
it for changes, so a tick in one view is the same tick in every other: there is one source of truth.

Statuses use the :class:`~pymodaq_gui.utils.status_palette.Status` names: ``off`` (closed), ``idle``,
``running`` (acquired or driven by an owner), ``error`` (the last operation failed).
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Callable, Iterable

from qtpy.QtCore import QObject, Signal

from pymodaq_gui.utils.status_palette import Status
from pymodaq_utils.enums import StrEnum
from pymodaq_utils.logger import get_module_name, set_logger

from pymodaq.control_modules.devices.capabilities import Access
from pymodaq.control_modules.devices.connection import connection_settings, is_connection
from pymodaq.control_modules.devices.controller import Controller, Owner

if TYPE_CHECKING:
    from pymodaq.control_modules.daq_move import DAQ_Move
    from pymodaq.control_modules.daq_viewer import DAQ_Viewer

logger = set_logger(get_module_name(__file__))


def quantity_setting_defaults() -> dict[str, object]:
    """The settings of a device row's quantity, with their default values: what a row has until one is set (see
    :meth:`InstrumentsModel.quantity_setting`). Only the ones with a behaviour behind them are listed.

    - ``wait_time`` (ms): the pause from the end of a reading to the start of the next, while grabbed (a control:
      its readback's refresh).
    - ``timeout`` (s): how long a read, or a write and its settling, of the quantity may take before it fails (see
      :meth:`~pymodaq.control_modules.devices.controller.Controller.set_timeout`); None, the default, keeps the
      quantity's own (:meth:`~pymodaq.control_modules.devices.controller.Controller.default_timeout`).
    - ``epsilon`` (the control's units): a control with a readback, how close its readback must come to its target
      for a write to be settled (see :meth:`~pymodaq.control_modules.devices.controller.Controller.set_epsilon`); None,
      the default, keeps the declared one.
    - ``bounds``: what a control may be set to, narrowing its declared range (see
      :meth:`~pymodaq.control_modules.devices.controller.Controller.set_bounds`), as a JSON text: ``[lo, hi]`` (null:
      open) for a continuous control, the allowed values' labels for a discrete one; None, the default: no bounds.
    """
    from pymodaq_utils.config import GlobalConfig
    return {'wait_time': int(GlobalConfig()('pymodaq', 'device_window', 'grab_period_ms')), 'timeout': None,
            'epsilon': None, 'bounds': None}


class Role(StrEnum):
    CONTROL = 'control'  # an actuator, for the extensions
    MEASUREMENT = 'measurement'  # a detector, for the extensions


class Placement(StrEnum):
    """Where an in-use row of a device is shown"""
    COMMON = 'common'  # with the others of its role: controls with the actuators, viewers with the detectors
    DEVICE = 'device'  # in its device's own dock


TAKE_OVER_OWNER = Owner.USER  # the owner named to the one losing a quantity taken over from the panel


def quantity_key(device: str, quantity: str) -> str:
    """The stable key of a device's quantity, the one presets, states and saved scans store"""
    return f'{device}/{quantity}'


def split_key(key: str) -> tuple[str, str]:
    """(device title, quantity name) of a key made by :func:`quantity_key`"""
    device, _, quantity = key.partition('/')
    return device, quantity


def quantity_role(quantity) -> Role:
    """A quantity's role, or a row's (anything with an access)"""
    return Role.MEASUREMENT if quantity.access is Access.MEASUREMENT else Role.CONTROL


def quantity_label(quantity) -> str:
    """The text shown for a quantity: its label, its name made readable if it was given none"""
    return quantity.label


@dataclass
class Detail:
    """One line of an instrument's Details, what its experiment says of it: a fact for the panel to show, never a
    widget. An edit comes back to the instrument as ``set_detail(path, value)``."""

    path: tuple  # what identifies it to its instrument
    name: str  # unique among its instrument's details
    title: str
    type: str  # a parameter type: 'int', 'bool', 'str', 'list'...
    value: object
    readonly: bool = False
    readonly_while_open: bool = False  # applied at opening (a connection setting)
    tip: str = ''
    group: str = ''  # shown under a sub-group of this title when the instrument's details have several
    options: dict = field(default_factory=dict)  # limits, min, max, suffix...: as the parameter takes them


@dataclass(frozen=True)
class Description:
    """What an item is, in words: the panel's columns"""

    kind: str  # 'control', 'measurement', 'readback', or a legacy module's 'actuator', 'detector'
    values: str = ''  # its range, its allowed values or the shape of its data
    units: str = ''
    docs: str = ''


def _values_text(quantity) -> str:
    """The allowed values of a quantity, its range, or the shape of its data"""
    if quantity.values:
        return ', '.join(str(value) for value in quantity.values)
    if quantity.lo is not None and quantity.hi is not None:
        return f'{quantity.lo:g} to {quantity.hi:g}'
    if quantity.lo is not None:
        return f'from {quantity.lo:g}'
    if quantity.hi is not None:
        return f'up to {quantity.hi:g}'
    if tuple(quantity.shape) == (1,):
        return ''
    sizes = [str(size) if size is not None else '?' for size in quantity.shape]
    points = f'{sizes[0]} points' if len(sizes) == 1 else ' × '.join(sizes)
    return f'{len(sizes)}D' if set(sizes) == {'?'} else f'{len(sizes)}D, {points}'


@dataclass(eq=False)
class Item:
    """One child of an instrument: a quantity of a device, or a module of a legacy controller"""

    key: str  # 'device/quantity' for a quantity, the module's title for a legacy module
    name: str  # the quantity's name, or the module's title
    label: str
    role: Role
    instrument: 'Instrument'
    tickable: bool  # only a quantity heading a row of a device is ticked in or out of use
    status: Status = Status.OFF
    owner: str | None = None


class Instrument(QObject):
    """One row of the panel: something one opens, closes and configures

    The panel and the model drive any instrument through this interface only: what it states of itself
    (:attr:`removable`, :attr:`accepts_slaves`, :attr:`has_own_dock`, :attr:`removed_along`), its :meth:`details`,
    its rows (:attr:`row_heads`, :meth:`channels`; none for a legacy controller), who launches them
    (:meth:`claimed`) and :meth:`take_over`.
    """

    status_changed = Signal()  # its own status
    item_changed = Signal(object)  # an Item whose status or owner changed
    settings_shown_changed = Signal(bool)  # its settings were shown or hidden
    details_changed = Signal()  # what its details hold changed (see details): the panel shows them again
    detail_edited = Signal(object, object)  # (path, value): a detail edited through set_detail, for the experiment
    quantities_changed = Signal(list, list)  # (heads of the rows added, names of the quantities removed)

    removable = True  # the user may remove it (the panel's Remove)
    accepts_slaves = False  # a Slave may be added to it (a legacy Master)
    has_own_dock = False  # its rows can be placed in a dock of its own (a device)

    def __init__(self, title: str, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.title = title
        self.items: list[Item] = []
        self.status = Status.OFF
        self.row_heads: list[str] = []  # the quantities heading a row, in order (none: no rows)
        self._channels: dict[str, list[str]] = {}  # by head: the quantities its row shows
        self._row_of: dict[str, str] = {}  # by quantity: the head of its row
        self._connections: list[tuple[object, Callable[..., object]]] = []  # to what outlives it: see dispose

    @property
    def removed_along(self) -> list[str]:
        """What goes with it when it is removed (a legacy Master's Slaves), named when the removal is asked"""
        return []

    def details(self) -> list[Detail]:
        """What its experiment says of it, as it is now"""
        return []

    def set_detail(self, path: tuple, value) -> None:
        """A detail edited by the user; :attr:`detail_edited` follows when the experiment is to know it"""
        raise KeyError(path)

    def row_of(self, name: str) -> str:
        """The quantity heading the row *name* is shown in: its own, its control's for a readback, its target's
        for a merged control"""
        return self._row_of[name]

    def describe(self, name: str) -> Description:
        """What the item *name* is: its role at least"""
        return Description('control' if self.item_named(name).role == Role.CONTROL else 'measurement')

    def item_named(self, name: str) -> Item:
        return next(item for item in self.items if item.name == name)

    def in_a_row(self, name: str) -> bool:
        return name in self._row_of

    def row_key(self, name: str) -> str:
        return quantity_key(self.title, self.row_of(name))

    def channels(self, head: str) -> list[str]:
        """The quantities *head*'s row shows: itself, its readback, the controls merged into it"""
        return list(self._channels[head])

    def claimed(self, head: str) -> dict[str, str]:
        """{quantity: owner} for the quantities of *head*'s row someone launches (moves or acquires)"""
        return {}

    def take_over(self, name: str) -> None:
        """Take the launching of *name* back from its owner (its row's Take over)"""

    def _connect(self, signal, slot: Callable[..., object]) -> None:
        """Connect *slot* to a signal of an object that may outlive this instrument, undone by :meth:`dispose`"""
        signal.connect(slot)
        self._connections.append((signal, slot))

    def dispose(self) -> None:
        """Let go of what it listens to, once out of the panel

        What it listens to (a controller another device shares, a legacy module) may outlive it, and a slot
        capturing it would keep it alive, and with it everything built for it.
        """
        for signal, slot in self._connections:
            try:
                signal.disconnect(slot)
            except (TypeError, RuntimeError):  # its sender was deleted already
                pass
        self._connections.clear()

    settings_shown = False  # whether its settings are shown (see show_settings)

    @property
    def initialized(self) -> bool:
        raise NotImplementedError

    def initialize(self, do_init: bool = True) -> None:
        """Open (or close, *do_init* False) the instrument"""
        raise NotImplementedError

    def show_settings(self, show: bool = True) -> None:
        raise NotImplementedError

    def item(self, key: str) -> Item:
        for item in self.items:
            if item.key == key:
                return item
        raise KeyError(key)

    def _set_status(self, status: Status) -> None:
        if status != self.status:
            self.status = status
            self.status_changed.emit()

    def _set_item(self, item: Item, status: Status | None = None, owner: object = ...) -> None:
        changed = False
        if status is not None and status != item.status:
            item.status = status
            changed = True
        if owner is not ... and owner != item.owner:
            item.owner = owner
            changed = True
        if changed:
            self.item_changed.emit(item)


class DeviceInstrument(Instrument):
    """A Capabilities device, driven through its :class:`Controller` only

    Where its settings are shown is the host's to decide: :meth:`show_settings` calls
    :attr:`settings_requested` (``callable(show: bool)``) when the host has set it.

    Parameters
    ----------
    controller : Controller
        The device's controller, from :meth:`DeviceRegistry.attach`.
    title : str
        The device's title in the Dashboard, the first half of its quantities' keys.
    controller_id : int
        Tells apart two devices of the same class, as in its experiment entry.
    open_at_load : bool
        Whether its experiment opens it at load (its entry's ``Init?``); changed through
        :meth:`InstrumentsModel.set_open_at_load`.
    """

    has_own_dock = True

    def __init__(self, controller: Controller, title: str, controller_id: int = 0, open_at_load: bool = True,
                 pending_setting_quantities: dict[str, str] | None = None, parent: QObject | None = None) -> None:
        super().__init__(title, parent)
        self.controller = controller
        self.controller_id = controller_id
        self.open_at_load = open_at_load
        self.settings_shown = False
        self.settings_requested = None  # the host's callable(show: bool), see show_settings
        self._device_error = False
        self._failed: set[str] = set()
        # settings entries to make quantities once the device is open (the plugin adds them in open()): by name
        self.pending_setting_quantities: dict[str, str] = dict(pending_setting_quantities or {})
        self._build_items()
        self._connect(controller.quantities_changed, self._on_quantities_changed)
        self._connect(controller.quantity_updated, self._on_quantity_updated)

        self._connect(controller.device_status, self._on_status)
        self._connect(controller.device_error, self._on_device_error)
        self._connect(controller.read_failed, self._on_failed)
        self._connect(controller.write_failed, self._on_failed)
        for signal in (controller.new_reading, controller.written, controller.settled):
            self._connect(signal, self._on_answer)
        self._connect(controller.owner_changed, self._on_owner)
        self._connect(controller.subscribe_requested, self._on_subscribe_requested)
        self._connect(controller.poll_stopped, self._refresh)
        self._connect(controller.settings.sigTreeStateChanged, self._on_settings_changed)
        self._refresh_all()

    def _build_items(self) -> None:
        """Its rows and items, from its controller's quantities as they are now"""
        caps = self.controller.capabilities
        heads, _merged_into = caps.rows()
        self.row_heads = [q.name for q in heads]
        self._channels = {head: caps.channels(head) for head in self.row_heads}
        self._row_of = {name: head for head, names in self._channels.items() for name in names}
        self.items = [Item(key=quantity_key(self.title, quantity.name), name=quantity.name,
                           label=quantity_label(quantity), role=quantity_role(quantity), instrument=self,
                           tickable=quantity.name in self._channels)
                      for quantity in caps.quantities]

    def describe(self, name: str) -> Description:
        quantity = self.controller.quantity(name)
        if quantity.access is not Access.MEASUREMENT:
            kind = 'control'
        else:  # shown in another one's row: the readback of its control
            kind = 'measurement' if self._row_of.get(name, name) == name else 'readback'
        return Description(kind, _values_text(quantity), str(quantity.units), quantity.docs)

    def _on_quantity_updated(self, name: str) -> None:
        """The setting backing it got another range or unit"""
        self.item_changed.emit(self.item(quantity_key(self.title, name)))

    def _on_quantities_changed(self, _added: list, _removed: list) -> None:
        """A settings entry made a quantity, or no longer (see Controller.add_setting_quantity): its rows and items
        follow, then :attr:`quantities_changed` says which"""
        old_heads, old_names = set(self.row_heads), {item.name for item in self.items}
        self._build_items()
        names = {item.name for item in self.items}
        self._failed &= names
        self._refresh_all()
        self.quantities_changed.emit([head for head in self.row_heads if head not in old_heads],
                                     sorted(old_names - names))

    @property
    def initialized(self) -> bool:
        return self.controller.connected

    def initialize(self, do_init: bool = True) -> None:
        if do_init:
            self.controller.open_device()
        else:
            self.controller.close_device()

    def show_settings(self, show: bool = True) -> None:
        changed = show != self.settings_shown
        self.settings_shown = show
        if self.settings_requested is not None:
            self.settings_requested(show)
        if changed:
            self.settings_shown_changed.emit(show)

    # ── Details: what its experiment says of it ──

    CONNECTION = 'connection'  # the first element of a connection setting's detail path

    def details(self) -> list[Detail]:
        """Its controller ID (read-only), whether it opens at load, then its connection settings (see
        :mod:`~pymodaq.control_modules.devices.connection`), applied at opening: read-only while it is open"""
        details = [
            Detail(path=('controller_id',), name='controller_id', title='Controller ID:', type='int',
                   value=self.controller_id, readonly=True,
                   tip='Tells apart two devices of the same class, set when the device is added'),
            Detail(path=('open_at_load',), name='open_at_load', title='Open at load:', type='bool',
                   value=self.open_at_load, tip='Open it when the experiment loads')]
        for path, param in connection_settings(self.controller.settings):
            options = {key: param.opts[key] for key in _CONNECTION_OPTIONS if key in param.opts}
            tip = param.opts.get('tip', '')
            tip = (tip + '\n' if tip else '') + 'Applied at opening: read-only while the device is open'
            details.append(Detail(path=(self.CONNECTION, *path), name='connection__' + '__'.join(path),
                                  title=param.opts.get('title', param.name()), type=param.type(),
                                  value=param.value(), readonly_while_open=True, options=options, tip=tip))
        return details

    def set_detail(self, path: tuple, value) -> None:
        """Open at load (for the experiment: :attr:`detail_edited`), or a connection setting: the device's own
        settings take it (the Dashboard writes them back to the experiment)"""
        if path == ('open_at_load',):
            if self.open_at_load != value:
                self.open_at_load = value
                self.detail_edited.emit(path, value)
        elif path[:1] == (self.CONNECTION,):
            self.controller.settings.child(*path[1:]).setValue(value)
        else:
            raise KeyError(path)

    def _on_settings_changed(self, _param, changes) -> None:
        """Its own settings changed: a connection setting is one of its details"""
        if any(change == 'value' and is_connection(param) for param, change, _data in changes):
            self.details_changed.emit()

    def claimed(self, head: str) -> dict[str, str]:
        """{quantity: owner} for the quantities of *head*'s row someone launches (moves or acquires). Only launching
        is owned: their readings are shown to anyone"""
        owners = {name: self.controller.owner_of(name) for name in self._channels[head]}
        return {name: owner for name, owner in owners.items() if owner is not None}

    def take_over(self, name: str) -> None:
        """Take the launching of *name* back from its owner, for its row's toolbar: forced, the owner gets
        ``ownership_lost`` (PyMoDAQ's extensions stop their run), then let go, so *name* is free again"""
        if self.controller.owner_of(name) is not None:
            self.controller.claim([name], TAKE_OVER_OWNER, force=True)
            self.controller.release([name], TAKE_OVER_OWNER)

    def _status_of(self, name: str) -> Status:
        if not self.controller.connected:
            return Status.OFF
        if name in self._failed:
            return Status.ERROR
        if self.controller.owner_of(name) is not None or self.controller.is_polled(name):
            return Status.RUNNING
        return Status.IDLE

    def _refresh(self, name: str) -> None:
        if name in self._row_of:
            self._set_item(self.item(quantity_key(self.title, name)), status=self._status_of(name),
                           owner=self.controller.owner_of(name))

    def _refresh_all(self) -> None:
        for item in self.items:
            self._refresh(item.name)
        if not self.controller.connected:
            self._set_status(Status.ERROR if self.controller.open_failed else Status.OFF)
        else:
            self._set_status(Status.ERROR if self._device_error else Status.IDLE)

    def _on_status(self, connected: bool, _info: str) -> None:
        self._device_error = False
        self._failed.clear()
        self._refresh_all()
        if connected and self.pending_setting_quantities:
            self._add_pending_setting_quantities()

    def _add_pending_setting_quantities(self) -> None:
        """The settings entries of the experiment the plugin added in open(): made quantities now (the device thread
        sends the entries it added before its status, in order, so the settings tree holds them already). One it
        still lacks stays pending, for the next opening."""
        for name, access in list(self.pending_setting_quantities.items()):
            try:
                self.controller.add_setting_quantity(name, access)
            except ValueError as error:
                logger.warning(f'{self.title}: the setting {name!r} cannot be used as a quantity yet: {error}')
                continue
            del self.pending_setting_quantities[name]

    def _on_device_error(self, _message: str) -> None:
        self._device_error = True
        self._refresh_all()

    def _on_failed(self, name: str, _message: str) -> None:
        self._failed.add(name)
        self._refresh(name)

    def _on_subscribe_requested(self, subscription) -> None:
        self._refresh(subscription.channel)

    def _on_answer(self, name: str, *_args) -> None:
        if name in self._failed:
            self._failed.discard(name)
        self._refresh(name)

    def _on_owner(self, name: str, _owner: object) -> None:
        self._refresh(name)


_CONNECTION_OPTIONS = ('limits', 'min', 'max', 'step', 'suffix', 'siPrefix', 'decimals', 'units')

_LED_TO_STATUS = {'uninitialized': Status.OFF, 'idle': Status.IDLE, 'busy': Status.RUNNING, 'error': Status.ERROR}


def _is_actuator(module) -> bool:
    from pymodaq.control_modules.daq_move import DAQ_Move
    return isinstance(module, DAQ_Move)


class LegacyInstrument(Instrument):
    """A legacy controller: a master ``DAQ_Move``/``DAQ_Viewer`` and the slaves sharing its controller

    Driven through the modules' public API only; their own toolbars keep working as before. **Ini.** opens the
    master first and the slaves once it is open (they use its controller), and closes them the other way
    round. **Settings** shows the master's; each module's own Settings button stays in its toolbar.

    Parameters
    ----------
    modules : list
        The master, then its slaves.
    details : dict, optional
        What its experiment says of each module, by module title: ``[(title, value), ...]`` (shown read-only).
    """

    def __init__(self, modules: list['DAQ_Move | DAQ_Viewer'], details: dict[str, list] | None = None,
                 parent: QObject | None = None) -> None:
        super().__init__(modules[0].title, parent)
        self.modules = list(modules)
        # what its experiment says of each module, by module title: the Detail dicts of legacy_detail_params
        self.entry_details: dict[str, list] = {title: shown for title, shown in (details or {}).items() if shown}
        self._pending_slaves = False
        for module in self.modules:
            self.items.append(Item(key=module.title, name=module.title, label=module.title,
                                   role=Role.CONTROL if _is_actuator(module) else Role.MEASUREMENT,
                                   instrument=self, tickable=False))
            led = getattr(getattr(module, 'ui', None), 'status_led', None)
            if led is not None:
                self._connect(led.state_changed, lambda _state, module=module: self._refresh(module))
            self._connect(module.init_signal, lambda _done, module=module: self._refresh(module))
        self._connect(self.master.init_signal, self._on_master_init)
        ui = getattr(self.master, 'ui', None)
        if hasattr(ui, 'has_action') and ui.has_action('show_settings'):  # its own Settings button: the panel's follows
            self._connect(ui.get_action('show_settings').toggled, self.settings_shown_changed)
        for module in self.modules:
            self._refresh(module)

    accepts_slaves = True

    def describe(self, name: str) -> Description:
        return Description('actuator' if self.item_named(name).role == Role.CONTROL else 'detector')

    @property
    def master(self):
        return self.modules[0]

    @property
    def removed_along(self) -> list[str]:
        """Its Slaves: they share its controller, so they go with it"""
        return [module.title for module in self.slaves]

    def details(self) -> list[Detail]:
        """What its experiment entries hold of each module (see
        :func:`~pymodaq.utils.managers.experiment.experiment_manager.legacy_detail_params`), grouped by module"""
        details = []
        for title, shown in self.entry_details.items():
            for index, entry in enumerate(shown):
                options = {key: value for key, value in entry.items()
                           if key not in ('title', 'type', 'value', 'readonly', 'tip', 'detail_path', 'name')}
                details.append(Detail(path=(title, *entry['detail_path']), name=f'detail{index}',
                                      title=entry.get('title', ''), type=entry.get('type', 'str'),
                                      value=entry.get('value'), readonly=bool(entry.get('readonly', False)),
                                      tip=entry.get('tip', ''), group=title, options=options))
        return details

    def set_detail(self, path: tuple, value) -> None:
        """A module's detail (*path*: its title, then the path in its entry), for the experiment, applied at the next
        load: :attr:`detail_edited`"""
        title, entry_path = path[0], tuple(path[1:])
        for entry in self.entry_details.get(title, []):
            if tuple(entry.get('detail_path', ())) == entry_path:
                if entry['value'] != value:
                    entry['value'] = value
                    self.detail_edited.emit(tuple(path), value)
                return
        raise KeyError(path)

    def set_entry_details(self, entry_details: dict[str, list]) -> None:
        """What another experiment says of its modules (the same modules kept)"""
        if entry_details != self.entry_details:
            self.entry_details = entry_details
            self.details_changed.emit()

    @property
    def slaves(self) -> list:
        return self.modules[1:]

    @property
    def initialized(self) -> bool:
        return bool(self.master.initialized_state)

    def initialize(self, do_init: bool = True) -> None:
        if do_init:
            if self.initialized:
                self._init_slaves()
            else:
                self._pending_slaves = True
                self.master.init_hardware_ui(True)
        else:
            self._pending_slaves = False
            for module in reversed(self.slaves):
                module.init_hardware_ui(False)
            self.master.init_hardware_ui(False)

    def _init_slaves(self) -> None:
        for module in self.slaves:
            module.init_hardware_ui(True)

    def _on_master_init(self, done: bool) -> None:
        if self._pending_slaves:
            self._pending_slaves = False
            if done:
                self._init_slaves()

    @property
    def settings_shown(self) -> bool:
        ui = getattr(self.master, 'ui', None)
        return bool(hasattr(ui, 'has_action') and ui.has_action('show_settings')
                    and ui.is_action_checked('show_settings'))

    def show_settings(self, show: bool = True) -> None:
        self.show_module_settings(self.master, show)

    @staticmethod
    def show_module_settings(module, show: bool = True) -> None:
        if getattr(module, 'ui', None) is not None:
            module.ui.show_settings(show)

    @staticmethod
    def _status_of(module) -> Status:
        led = getattr(getattr(module, 'ui', None), 'status_led', None)
        if led is not None:
            return _LED_TO_STATUS.get(led.get_state(), Status.OFF)
        return Status.IDLE if module.initialized_state else Status.OFF

    def _refresh(self, module) -> None:
        self._set_item(self.items[self.modules.index(module)], status=self._status_of(module))
        statuses = [item.status for item in self.items]
        if self.items[0].status == Status.OFF:
            self._set_status(Status.OFF)
        elif Status.ERROR in statuses:
            self._set_status(Status.ERROR)
        elif Status.RUNNING in statuses:
            self._set_status(Status.RUNNING)
        else:
            self._set_status(Status.IDLE)


def group_legacy_modules(modules: Iterable) -> list[list]:
    """The legacy modules grouped by controller: each master with the slaves sharing its controller ID

    A slave whose master is not among *modules* (a module added by an extension, sharing the extension's
    controller) stands alone. Order follows *modules*, each group's master first.
    """
    modules = list(modules)
    groups: list[list] = []
    masters: dict[int, list] = {}
    for module in modules:
        if module.master:
            group = [module]
            groups.append(group)
            if module.id in masters:
                logger.warning(f'{module.title} and {masters[module.id][0].title} are both masters of the '
                               f'controller ID {module.id}: its slaves are shown with {masters[module.id][0].title}')
            masters.setdefault(module.id, group)
    for module in modules:
        if not module.master:
            group = masters.get(module.id)
            if group is not None:
                group.append(module)
            else:
                groups.append([module])
    order = {id(module): index for index, module in enumerate(modules)}
    groups.sort(key=lambda group: order[id(group[0])])
    return groups


class InstrumentsModel(QObject):
    """Every instrument of the Dashboard, which quantities are in use, and where each device row is placed"""

    instrument_added = Signal(object)
    instrument_removed = Signal(object)
    remove_requested = Signal(object)  # an Instrument the user asked to remove, confirmed: the host removes it
    instrument_changed = Signal(object)  # an Instrument whose own status changed
    item_changed = Signal(object)  # an Item whose status or owner changed
    in_use_changed = Signal(str, bool)  # (quantity key, in use)
    placement_changed = Signal(str, str)  # (row key, Placement)
    row_name_changed = Signal(str, str)  # (row key, its name as given: '' for its default one)
    legacy_detail_changed = Signal(str, object, object)  # (module title, path in its entry, value): see set_legacy_detail
    part_shown_changed = Signal(str, bool)  # (quantity key, shown): a part of a row, see set_part_shown
    quantity_setting_changed = Signal(str, str, object)  # (row key, setting, value set: None for its default)
    row_switched = Signal(str, str)  # (old row key, new row key): a row now shows another quantity, see switch_row
    open_at_load_changed = Signal(str, bool)  # (device title, open at load)
    quantities_changed = Signal(object, list, list)  # (DeviceInstrument, row keys added, quantity keys removed)

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.instruments: list[Instrument] = []
        self._in_use: dict[str, bool] = {}
        self._placement: dict[str, Placement] = {}
        self._hidden_parts: set[str] = set()  # the keys of the parts of rows not shown (see set_part_shown)
        self._names: dict[str, str] = {}  # the names given to device rows, by row key (see set_row_name)
        self._quantity_settings: dict[str, dict[str, object]] = {}  # the settings set, by row key, then by name
        self._status_slots: dict[Instrument, Callable[[], None]] = {}  # undone on remove
        self._quantities_slots: dict[Instrument, Callable] = {}  # the same, for a device's quantities_changed
        self._detail_slots: dict[Instrument, Callable] = {}  # the same, for detail_edited

    # ── Instruments ──────────────────────────────────────────────────────────

    @property
    def devices(self) -> list[DeviceInstrument]:
        return [instrument for instrument in self.instruments if isinstance(instrument, DeviceInstrument)]

    @property
    def legacy(self) -> list[LegacyInstrument]:
        return [instrument for instrument in self.instruments if isinstance(instrument, LegacyInstrument)]

    def instrument(self, title: str) -> Instrument:
        for instrument in self.instruments:
            if instrument.title == title:
                return instrument
        raise KeyError(title)

    def item(self, key: str) -> Item:
        for instrument in self.instruments:
            for item in instrument.items:
                if item.key == key:
                    return item
        raise KeyError(key)

    def items(self, role: Role | None = None) -> list[Item]:
        return [item for instrument in self.instruments for item in instrument.items
                if role is None or item.role == role]

    def has_title(self, title: str) -> bool:
        return title in [instrument.title for instrument in self.instruments]

    def add(self, instrument: Instrument, in_use: Iterable[str] = (), names: dict[str, str] | None = None,
            quantity_settings: dict[str, dict[str, object]] | None = None,
            hidden_parts: Iterable[str] = ()) -> Instrument:
        """Add *instrument*; for a device, *in_use* holds the names of its rows in use (others are ignored),
        *names* the names given to its rows, by the quantity heading each (see :meth:`set_row_name`; one already
        taken is dropped, with a warning), and *quantity_settings* their settings set, by the same (see
        :meth:`set_quantity_setting`; an unknown one is dropped, with a warning). *hidden_parts* names the quantities
        not shown in the row holding them (see :meth:`set_part_shown`; others are ignored)"""
        if self.has_title(instrument.title):
            raise ValueError(f'An instrument is already titled {instrument.title!r}')
        self.instruments.append(instrument)
        if instrument.row_heads:  # an instrument with rows (a device): its ticks, placements, names and settings
            in_use = set(in_use)
            for item in instrument.items:
                if item.tickable:
                    self._in_use[item.key] = item.name in in_use
            for head in instrument.row_heads:
                self._placement[quantity_key(instrument.title, head)] = Placement.COMMON
            self._hidden_parts |= {quantity_key(instrument.title, name) for name in hidden_parts
                                   if self._is_part(instrument, name)}
            for head, name in (names or {}).items():
                key = quantity_key(instrument.title, head)
                if key not in self._placement or not name:
                    continue
                try:
                    self._check_row_name(key, name)
                except ValueError as error:
                    logger.warning(f'{key} keeps its default name: {error}')
                    continue
                self._names[key] = name
            for head, settings in (quantity_settings or {}).items():
                key = quantity_key(instrument.title, head)
                if key not in self._placement:
                    continue
                for name, value in settings.items():
                    if name in quantity_setting_defaults():
                        self._quantity_settings.setdefault(key, {})[name] = value
                    else:
                        logger.warning(f'{key}: the setting {name!r} is not known, dropped')
        self._status_slots[instrument] = lambda instrument=instrument: self.instrument_changed.emit(instrument)
        instrument.status_changed.connect(self._status_slots[instrument])
        self._quantities_slots[instrument] = lambda added, removed, device=instrument: \
            self._on_quantities_changed(device, added, removed)
        instrument.quantities_changed.connect(self._quantities_slots[instrument])
        self._detail_slots[instrument] = lambda path, value, instrument=instrument: \
            self._on_detail_edited(instrument, path, value)
        instrument.detail_edited.connect(self._detail_slots[instrument])
        instrument.item_changed.connect(self.item_changed)
        self.instrument_added.emit(instrument)
        return instrument

    def remove(self, instrument: Instrument) -> None:
        if instrument not in self.instruments:
            return
        self.instruments.remove(instrument)
        for item in instrument.items:
            self._in_use.pop(item.key, None)
            self._placement.pop(item.key, None)
            self._names.pop(item.key, None)
            self._quantity_settings.pop(item.key, None)
            self._hidden_parts.discard(item.key)
        self.instrument_removed.emit(instrument)
        instrument.status_changed.disconnect(self._status_slots.pop(instrument))
        instrument.quantities_changed.disconnect(self._quantities_slots.pop(instrument))
        instrument.detail_edited.disconnect(self._detail_slots.pop(instrument))
        instrument.item_changed.disconnect(self.item_changed)
        instrument.dispose()

    def request_remove(self, instrument: Instrument) -> None:
        """Ask the host to remove *instrument* (:attr:`remove_requested`), once the user confirmed it: what was built
        for it (a device's quantity modules and thread, a legacy controller's modules) is the host's, which then calls
        :meth:`remove`"""
        self.remove_requested.emit(instrument)

    def set_legacy_modules(self, modules: Iterable, details_of=None) -> None:
        """Show these legacy modules, grouped by controller, in place of the ones shown so far

        *details_of* (``callable(module) -> [(title, value), ...]``) gives what the experiment says of a module.
        """
        def details(group) -> dict[str, list]:
            if details_of is None:
                return {}
            return {module.title: shown for module in group if (shown := list(details_of(module)))}

        groups = group_legacy_modules(modules)
        current = {tuple(id(m) for m in instrument.modules): instrument for instrument in self.legacy}
        wanted = {tuple(id(m) for m in group): group for group in groups}
        for ids, instrument in current.items():
            if ids not in wanted:
                self.remove(instrument)
        for ids, group in wanted.items():
            if ids in current:
                kept = current[ids]
                kept.set_entry_details(details(group))  # another experiment may say something else of it
                continue
            if self.has_title(group[0].title):
                logger.warning(f'{group[0].title} is not shown in the Instruments panel: a device has the '
                               f'same title')
                continue
            self.add(LegacyInstrument(group, details=details(group)))

    # ── In use ───────────────────────────────────────────────────────────────

    def is_in_use(self, key: str) -> bool:
        return self._in_use.get(key, False)

    def in_use(self, instrument: DeviceInstrument | None = None) -> list[str]:
        """The keys in use, of *instrument* only if given"""
        items = self.items() if instrument is None else instrument.items
        return [item.key for item in items if self._in_use.get(item.key, False)]

    def _on_quantities_changed(self, device: DeviceInstrument, added_heads: list, removed: list) -> None:
        """A device's quantities changed: the state of the removed ones goes, the rows added get a placement and
        are shown (the user asked for them), and :attr:`quantities_changed` tells the panel and the host"""
        removed_keys = [quantity_key(device.title, name) for name in removed]
        added_keys = [quantity_key(device.title, head) for head in added_heads]
        for key in added_keys:
            self._placement[key] = Placement.COMMON
            self._in_use[key] = False
        self.quantities_changed.emit(device, added_keys, removed_keys)  # the host takes the rows down first
        for key in removed_keys:
            for state in (self._in_use, self._placement, self._names, self._quantity_settings):
                state.pop(key, None)
            self._hidden_parts.discard(key)
        for key in added_keys:
            self.set_in_use(key, True)

    def set_in_use(self, key: str, used: bool) -> None:
        item = self.item(key)
        if not item.tickable:
            raise ValueError(f'{key} is not ticked in or out of use: a legacy module, or a quantity shown in '
                             f'another one\'s row')
        if self._in_use.get(key) != used:
            self._in_use[key] = used
            self.in_use_changed.emit(key, used)

    # ── Parts of a row ───────────────────────────────────────────────────────

    @staticmethod
    def _is_part(instrument: Instrument, name: str) -> bool:
        """Whether *name* is shown in another quantity's row: a readback, a merged control"""
        return instrument.in_a_row(name) and instrument.row_of(name) != name

    def is_part_shown(self, key: str) -> bool:
        """Whether a part of a row is shown in it, whenever the row is"""
        return key not in self._hidden_parts

    def set_part_shown(self, key: str, shown: bool) -> None:
        """Show or hide in its row a quantity which is a part of it: a readback, a control merged into it

        Raises
        ------
        ValueError
            if *key* heads a row (see :meth:`set_in_use`) or is a legacy module
        """
        item = self.item(key)
        if not self._is_part(item.instrument, item.name):
            raise ValueError(f'{key} is not a part of another one\'s row')
        if self.is_part_shown(key) != shown:
            (self._hidden_parts.discard if shown else self._hidden_parts.add)(key)
            self.part_shown_changed.emit(key, shown)

    def set_open_at_load(self, device: DeviceInstrument, value: bool) -> None:
        """Whether *device* opens when its experiment loads: for the experiment, at the next load"""
        device.set_detail(('open_at_load',), value)

    def set_detail(self, instrument: Instrument, path: tuple, value) -> None:
        """A detail of *instrument* edited in the panel (see :meth:`Instrument.set_detail`)"""
        instrument.set_detail(path, value)

    def _on_detail_edited(self, instrument: Instrument, path: tuple, value) -> None:
        """For the experiment: a device's Open at load, a legacy module's entry"""
        if isinstance(instrument, LegacyInstrument):
            self.legacy_detail_changed.emit(path[0], tuple(path[1:]), value)
        elif path == ('open_at_load',):
            self.open_at_load_changed.emit(instrument.title, value)

    # ── Row names ────────────────────────────────────────────────────────────

    def default_row_name(self, row_key: str) -> str:
        """A device row's name until one is given: its device's title, then its quantity's label"""
        return f'{split_key(row_key)[0]} {self.item(row_key).label}'

    def row_name(self, row_key: str) -> str:
        """A device row's name: the one given, else its default one"""
        return self._names.get(row_key) or self.default_row_name(row_key)

    def given_row_name(self, row_key: str) -> str:
        """The name given to a device row, '' if none (it then has its default one): what the experiment stores"""
        return self._names.get(row_key, '')

    def _row_names(self, but: str | None = None) -> set[str]:
        """The names of all rows, a legacy module's being its title; *but* that row's left out"""
        names = {self.row_name(key) for key in self._placement if key != but}
        return names | {item.key for instrument in self.legacy for item in instrument.items}

    def set_legacy_detail(self, title: str, path: tuple, value) -> None:
        """A Detail of the legacy module *title* edited (*path* in its experiment entry): kept with its instrument
        and sent out (:attr:`legacy_detail_changed`) for the experiment"""
        for instrument in self.legacy:
            if title in instrument.entry_details:
                instrument.set_detail((title, *path), value)
                return

    def is_name_taken(self, name: str) -> bool:
        """Whether *name* is a row's (a legacy module's title, a device row's name) or an instrument's title: what a
        new legacy module cannot be titled"""
        return name in self._row_names() or self.has_title(name)

    def _check_row_name(self, row_key: str, name: str) -> None:
        if name in self._row_names(but=row_key):
            raise ValueError(f'{name!r} is already the name of another row: a row name must be unique')

    def set_row_name(self, row_key: str, name: str) -> None:
        """Name a device row; '' (or its default name) gives it back its default one

        Raises
        ------
        KeyError
            if *row_key* is not a device row
        ValueError
            if another row, a legacy module's included, has that name
        """
        if row_key not in self._placement:
            raise KeyError(f'{row_key} is not a row of a device')
        name = name.strip()
        if name == self.default_row_name(row_key):
            name = ''
        if name:
            self._check_row_name(row_key, name)
        if self._names.get(row_key, '') == name:
            return
        if name:
            self._names[row_key] = name
        else:
            self._names.pop(row_key, None)
        self.row_name_changed.emit(row_key, name)

    # ── Quantity settings ────────────────────────────────────────────────────

    def quantity_setting(self, row_key: str, name: str) -> object:
        """The setting *name* of a device row's quantity: the one set, else its default (see
        :func:`quantity_setting_defaults`). Extensions read the Acquisition settings here."""
        return self._quantity_settings.get(row_key, {}).get(name, quantity_setting_defaults()[name])

    def set_quantity_setting(self, row_key: str, name: str, value) -> None:
        """Set the setting *name* of a device row's quantity; its default value sets it back to its default

        Raises
        ------
        KeyError
            if *row_key* is not a device row, or *name* not a setting
        """
        if row_key not in self._placement:
            raise KeyError(f'{row_key} is not a row of a device')
        defaults = quantity_setting_defaults()
        if name not in defaults:
            raise KeyError(f'{name!r} is not a setting of a quantity: one of {sorted(defaults)}')
        settings = self._quantity_settings.setdefault(row_key, {})
        given = None if value == defaults[name] else value
        if settings.get(name) == given:
            return
        if given is None:
            settings.pop(name, None)
        else:
            settings[name] = given
        self.quantity_setting_changed.emit(row_key, name, given)

    def switch_row(self, row_key: str, new_key: str) -> None:
        """Show another quantity of the same device and role in the row *row_key*: the row keeps its name and its
        place, *row_key* is no longer in use, *new_key* is

        :attr:`row_switched` goes first, so that a host moves the row instead of removing one and adding another;
        then the usual :attr:`in_use_changed`, :attr:`placement_changed` and :attr:`row_name_changed`, for those
        that write them back.

        Raises
        ------
        ValueError
            if *new_key* is another device's, of another role, or already in use
        """
        if row_key == new_key:
            return
        old_title, _ = split_key(row_key)
        new_title, _ = split_key(new_key)
        if new_key not in self._placement or row_key not in self._placement or old_title != new_title:
            raise ValueError(f'{row_key} cannot show {new_key}: not a row of the same device')
        if self.item(new_key).role != self.item(row_key).role:
            raise ValueError(f'{row_key} cannot show {new_key}: not the same role')
        if self.is_in_use(new_key):
            raise ValueError(f'{new_key} is already shown, in the row {self.row_name(new_key)!r}')
        old_placement, new_placement = self._placement[row_key], self._placement[new_key]
        old_given, new_given = self._names.pop(row_key, ''), self._names.pop(new_key, '')
        if old_given:
            self._names[new_key] = old_given
        self._in_use[row_key], self._in_use[new_key] = False, True
        self._placement[new_key] = old_placement
        self.row_switched.emit(row_key, new_key)
        self.in_use_changed.emit(row_key, False)
        self.in_use_changed.emit(new_key, True)
        if new_placement != old_placement:
            self.placement_changed.emit(new_key, str(old_placement))
        if old_given or new_given:
            self.row_name_changed.emit(row_key, '')
            self.row_name_changed.emit(new_key, old_given)

    # ── Placement ────────────────────────────────────────────────────────────

    def placement(self, row_key: str) -> Placement:
        return self._placement[row_key]

    def placements(self) -> dict[str, str]:
        """Every device row's placement, by row key: what the layout file stores"""
        return {key: str(placement) for key, placement in self._placement.items()}

    def set_placement(self, row_key: str, placement: Placement | str) -> None:
        if row_key not in self._placement:
            raise KeyError(f'{row_key} is not a row of a device')
        placement = Placement(placement)
        if self._placement[row_key] != placement:
            self._placement[row_key] = placement
            self.placement_changed.emit(row_key, str(placement))

    def device_placement(self, device: DeviceInstrument) -> Placement:
        """In its own dock if all of *device*'s rows are; with their roles otherwise (an old layout may mix them)"""
        placements = {self._placement[quantity_key(device.title, head)] for head in device.row_heads}
        return Placement.DEVICE if placements == {Placement.DEVICE} else Placement.COMMON

    def set_device_placement(self, device: DeviceInstrument, placement: Placement | str) -> None:
        """The per-device shortcut: place every row of *device* at once"""
        for head in device.row_heads:
            self.set_placement(quantity_key(device.title, head), placement)

    def restore_placements(self, placements: dict[str, str]) -> None:
        """Apply placements read from a layout file; rows that no longer exist are skipped"""
        for key, placement in placements.items():
            if key in self._placement:
                try:
                    self.set_placement(key, placement)
                except ValueError:
                    logger.warning(f'Unknown placement {placement!r} for {key}: ignored')

    # ── All at once ──────────────────────────────────────────────────────────

    def init_all(self) -> None:
        for instrument in self.instruments:
            if not instrument.initialized:
                instrument.initialize(True)

    def close_all(self) -> None:
        for instrument in reversed(self.instruments):
            if instrument.initialized:
                instrument.initialize(False)
