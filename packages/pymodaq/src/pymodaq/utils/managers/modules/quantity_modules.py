"""A Capabilities device's quantities as modules of the :class:`ModulesManager`

A control is a :class:`QuantityActuator`, listed among the actuators; a measurement (a readback included) is a
:class:`QuantityDetector`, listed among the detectors. Each is a thin object over the device's
:class:`~pymodaq.control_modules.devices.controller.Controller`, titled with its key ``device/quantity``, and offers
what extensions use of a ``DAQ_Move`` / ``DAQ_Viewer``: ``title``, ``units``, ``initialized_state``, ``init_signal``,
``move_done_signal`` (a settled write), ``move_failed_signal``, ``current_value_signal``, ``grab_done_signal``,
``move_abs``/``move_rel``, ``grab_data``, ``stop``.

``settings``, ``ui`` (``None``) and ``command_hardware`` are deliberately absent: an extension reaching inside a
module fails loudly on a quantity, which lists what it has to migrate.

Their data is named as the device's data is everywhere: ``origin`` the device, ``name`` the quantity, so that its
full name (``DataWithAxes.get_full_name()``) is the module's title. A discrete quantity (``values=``) is handled by
index into its ``values`` (:attr:`QuantityModule.values` holds the labels): moved to an index, read as one, its data
carrying the labels - so it is scanned and saved like any other. The conversions are the device's
:class:`~pymodaq.control_modules.devices.data_device.DataDevice`'s, as for the extensions' sources.

The :class:`ModulesManager` batches its grabs: the detectors of one device are read in one
:meth:`Controller.read_step <pymodaq.control_modules.devices.controller.Controller.read_step>`, each answering with
:meth:`QuantityDetector.deliver`.
"""
from __future__ import annotations

from typing import TYPE_CHECKING, Optional

from qtpy.QtCore import QObject, Signal

from pymodaq_utils.logger import get_module_name, set_logger

from pymodaq_data.data import DataToExport, DataWithAxes

from pymodaq.control_modules.devices.capabilities import Quantity
from pymodaq.utils.data import DataActuator
from pymodaq.control_modules.devices.data_device import DataDevice, is_discrete, scalar_of

if TYPE_CHECKING:
    from pymodaq.control_modules.devices.controller import Controller

__all__ = ['QuantityActuator', 'QuantityDetector', 'QuantityModule', 'quantity_modules', 'scalar_of']

logger = set_logger(get_module_name(__file__))


class QuantityModule(QObject):
    """What a quantity module shares with the others: its device, its title, its state

    Parameters
    ----------
    controller: Controller
        The device's controller.
    device: str
        The device's title, the ``origin`` of its data.
    quantity: Quantity
        The quantity it stands for.
    """

    init_signal = Signal(bool)  # the device opened (True) or closed (False)

    ui = None  # no module window: ModulesManager.enable_modules has nothing to lock
    master = False  # not a master to add slaves to: the DeviceRegistry shares a device's controller
    id = None  # never equal to a legacy module's controller id

    def __init__(self, controller: Controller, device: str, quantity: Quantity) -> None:
        super().__init__()
        self.controller = controller
        self.device = device
        self._name = quantity.name  # its quantity is asked to the controller: see quantity
        self.data_device = DataDevice(controller, device)
        self.owner: Optional[str] = None  # who triggers it: claimed by a run (see Controller.claim)
        controller.device_status.connect(self._on_device_status)

    @property
    def quantity(self) -> Quantity:
        """The quantity it stands for, as it is now (its controller owns it: a quantity following its setting is
        replaced)"""
        return self.controller.quantity(self._name)

    @property
    def name(self) -> str:
        """The quantity's name: the ``name`` of its data"""
        return self._name

    @property
    def title(self) -> str:
        """``device/quantity``: the full name of its data, unique in the Dashboard. Known without the
        controller: it is still asked for once the quantity is gone (a setting no longer used as one)"""
        return f'{self.device}/{self._name}'

    @property
    def units(self) -> str:
        return self.quantity.units

    @staticmethod
    def get_unit_to_display(unit: str) -> str:
        """As DAQ_Move's: a device shows the units it declares"""
        return unit

    @property
    def values(self) -> Optional[list[str]]:
        """A discrete quantity's labels, its positions being their indices; None for a continuous one"""
        return self.data_device.labels(self.name)

    @property
    def initialized_state(self) -> bool:
        return self.controller.connected

    def _on_device_status(self, connected: bool, _info: str) -> None:
        self.init_signal.emit(connected)

    def stop(self) -> None:
        """Call the quantity's declared ``stop`` action, if it has one and the device is open"""
        if self.controller.connected:
            self.controller.stop(self.name)

    def dispose(self) -> None:
        """Stop following the controller: call it when the device is removed"""
        self.data_device.dispose()
        try:
            self.controller.device_status.disconnect(self._on_device_status)
        except (TypeError, RuntimeError):
            pass

    def __repr__(self) -> str:
        return f'<{type(self).__name__} {self.title}>'


