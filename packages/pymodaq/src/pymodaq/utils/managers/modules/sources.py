"""Sources: what reads and writes the channels the :class:`ModulesManager` offers to extensions

A *channel* is something an extension scans (a control) or records (a measurement), known by its key:

- ``device/quantity`` for a Capabilities device's quantity, the full name of its data (``origin`` the device,
  ``name`` the quantity);
- the bare title for a legacy module: a ``DAQ_Move`` is one channel; a ``DAQ_Viewer`` is selected as a whole, its
  data arriving named ``title/data name``.

A *source* is one device (:class:`DeviceSource`, over its
:class:`~pymodaq.control_modules.devices.controller.Controller`) or one legacy module (:class:`LegacyMoveSource`,
:class:`LegacyViewerSource`). All offer the same operations, in the new model's terms:

- :meth:`Source.read_step`: read some of its channels once, together, answering once with the readings and the
  channels that did not answer;
- :meth:`Source.write`: write a control, answering once it is done (settled) or failed;
- :meth:`Source.start_acquisition` / :meth:`Source.stop_acquisition`: acquire a measurement continuously (a device's
  poll, a legacy detector's grab);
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

import time
import weakref
from typing import TYPE_CHECKING, Callable, Optional

from qtpy.QtCore import QObject, Signal

from pymodaq_utils.logger import get_module_name, set_logger
from pymodaq_utils.utils import ThreadCommand

from pymodaq_data.data import DataToExport

from pymodaq.control_modules.enums import MoveType
from pymodaq.control_modules.devices.capabilities import Quantity
from pymodaq.control_modules.devices.data_device import (  # re-exported: these used to live here
    DISCRETE_VALUES, SUPERSEDED, DataDevice, is_discrete, label_at, quantity_data, quantity_value, reading_to_data, scalar_of,
    value_in_units)
from pymodaq.control_modules.thread_commands import ControlToHardwareMove, ControlToHardwareViewer
from pymodaq.utils.data import DataActuator

if TYPE_CHECKING:
    from pymodaq.control_modules.daq_move import DAQ_Move
    from pymodaq.control_modules.daq_viewer import DAQ_Viewer
    from pymodaq.control_modules.devices.controller import Controller, Listener
    from pymodaq.utils.managers.modules.channel_hub import ChannelHub

__all__ = ['DISCRETE_VALUES', 'DeviceSource', 'LegacyMoveSource', 'LegacyViewerSource', 'Source', 'is_discrete',
           'label_at', 'quantity_data', 'quantity_value', 'reading_to_data', 'scalar_of', 'value_in_units']

logger = set_logger(get_module_name(__file__))

# (readings, missing): {name: DataWithAxes} (a legacy viewer's: {title: its whole DataToExport}), {name: message}
ReadDone = Callable[[dict, dict], None]
WriteDone = Callable[[DataActuator], None]
WriteFailed = Callable[[str], None]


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

    def position_key(self, name: str) -> str:
        """The key of the channel telling where the actuator *name* is: its own"""
        return self.key(name)

    def read_step(self, names: list[str], on_done: ReadDone, owner: Optional[str] = None) -> None:
        """Read *names* once, together; *on_done(readings, missing)* is called exactly once"""
        raise NotImplementedError

    def write(self, name: str, value: DataActuator, on_done: WriteDone, on_failed: WriteFailed,
              mode: MoveType = MoveType.ABS, owner: Optional[str] = None, from_reading: bool = False) -> None:
        """Write the control *name*; *on_done(position)* once done, or *on_failed(message)*, exactly once.
        *from_reading*: a relative one starts from the last reading of the control's readback, if it has one"""
        raise NotImplementedError(f'{self.title}: {name} cannot be written')

    def start_acquisition(self, name: str, period_ms: float, owner: Optional[str] = None) -> None:
        """Acquire *name* continuously, *period_ms* from the end of a reading to the next, until
        :meth:`stop_acquisition`; its readings reach the hub. Raises if refused"""
        raise NotImplementedError(f'{self.title}: {name} cannot be acquired')

    def stop_acquisition(self, name: str, owner: Optional[str] = None) -> None:
        """Stop acquiring *name*. Raises if refused"""
        raise NotImplementedError(f'{self.title}: {name} cannot be acquired')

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

    The device's data side is its :class:`~pymodaq.control_modules.devices.data_device.DataDevice`: the source only
    turns the device's quantity names into keys (``device/quantity``) and back, and publishes every reading to the hub.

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
        self.device = DataDevice(controller, title)
        controller.ownership_lost.connect(self._on_ownership_lost)
        controller.quantities_changed.connect(self._on_quantities_changed)
        capabilities = controller.capabilities
        self._listeners: dict[str, Listener] = {}  # every reading reaching the Controller, to the hub
        for quantity in capabilities.quantities:
            self._listen(quantity.name)

    def _listen(self, name: str) -> None:
        self._listeners[name] = self.controller.listen(
            name, lambda reading, read_time, name=name: self._publish(name, reading, read_time), policy='all')

    def _on_quantities_changed(self, added: list, removed: list) -> None:
        """A settings entry made a quantity of the device, or no longer: its readings go to the hub, or stop and
        its channel is forgotten"""
        for quantity in added:
            self._listen(quantity.name)
        for name in removed:
            listener = self._listeners.pop(name, None)
            if listener is not None:
                listener.close()
            self.hub.drop(self.key(name))

    def _publish(self, name: str, reading: object, read_time: float) -> None:
        dwa = self.device.to_data(name, reading)
        if dwa is not None:
            self.hub.publish(self.key(name), dwa, read_time, self.controller.owner_of(name))

    def key(self, name: str) -> str:
        return f'{self.title}/{name}'

    def position_key(self, name: str) -> str:
        """A control's readback, if it has one"""
        return self.key(self.quantity(name).readback or name)

    def quantity(self, name: str) -> Quantity:
        return self.device.quantity(name)

    def read_step(self, names: list[str], on_done: ReadDone, owner: Optional[str] = None) -> None:
        self.device.read_step(names, on_done, owner=owner)

    def write(self, name: str, value: DataActuator, on_done: WriteDone, on_failed: WriteFailed,
              mode: MoveType = MoveType.ABS, owner: Optional[str] = None, from_reading: bool = False) -> None:
        """A discrete control is written by index into its ``values``: its label goes to the device"""
        self.device.write(name, value, on_done, on_failed, relative=mode == MoveType.REL, owner=owner,
                          from_reading=from_reading)

    def start_acquisition(self, name: str, period_ms: float, owner: Optional[str] = None) -> None:
        """The quantity's poll, started by *owner*: it ends with *owner*'s claim too (see ``Controller.release``)"""
        self.controller.poll(name, period_ms, owner=owner)

    def stop_acquisition(self, name: str, owner: Optional[str] = None) -> None:
        self.controller.stop_poll(name, owner=owner)

    def claim(self, names: list[str], owner: str, force: bool = False) -> None:
        self.controller.claim(names, owner, force=force)

    def release(self, names: list[str], owner: str) -> None:
        self.controller.release(names, owner)

    def owner_of(self, name: str) -> Optional[str]:
        return self.controller.owner_of(name)

    def _on_ownership_lost(self, names: list, previous: str, owner: str) -> None:
        self.ownership_lost.emit([self.key(name) for name in names], previous, owner)

    def dispose(self) -> None:
        for listener in self._listeners.values():
            listener.close()
        self._listeners = {}
        for signal, slot in ((self.controller.ownership_lost, self._on_ownership_lost),
                             (self.controller.quantities_changed, self._on_quantities_changed)):
            try:
                signal.disconnect(slot)
            except (TypeError, RuntimeError):
                pass
        self.device.dispose()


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
              mode: MoveType = MoveType.ABS, owner: Optional[str] = None, from_reading: bool = False) -> None:
        """A relative move starts from where the plugin takes it from, whatever *from_reading*"""
        if self._pending is not None:
            self._pending[1](SUPERSEDED)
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

    def start_acquisition(self, name: str, period_ms: float, owner: Optional[str] = None) -> None:
        """The module's own continuous grab, with its own settings (*period_ms* is not used)"""
        self.module.grab()

    def stop_acquisition(self, name: str, owner: Optional[str] = None) -> None:
        self.module.stop()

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