class QuantityDetector(QuantityModule):
    """A continuous measurement, among the detectors

    ``grab_done_signal`` carries a :class:`DataToExport` holding its reading as one :class:`DataWithAxes`.
    """

    grab_done_signal = Signal(DataToExport)
    Naverage = 1  # a device's reading is what its plugin answers: no averaging here

    def grab_data(self) -> None:
        """Read the quantity once; ``grab_done_signal`` follows. The ModulesManager reads a device's detectors
        together instead (see :meth:`deliver`)."""
        self.controller.read_step([self.name], self.deliver, owner=self.owner)

    def deliver(self, readings: dict, missing: list) -> None:
        """Emit ``grab_done_signal`` with this quantity's reading among *readings* (from a step read). A quantity
        that did not answer emits nothing: it is reported missing, as a legacy detector that does not answer."""
        if self.name in missing or self.name not in readings:
            return
        dwa = self.to_data(readings[self.name])
        if dwa is not None:
            self.grab_done_signal.emit(DataToExport(self.title, data=[dwa]))

    def to_data(self, reading: object) -> Optional[DataWithAxes]:
        """*reading* as data named ``name`` from ``origin`` the device (a discrete one's: its index); None if it holds
        no number"""
        return self.data_device.to_data(self.name, reading)


class QuantityActuator(QuantityModule):
    """A continuous control, among the actuators

    A move is a write of the control; ``move_done_signal`` follows once the write settled
    (:attr:`Controller.settled`): its readback within ``epsilon`` of the target, or the write confirmed when there is
    no readback. ``current_value_signal`` carries each reading of its readback (of the control itself without one).
    """

    move_done_signal = Signal(DataActuator)
    move_failed_signal = Signal(str, str)  # (title, message), as a DAQ_Move's
    current_value_signal = Signal(DataActuator)

    def __init__(self, controller: Controller, device: str, quantity: Quantity) -> None:
        super().__init__(controller, device, quantity)
        self._current_value = self._data(float(quantity.lo) if quantity.lo is not None and not is_discrete(quantity)
                                         else 0.)
        self._listener = controller.listen(quantity.readback or quantity.name, self._on_reading)
        controller.settled.connect(self._on_settled)
        controller.write_failed.connect(self._on_write_failed)

    @property
    def current_value(self) -> DataActuator:
        """The last value read (its readback's, if it has one)"""
        return self._current_value

    def _data(self, value: float) -> DataActuator:
        return self.data_device.position(self.name, value)

    def move_abs(self, value: DataActuator | float) -> None:
        """Write *value* (in the control's units if given as data with other units; a discrete control's index: its
        label is written). Raises if the device is not open, if another owner drives the control, or (ValueError) for
        an index outside a discrete control's values."""
        self.data_device.write_value(self.name, value, owner=self.owner)

    def move_rel(self, value: DataActuator | float) -> None:
        """Write the current value plus *value*: from where its last write settled (from its target while it
        moves), else from its last reading"""
        self.data_device.write_value(self.name, value, relative=True, owner=self.owner)

    def _on_reading(self, reading: object, _read_time: float) -> None:
        value = self.data_device.value_of(self.name, reading)
        if value is not None:
            self._current_value = self._data(value)
            self.current_value_signal.emit(self._current_value)

    def _on_settled(self, name: str, reading: object) -> None:
        if name != self.name:
            return
        value = self.data_device.value_of(self.name, reading)
        if value is not None:
            self._current_value = self._data(value)
        self.move_done_signal.emit(self._current_value)

    def _on_write_failed(self, name: str, message: str) -> None:
        if name == self.name:
            self.move_failed_signal.emit(self.title, message)

    def dispose(self) -> None:
        super().dispose()
        self._listener.close()
        for signal, slot in ((self.controller.settled, self._on_settled),
                             (self.controller.write_failed, self._on_write_failed)):
            try:
                signal.disconnect(slot)
            except (TypeError, RuntimeError):
                pass


def quantity_modules(controller: Controller, device: str) -> list[QuantityModule]:
    """The modules of a device's quantities, discrete ones included: its controls, then its measurements (readbacks
    included), in declaration order"""
    capabilities = controller.capabilities
    return ([QuantityActuator(controller, device, q) for q in capabilities.controls]
            + [QuantityDetector(controller, device, q) for q in capabilities.measurements])
