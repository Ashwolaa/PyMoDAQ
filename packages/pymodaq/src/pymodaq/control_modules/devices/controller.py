"""GUI-side handle to one device.

A :class:`Controller` is created by the registry for each device. It talks to the device's
:class:`~pymodaq.control_modules.devices.device_thread.DeviceThread` through signals only, so the
plugin is only ever called on the device thread. Each declared measurement or control becomes a
property: a control's setter queues a write, and a getter returns the latest value received.
"""
from __future__ import annotations

import functools
import itertools
import threading
import time
from collections.abc import Iterable

import numpy as np
from qtpy.QtCore import QObject, QTimer, Qt, Signal

from pymodaq_utils.config import GlobalConfig as Config
from pymodaq_utils.enums import StrEnum
from pymodaq_utils.logger import set_logger, get_module_name

from pymodaq_gui.parameter.utils import apply_param_change, get_param_from_name, serialize_child_added

from pymodaq.control_modules.devices.capabilities import (
    Access, Capabilities, Quantity, quantity_backed_by, quantity_from_setting)
from pymodaq.control_modules.devices.setting_domain import changes_the_domain, follow_setting, params_of
from pymodaq.control_modules.devices.subscription import Subscription

__all__ = ['Controller', 'controller_class', 'Listener', 'Owner', 'Ownership', 'OwnershipError']

logger = set_logger(get_module_name(__file__))
config = Config()

# Defaults come from config_template.toml's [device_window] section; both stay plain module
# globals (not inlined where used) so a test can still monkeypatch them directly, as before.
WRITE_TIMEOUT_S = config('pymodaq', 'device_window', 'write_timeout_s')
READ_TIMEOUT_S = config('pymodaq', 'device_window', 'read_timeout_s')
SETTLE_POLL_MS = config('pymodaq', 'device_window', 'settle_poll_ms')
SETTLE_TIMEOUT_S = config('pymodaq', 'device_window', 'settle_timeout_s')


def settles(quantity: Quantity, epsilon: float | None = None) -> bool:
    """Whether a write of *quantity* is only done once its readback is within *epsilon* (default: its declared
    ``epsilon``) of the target.

    Without both a readback and a non-zero epsilon there is nothing to compare against: the write is
    done as soon as the plugin confirmed it.
    """
    return bool(quantity.readback) and (quantity.epsilon if epsilon is None else epsilon) > 0


class Owner(StrEnum):
    """The owners PyMoDAQ itself names. An owner is any string, so a third-party extension uses its own name;
    these members are plain strings too (``Owner.SCAN == 'DAQ_Scan'``)."""
    SCAN = 'DAQ_Scan'  # a scan drives its scanned channels
    STATE = 'State'  # a state moves its controls while it is applied
    SEQUENCER = 'Sequencer'  # a sequence drives the channels its elements use while it runs
    DATA_MIXER = 'DataMixer'  # the DataMixer's snaps (it claims nothing: it mixes what others acquire)
    OPTIMIZER = 'Optimizer'  # an optimization drives its actuators and detectors while it runs
    PID = 'PID'  # a PID loop drives its actuators and detectors while it runs
    USER = 'user'  # a takeover from the Instruments panel


class OwnershipError(RuntimeError):
    """A write, read, poll or action was refused: the quantity is driven by another owner."""


class OutOfBounds(ValueError):
    """A write was refused before reaching the device: the value is outside what the control may be set to, its
    declared range narrowed by the user's bounds (see :meth:`Controller.set_bounds`)."""


class Ownership:
    """The claim *owner* holds on *names*, returned by :meth:`Controller.claim`.

    Call :meth:`release` when the run that claimed them ends or aborts, or use it as a context
    manager, which releases even when the run raises. Releasing after a forced takeover is harmless:
    only what *owner* still holds is released.
    """

    def __init__(self, controller: 'Controller', names: list[str], owner: str) -> None:
        self._controller = controller
        self.names = names
        self.owner = owner

    def release(self) -> None:
        self._controller.release(self.names, self.owner)

    def __enter__(self) -> 'Ownership':
        return self

    def __exit__(self, *_exc) -> None:
        self.release()


class Listener(QObject):
    """A passive consumer of one quantity's readings, returned by :meth:`Controller.listen`.

    Receives every reading of the quantity that reaches its :class:`Controller` - polls, one-shot
    reads, step reads - as ``callback(data, read_time)``, whoever triggered it, and never triggers
    one itself. ``policy='all'`` calls back once per reading, as it arrives; ``'latest'`` delivers
    from the event loop and only the last of a burst, for a display that cannot keep up.
    :meth:`close` stops the deliveries.
    """

    POLICIES = ('all', 'latest')

    def __init__(self, controller: 'Controller', name: str, callback, policy: str) -> None:
        super().__init__(controller)
        if policy not in self.POLICIES:
            raise ValueError(f'policy must be one of {self.POLICIES}, got {policy!r}')
        self._controller = controller
        self.name = name
        self.policy = policy
        self._callback = callback
        self._latest: tuple[object, float] | None = None
        self._open = True

    def _receive(self, data: object, read_time: float) -> None:
        if not self._open:
            return
        if self.policy == 'all':
            self._callback(data, read_time)
            return
        scheduled = self._latest is not None
        self._latest = (data, read_time)
        if not scheduled:
            QTimer.singleShot(0, self._flush)

    def _flush(self) -> None:
        latest, self._latest = self._latest, None
        if self._open and latest is not None:
            self._callback(*latest)

    def close(self) -> None:
        if self._open:
            self._open = False
            self._controller._forget_listener(self)


def _quantity_property(quantity: Quantity) -> property:
    name = quantity.name

    def getter(self: Controller):
        return self.last_value(name)

    if quantity.access is Access.CONTROL:
        def setter(self: Controller, value):
            self.write(name, value)

        return property(getter, setter, doc=quantity.docs)
    return property(getter, doc=quantity.docs)


class Controller(QObject):
    """One per device. Created by the registry, before the device is initialised.

    The controller must exist before ``ini_hardware`` runs, so that it receives the status
    that announces the device is open.
    """

    write_requested = Signal(str, object)      # → thread.request_write
    action_requested = Signal(str, str, object)  # → thread.request_action: (channel, action name, checked)
    subscribe_requested = Signal(object)       # → thread.subscribe
    unsubscribe_requested = Signal(object)     # → thread.unsubscribe
    settings_update_requested = Signal(list, object, str)  # → thread.update_settings: (path, data, change)
    open_requested = Signal(object)            # → thread.open_with: the settings state to open with
    close_requested = Signal()                 # → thread.close_hardware
    about_to_close = Signal()                  # someone closes it: every host stops what it acquires first
    device_status = Signal(bool, str)          # ← thread.hardware_status
    device_error = Signal(str)                 # ← thread.error: an operation failed, the device is still open
    written = Signal(str, object)              # ← thread.write_done: (name, value) after a write succeeded
    write_failed = Signal(str, str)            # ← thread.write_failed: (name, message), the device is still open
    action_done = Signal(str, str, object)     # ← thread.action_done: (name, action name, result or None)
    action_failed = Signal(str, str, str)      # ← thread.action_failed: (name, action name, message)
    read_failed = Signal(str, str)             # ← thread.read_failed, or a read() that timed out
    new_reading = Signal(str, object, float)   # every reading (see _receive_reading): name, data, wall-clock time
    settled = Signal(str, object)              # a write arrived: (name, readback reading), or (name,
    #                                            confirmed value) right after written if nothing settles
    owner_changed = Signal(str, object)        # (name, owner or None): who drives the quantity now
    ownership_lost = Signal(list, str, str)    # (names, previous owner, new owner): a forced takeover
    poll_stopped = Signal(str)                 # a poll ended: stop_poll, a release, a takeover (not a disconnect)
    step_requested = Signal(int, list)         # → thread.read_step: (token, names)
    extras_requested = Signal(list)            # → thread.set_extra_quantities: the settings made quantities, as dicts
    quantities_changed = Signal(list, list)    # (quantities added, names removed): a setting made a quantity, or no longer
    quantity_updated = Signal(str)             # name: the setting backing it got a new range or unit (in place)
    step_done = Signal(int, dict, list)        # a read_step completed: (token, readings by name, missing names)

    def __init__(self, thread, settings, capabilities: Capabilities, parent: QObject | None = None):
        super().__init__(parent)
        self._capabilities = capabilities  # the one live set: see capabilities
        self._declared = capabilities  # what the device class declares, as its settings have it now
        self._extras: list[Quantity] = []  # the settings entries made quantities, see add_setting_quantity
        self.settings = settings
        self.thread = thread
        self._connected = False
        self._opening = False  # an opening asked, its result not come yet
        self._open_failed = False
        self._syncing_from_device = False  # True while applying a setting the plugin changed itself
        self._last_values: dict[str, object] = {}
        self._polled: dict[str, Subscription] = {}
        # One-shot read()/read_blocking() subscriptions, kept alive here until released - see
        # _track_until_released.
        self._pending_reads: set[Subscription] = set()
        # Outstanding requests, one QTimer per (kind, name): started when sent, stopped by whichever
        # answer arrives first. Lives here, not in a GUI, so a script gets the same guarantee a widget
        # does - on timeout, write_failed/read_failed fire same as a real rejection would.
        self._timers: dict[tuple[str, str], QTimer] = {}
        # Settle watches, one per control whose last confirmed write has not arrived yet: its target,
        # its deadline, and the timer re-reading its readback every SETTLE_POLL_MS.
        self._settle_targets: dict[str, float] = {}
        self._settle_deadlines: dict[str, float] = {}
        self._settle_seconds: dict[str, float] = {}  # each watch's own limit, for its failure message
        self._timeout_overrides: dict[str, float] = {}  # set_timeout's, by name: over the declared and config ones
        self._epsilon_overrides: dict[str, float] = {}  # set_epsilon's, by name: over the declared ones
        self._bounds: dict[str, tuple | list] = {}  # set_bounds's, by name: narrow the declared range
        self._settle_timers: dict[str, QTimer] = {}
        self._settle_reads: set[str] = set()  # the readbacks a settle watch asked for, not answered yet
        self._owners: dict[str, str] = {}  # a claimed quantity's trigger owner, see claim()
        self._poll_owners: dict[str, str | None] = {}  # who started each poll in _polled (None: no owner)
        self._listeners: dict[str, list[Listener]] = {}
        self._steps: dict[int, tuple[list[str], object]] = {}  # pending read_step: token -> (names, on_done)
        self._step_tokens = itertools.count(1)
        self.step_requested.connect(thread.read_step)
        thread.step_read_done.connect(self._on_step_read_done)
        self.write_requested.connect(self._end_settle_watch)  # a newer write: the old target no longer matters
        self.write_requested.connect(thread.request_write)
        self.write_requested.connect(self._start_write_timeout)
        self.action_requested.connect(thread.request_action)
        self.subscribe_requested.connect(thread.subscribe)
        self.unsubscribe_requested.connect(thread.unsubscribe)
        self.settings_update_requested.connect(thread.update_settings)
        self.extras_requested.connect(thread.set_extra_quantities)
        self.open_requested.connect(thread.open_with)
        self.close_requested.connect(thread.close_hardware)
        self.settings.sigTreeStateChanged.connect(self._relay_settings_change)
        thread.hardware_status.connect(self._on_status)
        thread.error.connect(self.device_error)
        thread.write_done.connect(self.written)
        self.written.connect(self._remember_written_value)
        self.written.connect(self._sync_setting_backed_control_to_dock)
        self.written.connect(self._start_settle_watch)
        thread.write_done.connect(self._stop_write_timeout)
        thread.write_failed.connect(self._end_settle_watch)  # a rejected write has nothing to settle towards
        thread.write_failed.connect(self.write_failed)
        thread.write_failed.connect(self._stop_write_timeout)
        thread.action_done.connect(self.action_done)
        self.action_done.connect(self._on_action_done)
        thread.action_failed.connect(self.action_failed)
        thread.read_failed.connect(self.read_failed)
        thread.read_failed.connect(self._stop_read_timeout)
        self.read_failed.connect(self._on_settle_read_failed)  # refused, timed out or closed: ask again
        thread.settings_changed.connect(self._on_device_settings_changed)

    @property
    def connected(self) -> bool:
        return self._connected

    @property
    def open_failed(self) -> bool:
        """Whether the last opening failed, whoever asked for it; until the next one"""
        return self._open_failed

    def open_device(self) -> None:
        """Open the device on its device thread, with the settings as they are now in :attr:`settings`

        Edits made while the device is closed only change this tree: the thread takes them at opening, as well as
        those made while it was open, which a closing would otherwise lose. The result comes as
        :attr:`device_status`.
        """
        self._opening = True
        self.open_requested.emit({'children': self.settings.saveState(filter='user').get('children', {})})

    def close_device(self) -> None:
        """Close the device on its device thread, for everyone sharing it: :attr:`about_to_close` tells them first,
        while it is still open. The result comes as :attr:`device_status`; :meth:`close` is the GUI side's own
        cleanup, when the device goes."""
        self._opening = False
        self.about_to_close.emit()
        self.close_requested.emit()

    def _on_device_settings_changed(self, path: list, data: object, change: str) -> None:
        """Apply a setting the plugin changed itself. The flag stops it looping back as a GUI edit.

        *change* picks the matching ``Parameter`` method - lets e.g. a plugin discovering its real
        choices only once open update the Settings dock via ``setLimits()`` from inside its own
        ``open()``/``commit_settings``. ``'childAdded'``'s *data* is ``(state, pos)`` - a fresh
        ``Parameter`` built from *state* here, never the original object the thread serialized it
        from (see ``device_thread.py``'s ``_on_plugin_settings_changed``). Runs as a queued,
        cross-thread slot, so any failure is caught here rather than left to crash it.

        A ``'value'`` change on a ``setting=``-backed control also emits ``written`` - the plugin
        changed it itself, so nothing else would tell the toolbar.
        """
        self._syncing_from_device = True
        try:
            param = self.settings.child(*path) if path else self.settings  # [] : an entry added at the top
            apply_param_change(param, data, change)
            if change == 'value':
                quantity = quantity_backed_by(self.capabilities.controls, path[-1]) if path else None
                if quantity is not None:
                    self.written.emit(quantity.name, data)
            elif path and changes_the_domain(change, data):
                quantity = quantity_backed_by(self.capabilities.quantities, path[-1])
                followed = None if quantity is None else \
                    follow_setting(quantity, param, suffix_changed=change == 'options' and 'suffix' in data)
                if followed is not None:
                    self._replace_quantity(followed)
                    self.quantity_updated.emit(quantity.name)
        except Exception as exc:
            logger.exception(f'applying a device-driven settings change failed: {change!r}')
            self.device_error.emit(str(exc))
        finally:
            self._syncing_from_device = False

    def _relay_settings_change(self, _, changes) -> None:
        """A dock edit on the shared settings tree, forwarded to the device thread - unless
        it's a ``setting=``-backed control's own ``'value'``, which instead goes through
        ``write_requested`` exactly as a toolbar edit would (same pending/timeout/``written``
        pipeline, not a second path reimplementing it). Everything else -
        ``'limits'``/``'options'``/``'childAdded'``, or a plain setting's ``'value'`` - goes
        through ``settings_update_requested`` unchanged. ``'childAdded'``'s own data is
        ``(child, pos)`` with *child* a live ``Parameter`` of this GUI-thread tree - unsafe to
        hand across the thread boundary as-is, so it's serialized first, the same way the
        opposite direction (``DeviceThread._on_plugin_settings_changed``) already does.

        Connected once here, on the one :class:`Controller` every :class:`DeviceWindow` window
        sharing this device attaches to - never per window: they all edit the same settings tree,
        so a per-window connection would fire once per open window for a single edit (duplicating
        any real side effect ``commit_settings`` has), and would vanish entirely the moment
        whichever window happened to register it was closed (Qt auto-disconnects a bound-method
        slot once its receiving ``QObject`` is destroyed).

        A ``setting=``-backed control's own edit while the device is closed fails immediately
        with ``write_failed``, the same rejection ``_require_open`` raises for the equivalent
        programmatic ``controller.<name> = value`` - rather than silently queuing a
        ``write_requested`` doomed to the full write-timeout wait.
        """
        if self._syncing_from_device:
            return  # a change coming from the device, not the user: do not write it back
        for param, change, data in changes:
            if change == 'value':
                quantity = quantity_backed_by(self.capabilities.controls, param.name())
                if quantity is not None:
                    try:
                        self._require_open(quantity.name)
                        self._require_trigger(quantity.name, None)  # a dock edit is the user's
                        self._require_allowed(quantity.name, data)
                    except (OwnershipError, OutOfBounds) as exc:
                        self.write_failed.emit(quantity.name, str(exc))
                        self._restore_dock_value(param, quantity.name)
                        continue
                    except RuntimeError as exc:
                        self.write_failed.emit(quantity.name, str(exc))
                        continue
                    self.write_requested.emit(quantity.name, data)
                    continue
            elif change == 'childAdded':
                data = serialize_child_added(data)
            elif change == 'activated':  # a settings-tree button: a toggle sends whether it is pressed
                data = {'checked': param.opts['checked']} if 'checked' in param.opts else None
            path = self.settings.childPath(param)
            if path is not None:
                self.settings_update_requested.emit(path, data, change)

    def _restore_dock_value(self, param, name: str) -> None:
        """Put a refused dock edit back to *name*'s last confirmed value. Runs inside the tree's own
        change handler; pyqtgraph emits the restore synchronously, so the flag stops it re-entering."""
        if name not in self._last_values:
            return
        self._syncing_from_device = True
        try:
            param.setValue(self._last_values[name])
        finally:
            self._syncing_from_device = False

    def _remember_written_value(self, name: str, value: object) -> None:
        """Keep a confirmed write in ``_last_values`` too, so the property getter - documented as
        returning the latest value *received* - doesn't keep answering with a stale pre-write
        value until the next poll/one-shot read happens to land."""
        self._last_values[name] = value

    def _sync_setting_backed_control_to_dock(self, name: str, value: object) -> None:
        """Mirror a ``setting=``-backed control's confirmed value into the Settings dock.

        ``written`` fires for every confirmed write regardless of origin, but ``apply_write``'s
        ``setting=`` path sets the value with the *thread's* tree signals blocked so a write
        doesn't bounce back as if the plugin had made it - which also means nothing else tells
        *this*, the dock's own GUI-thread copy, about a toolbar-originated write. This is that
        notification. Skipped while ``_syncing_from_device``: a genuine plugin-internal change
        already applied the same value here, moments ago, through the method above.
        """
        if self._syncing_from_device:
            return
        quantity = self._quantity_named(name)
        if quantity is None or not quantity.setting:
            return
        param = get_param_from_name(self.settings, quantity.setting)
        if param is None:
            return
        self._syncing_from_device = True
        try:
            param.setValue(value)
        finally:
            self._syncing_from_device = False

    def _on_status(self, connected: bool, info: str) -> None:
        self._connected = connected
        self._open_failed = self._opening and not connected
        self._opening = False
        if not connected:
            self._polled.clear()  # the thread released these subscriptions when it closed the device
            self._poll_owners.clear()  # no poll_stopped: a window restarts its own grabs on reconnect
            for kind, name in list(self._timers):
                self._stop_timeout(kind, name)
            self._end_all_settle_watches()  # a watch reads the device, which closed from under it
            self._complete_all_steps('the device was closed')  # a scan step must not hang on it
        self.device_status.emit(connected, info)

    def _on_action_done(self, name: str, action_name: str, result: object) -> None:
        """An ``interrupts=True`` action resolves whatever write was in flight too, settling included:
        a control stopped mid-move has nothing left to arrive at. Neither ``settled`` nor
        ``write_failed`` is emitted for it; ``action_done`` is the answer."""
        quantity = self._quantity_named(name)
        action = quantity.actions.get(action_name) if quantity is not None else None
        if action is not None and action.interrupts:
            self._stop_write_timeout(name)
            self._end_settle_watch(name)

    # ── The quantities: one live set, owned here ──

    @property
    def capabilities(self) -> Capabilities:
        """The device's quantities as they are now: declared, made of settings entries (see
        :meth:`add_setting_quantity`), following their settings' ranges and units. Ask again rather than keep it, or
        one of its quantities: a quantity that changes is replaced (``quantity_updated``), the set too when one is
        added or removed (``quantities_changed``)."""
        return self._capabilities

    @property
    def quantities(self) -> list[Quantity]:
        """Every quantity of the device as it is now (see :attr:`capabilities`)"""
        return self._capabilities.quantities

    def quantity(self, name: str) -> Quantity:
        """The quantity *name* as it is now (see :attr:`capabilities`). Raises ValueError for an unknown name."""
        return self._capabilities.quantity(name)

    def _quantity_named(self, name: str) -> Quantity | None:
        """The quantity called *name* as it is now, or None"""
        try:
            return self._capabilities.quantity(name)
        except ValueError:
            return None

    def _replace_quantity(self, quantity: Quantity) -> None:
        """*quantity* in place of the one of its name, where it is kept (declared or made of a setting): the
        live set is rebuilt with it, the one it replaces is left as it was"""
        if any(q.name == quantity.name for q in self._extras):
            self._extras = [quantity if q.name == quantity.name else q for q in self._extras]
        else:
            declared = self._declared
            self._declared = Capabilities(
                measurements=[quantity if q.name == quantity.name else q for q in declared.measurements],
                controls=[quantity if q.name == quantity.name else q for q in declared.controls])
        self._capabilities = self._with_extras(self._extras)

    # ── Settings made quantities: chosen at run time, on top of the declared ones ──

    @property
    def setting_quantities(self) -> list[Quantity]:
        """The quantities made of settings entries with :meth:`add_setting_quantity`, in the order added, as they
        are now."""
        return [self.quantity(q.name) for q in self._extras]

    def add_setting_quantity(self, setting: str, access: Access | str = Access.CONTROL) -> Quantity:
        """Make the settings entry named *setting* a quantity of the device: a control (*access*) written
        and read in the settings tree, or a measurement sent on each change of the entry (see
        :func:`~pymodaq.control_modules.devices.capabilities.quantity_from_setting`). It is driven by name
        (``write``, ``read``, ``poll``...): it has no property. Emits ``quantities_changed([quantity], [])``.

        Raises ValueError if the entry cannot be one (missing, ambiguous, no range or values), or if its
        name or the entry is already a quantity's.
        """
        quantity = quantity_from_setting(params_of(self.settings), setting, access)
        if self._quantity_named(quantity.name) is not None:
            raise ValueError(f'{quantity.name!r} is already a quantity of this device')
        used_by = quantity_backed_by(self.capabilities.quantities, setting)
        if used_by is not None:
            raise ValueError(f'the settings entry {setting!r} is already the quantity {used_by.name!r}')
        extras = self._extras + [quantity]
        self._capabilities = self._with_extras(extras)
        self._extras = extras
        self.extras_requested.emit([q.to_dict() for q in extras])
        quantity = self._quantity_named(quantity.name)
        self.quantities_changed.emit([quantity], [])
        return quantity

    def remove_setting_quantity(self, name: str) -> None:
        """Stop using the settings entry made the quantity *name* as one: its poll stops, its listeners get
        nothing more. Emits ``quantities_changed([], [name])``.

        Raises ValueError if *name* is not a settings entry made a quantity (a declared quantity stays),
        OwnershipError while someone drives it.
        """
        if name not in [q.name for q in self._extras]:
            raise ValueError(f'{name!r} is not a settings entry made a quantity')
        if name in self._owners:
            raise OwnershipError(self._driven_by(name, self._owners[name]))
        self._stop_poll(name)
        self._end_settle_watch(name)
        for kind in ('write', 'read'):
            self._stop_timeout(kind, name)
        self._listeners.pop(name, None)
        self._last_values.pop(name, None)
        self._timeout_overrides.pop(name, None)
        self._epsilon_overrides.pop(name, None)
        self._bounds.pop(name, None)
        self._extras = [q for q in self._extras if q.name != name]
        self._capabilities = self._with_extras(self._extras)
        self.extras_requested.emit([q.to_dict() for q in self._extras])
        self.quantities_changed.emit([], [name])

    def _with_extras(self, extras: list[Quantity]) -> Capabilities:
        """The declared capabilities with *extras* on top, resolved against the live settings tree (entries
        the plugin added in open() included), as new objects: building a Capabilities resolves the quantities it is
        given in place, and the ones handed out so far are left as they were. Raises ValueError as building any
        Capabilities does."""
        declared = self._declared
        return Capabilities(
            measurements=[q.copy() for q in declared.measurements
                          + [q for q in extras if q.access is Access.MEASUREMENT]],
            controls=[q.copy() for q in declared.controls + [q for q in extras if q.access is Access.CONTROL]],
            params=params_of(self.settings))

    # ── Timeouts: one QTimer per (kind, name), started on request, stopped by whichever answer ──
    #
    # No lambda on the timeout connection: PyQt/PySide only auto-drops a connection once its
    # receiver is destroyed when that receiver is a bound method connected directly - a lambda
    # is just a generic callable to the binding, so it gets no such protection, and calling
    # through one into an already-destroyed Controller crashes. kind/
    # name travel as Qt properties on the timer itself instead, read back via sender() in one
    # plain bound-method slot.

    def _start_timeout(self, kind: str, name: str, seconds: float) -> None:
        self._stop_timeout(kind, name)  # a new request replaces the wait, only the latest matters
        timer = QTimer(self)
        timer.setSingleShot(True)
        timer.setInterval(int(seconds * 1000))
        timer.setProperty('kind', kind)
        timer.setProperty('name', name)
        timer.setProperty('seconds', float(seconds))
        timer.timeout.connect(self._on_timeout)
        self._timers[kind, name] = timer
        timer.start()

    def _stop_timeout(self, kind: str, name: str) -> None:
        timer = self._timers.pop((kind, name), None)
        if timer is not None:
            timer.stop()
            timer.deleteLater()

    def _on_timeout(self) -> None:
        timer = self.sender()
        kind, name = timer.property('kind'), timer.property('name')
        if (kind, name) not in self._timers:
            return  # the answer, an interrupting action, or a disconnect already ended the wait
        message = f"no response within {timer.property('seconds'):g} s"
        self._stop_timeout(kind, name)
        if kind == 'write':
            self.write_failed.emit(name, message)
        elif kind == 'step':
            self._complete_step(int(name), {}, message)
        else:
            self.read_failed.emit(name, message)

    def _timeout_of(self, name: str, default: float) -> float:
        """*name*'s timeout set with :meth:`set_timeout`, else its own ``timeout=``, else *default* (a
        ``[device_window]`` config value)."""
        if name in self._timeout_overrides:
            return self._timeout_overrides[name]
        quantity = self._quantity_named(name)
        return default if quantity is None or quantity.timeout is None else quantity.timeout

    def _settle_timeout_of(self, quantity: Quantity) -> float:
        if quantity.name in self._timeout_overrides:
            return self._timeout_overrides[quantity.name]
        return SETTLE_TIMEOUT_S if quantity.settle_timeout is None else quantity.settle_timeout

    def default_timeout(self, name: str) -> float:
        """How long *name* may take, in seconds, without :meth:`set_timeout`: for a control, its settle
        timeout (the time to reach a target, the legacy actuators' Timeout), for a measurement its read
        timeout; the declared ``settle_timeout=``/``timeout=``, else the config's.

        Raises ValueError for an undeclared name.
        """
        self._require_declared([name])
        quantity = self._quantity_named(name)
        if quantity.access is Access.CONTROL:
            return SETTLE_TIMEOUT_S if quantity.settle_timeout is None else quantity.settle_timeout
        return READ_TIMEOUT_S if quantity.timeout is None else quantity.timeout

    def timeout(self, name: str) -> float:
        """How long *name* may take, in seconds: the one :meth:`set_timeout` gave, else :meth:`default_timeout`."""
        return self._timeout_overrides.get(name, self.default_timeout(name))

    def set_timeout(self, name: str, seconds: float | None) -> None:
        """Let *name*'s reads, writes and settling take *seconds* each, over its declared and config
        timeouts, from its next request on (a user's choice, e.g. the Dashboard row's Timeout); None
        goes back to them.

        Raises ValueError for an undeclared name, or *seconds* not positive.
        """
        self._require_declared([name])
        if seconds is None:
            self._timeout_overrides.pop(name, None)
            return
        if not seconds > 0:
            raise ValueError(f'a timeout must be a positive number of seconds, got {seconds}')
        self._timeout_overrides[name] = float(seconds)

    def _require_readback_control(self, name: str) -> Quantity:
        self._require_declared([name])
        quantity = self._quantity_named(name)
        if quantity.access is not Access.CONTROL or not quantity.readback:
            raise ValueError(f'{name!r} is not a control with a readback: it has no epsilon')
        return quantity

    def default_epsilon(self, name: str) -> float:
        """The settling tolerance of the control *name* without :meth:`set_epsilon`: its declared ``epsilon=``.

        Raises ValueError for a name that is not a control with a readback.
        """
        return self._require_readback_control(name).epsilon

    def epsilon(self, name: str) -> float:
        """The settling tolerance of the control *name*: a write is settled once its readback is within it of the target
        (0: as soon as the plugin confirms it). The one :meth:`set_epsilon` gave, else :meth:`default_epsilon`."""
        return self._epsilon_overrides.get(name, self.default_epsilon(name))

    def set_epsilon(self, name: str, epsilon: float | None) -> None:
        """Let the control *name* settle within *epsilon* of its target, over its declared one, from its next write
        on (a user's choice, as a DAQ_Move's Epsilon); 0 does not wait for the readback; None goes back to the
        declared one.

        Raises ValueError for a name that is not a control with a readback, or *epsilon* negative.
        """
        self._require_readback_control(name)
        if epsilon is None:
            self._epsilon_overrides.pop(name, None)
            return
        if epsilon < 0:
            raise ValueError(f'an epsilon must not be negative, got {epsilon}')
        self._epsilon_overrides[name] = float(epsilon)

    def _epsilon_of(self, quantity: Quantity) -> float:
        return self._epsilon_overrides.get(quantity.name, quantity.epsilon)

    # ── Bounds: what a control may be set to, narrowed by the user ──

    def set_bounds(self, name: str, bounds: tuple | list | None) -> None:
        """Narrow what the control *name* may be set to, for every writer (the Dashboard row, the extensions, a
        script): ``(lo, hi)`` for a continuous control (either may be None: left open), the allowed values for a
        discrete one; None takes them away. They narrow the declared range, never widen it (see :meth:`limits`).
        Emits ``quantity_updated(name)``.

        Raises ValueError for an undeclared name, a measurement, a value a discrete control does not have, or a
        continuous pair that is not two numbers with lo <= hi.
        """
        self._require_declared([name])
        quantity = self._quantity_named(name)
        if quantity.access is not Access.CONTROL:
            raise ValueError(f'{name!r} is a measurement: only a control has bounds')
        if bounds is None:
            self._bounds.pop(name, None)
        elif quantity.values:
            unknown = [value for value in bounds if value not in quantity.values]
            if unknown:
                raise ValueError(f'{name!r} has no value {unknown[0]!r}: its values are {list(quantity.values)}')
            self._bounds[name] = [value for value in quantity.values if value in bounds]
        else:
            self._bounds[name] = self._checked_pair(name, bounds)
        self.quantity_updated.emit(name)

    @staticmethod
    def _checked_pair(name: str, bounds) -> tuple:
        try:
            lo, hi = bounds
            lo = None if lo is None else float(lo)
            hi = None if hi is None else float(hi)
        except (TypeError, ValueError):
            raise ValueError(f'the bounds of {name!r} are (lo, hi), two numbers or None, not {bounds!r}') from None
        if lo is not None and hi is not None and lo > hi:
            raise ValueError(f'the bounds of {name!r} are (lo, hi) with lo <= hi, not {bounds!r}')
        return lo, hi

    def bounds(self, name: str) -> tuple | list | None:
        """The bounds :meth:`set_bounds` gave *name*, as set, or None"""
        return self._bounds.get(name)

    def limits(self, name: str) -> tuple | list:
        """What the control *name* may be set to: ``(lo, hi)`` for a continuous one (None: open), its declared range
        narrowed by its bounds; the allowed values for a discrete one."""
        quantity = self._quantity_named(name)
        bounds = self._bounds.get(name)
        if quantity.values:
            return list(bounds) if bounds is not None else list(quantity.values)
        lo, hi = quantity.lo, quantity.hi
        if bounds is not None:
            lo = bounds[0] if lo is None else lo if bounds[0] is None else max(lo, bounds[0])
            hi = bounds[1] if hi is None else hi if bounds[1] is None else min(hi, bounds[1])
        return lo, hi

    def allows(self, name: str, value: object) -> bool:
        """Whether the control *name* may be set to *value* (an array: each of its elements), see :meth:`limits`"""
        limits = self.limits(name)
        if self._quantity_named(name).values:
            return value in limits
        lo, hi = limits
        try:
            array = np.asarray(value, dtype=float)
        except (TypeError, ValueError):
            return True  # not a number: the plugin decides
        # not >= / not <=: a NaN is outside, as in setting_domain.in_domain
        if lo is not None and not np.all(array >= lo):
            return False
        if hi is not None and not np.all(array <= hi):
            return False
        return True

    def _require_allowed(self, name: str, value: object) -> None:
        quantity = self._quantity_named(name)
        if quantity is None or quantity.access is not Access.CONTROL or self.allows(name, value):
            return
        limits = self.limits(name)
        if quantity.values:
            allowed = ', '.join(str(v) for v in limits) or 'none'
            raise OutOfBounds(f'{name}: {value!r} is not allowed (allowed: {allowed})')
        lo, hi = ('-inf' if limits[0] is None else f'{limits[0]:g}', 'inf' if limits[1] is None else f'{limits[1]:g}')
        raise OutOfBounds(f'{name}: {value!r} is outside {lo} to {hi}')

    def _start_write_timeout(self, name: str, _value: object = None) -> None:
        self._start_timeout('write', name, self._timeout_of(name, WRITE_TIMEOUT_S))

    def _stop_write_timeout(self, name: str, _value: object = None) -> None:
        self._stop_timeout('write', name)

    # ── Settling: a confirmed write is done once its readback is within epsilon of the target ──
    #
    # The target is the *confirmed* value carried by ``written``, not the one requested: a
    # ``setting=`` entry may change it (an 'int' entry truncates a float), and a plugin changing its
    # own setting=-backed setpoint emits ``written`` with no request at all. Same no-lambda timer
    # pattern as the timeouts above, for the same reason.

    def _start_settle_watch(self, name: str, value: object) -> None:
        quantity = self._quantity_named(name)
        if quantity is None or quantity.access is not Access.CONTROL:
            return
        self._end_settle_watch(name)
        values = np.asarray(value).ravel()
        if not settles(quantity, self._epsilon_of(quantity)) or values.size != 1:
            self.settled.emit(name, value)  # nothing to compare a readback against: confirmed is arrived
            return
        self._settle_targets[name] = float(values[0])
        seconds = self._settle_timeout_of(quantity)
        self._settle_deadlines[name] = time.monotonic() + seconds
        self._settle_seconds[name] = seconds
        timer = QTimer(self)
        timer.setInterval(int(SETTLE_POLL_MS))
        timer.setProperty('name', name)
        timer.timeout.connect(self._on_settle_tick)
        self._settle_timers[name] = timer
        timer.start()

    def _on_settle_tick(self) -> None:
        name = self.sender().property('name')
        if name not in self._settle_timers:
            return
        if time.monotonic() > self._settle_deadlines[name]:
            seconds = self._settle_seconds[name]
            self._end_settle_watch(name)
            self.write_failed.emit(name, f'did not settle within {seconds:g} s')
            return
        readback = self._quantity_named(name).readback
        # One read at a time: a readback slower than the polls would queue them on the device thread, and what
        # comes next (a stop, a write, another read) would wait for them all.
        if self._connected and readback not in self._settle_reads:
            self._settle_reads.add(readback)
            # on behalf of whoever wrote: never refused as someone else's read
            self._read(readback, functools.partial(self._on_settle_reading, name, readback))

    def _on_settle_read_failed(self, name: str, _message: str) -> None:
        self._settle_reads.discard(name)

    def _on_settle_reading(self, name: str, readback: str, data: object) -> None:
        self._settle_reads.discard(readback)
        if name not in self._settle_timers:
            return  # a newer write, a stop or a disconnect ended this watch: a late reply changes nothing
        values = np.asarray(data).ravel()
        if values.size != 1:
            return
        if abs(float(values[0]) - self._settle_targets[name]) <= self._epsilon_of(self._quantity_named(name)):
            self._end_settle_watch(name)
            self.settled.emit(name, data)

    def _end_settle_watch(self, name: str, *_args) -> None:
        """End *name*'s watch, if any, without emitting anything."""
        self._settle_targets.pop(name, None)
        self._settle_deadlines.pop(name, None)
        self._settle_seconds.pop(name, None)
        timer = self._settle_timers.pop(name, None)
        if timer is not None:
            timer.stop()
            timer.deleteLater()

    def _end_all_settle_watches(self) -> None:
        for name in list(self._settle_timers):
            self._end_settle_watch(name)

    def _start_read_timeout(self, name: str) -> None:
        self._start_timeout('read', name, self._timeout_of(name, READ_TIMEOUT_S))

    def _stop_read_timeout(self, name: str, _value: object = None) -> None:
        self._stop_timeout('read', name)

    def _require_open(self, name: str) -> None:
        if not self._connected:
            raise RuntimeError(f'cannot access {name!r}: the device is not open')

    # ── Ownership: one trigger owner per quantity ──────────────────────────────
    #
    # An owner is any name (an extension's, Owner.USER for a panel takeover). While a quantity is
    # claimed, a write, read, poll, stop_poll or non-interrupting action on it from anyone else
    # (owner=None included) raises OwnershipError. An interrupting action (stop=) is always allowed.
    # Unclaimed quantities are free to anyone, which is every quantity until something claims it.

    def owner_of(self, name: str) -> str | None:
        """The owner currently driving *name*, or None."""
        return self._owners.get(name)

    def claim(self, names, owner: str, force: bool = False) -> Ownership:
        """Make *owner* the only one allowed to trigger *names*, for the duration of a run.

        All or nothing: if another owner holds any of them, raises :class:`OwnershipError` naming it
        and claims none - unless *force*, which takes them over and emits ``ownership_lost(names,
        previous owner, owner)`` once per previous owner, after the takeover. Claiming again what
        *owner* already holds is harmless. Raises ValueError for a name the device doesn't declare.
        """
        names = list(names)
        self._require_declared(names)
        taken = {name: self._owners[name] for name in names if self._owners.get(name) not in (None, owner)}
        acquired = [name for name in names if name in self._polled and self._poll_owners[name] != owner]
        if not force:
            if taken:
                name = next(iter(taken))
                raise OwnershipError(self._driven_by(name, taken[name]))
            if acquired:
                raise OwnershipError(self._acquired_by(acquired[0]))
        for name in names:
            if self._owners.get(name) != owner:
                self._owners[name] = owner
                self.owner_changed.emit(name, owner)
        for name in acquired:  # someone else's acquisition: the new owner starts its own
            self._stop_poll(name)
        for previous in dict.fromkeys(taken.values()):
            self.ownership_lost.emit([n for n, p in taken.items() if p == previous], previous, owner)
        return Ownership(self, names, owner)

    def release(self, names, owner: str) -> None:
        """Release what *owner* still holds among *names*, and stop *owner*'s polls of them, so nothing
        keeps acquiring once a run has ended. Anything held by someone else is left alone."""
        for name in names:
            if self._owners.get(name) == owner:
                del self._owners[name]
                self.owner_changed.emit(name, None)
            if name in self._polled and self._poll_owners[name] == owner:
                self._stop_poll(name)

    def _require_declared(self, names) -> None:
        unknown = [name for name in names if self._quantity_named(name) is None]
        if unknown:
            raise ValueError(f'{unknown} are not quantities of this device')

    @staticmethod
    def _driven_by(name: str, owner: str) -> str:
        return f'{name!r} is driven by {owner}'

    def _acquired_by(self, name: str) -> str:
        owner = self._poll_owners[name]
        return f"{name!r} is acquired by {owner if owner is not None else 'a poll without an owner'}"

    def _require_acquirer(self, name: str, owner: str | None) -> None:
        """Nobody but the one who started *name*'s poll changes it (callers without an owner share)."""
        if name in self._polled and self._poll_owners[name] != owner:
            raise OwnershipError(self._acquired_by(name))

    def _require_trigger(self, name: str, owner: str | None) -> None:
        holder = self._owners.get(name)
        if holder is not None and holder != owner:
            raise OwnershipError(self._driven_by(name, holder))

    def write(self, name: str, value: object, owner: str | None = None) -> None:
        """Write *value* to the control *name*; ``controller.<name> = value`` is this with no owner.

        Raises RuntimeError if the device is not open, OwnershipError if another owner drives *name*,
        OutOfBounds if *value* is outside what *name* may be set to (see :meth:`limits`).
        """
        self._require_open(name)
        self._require_trigger(name, owner)
        self._require_allowed(name, value)
        self.write_requested.emit(name, value)

    def poll(self, name: str, period_ms: float, policy: str = 'latest',
             owner: str | None = None) -> Subscription:
        """Read *name* every *period_ms*: the quantity's one acquisition, started by *owner*.

        *policy* is :class:`Subscription`'s own: ``'latest'`` (the default - a slow consumer
        skips readings instead of queuing them, right for a display) or ``'all'`` (no reading is
        ever dropped, right for lossless recording - see ``Subscription``'s own docstring).
        Polling a name again with the same owner, period and policy returns the same subscription;
        a different period or policy raises, since one physical poll can only honor one policy.
        Every reading updates the property and reaches :meth:`listen`'s listeners. With
        ``policy='all'`` and an ``'all'`` listener, this is stream mode: every reading, each with
        the wall-clock time the plugin's read returned, nothing waiting on any other quantity.
        Raises RuntimeError if the device is not open, OwnershipError if another owner drives *name*
        or already acquires it.
        """
        self._require_open(name)
        self._require_trigger(name, owner)
        self._require_acquirer(name, owner)
        if name in self._polled:
            existing = self._polled[name]
            if existing.period_ms != period_ms:
                raise ValueError(f'{name!r} is already polled every {existing.period_ms} ms')
            if existing.policy != policy:
                raise ValueError(f'{name!r} is already polled with policy {existing.policy!r}')
            return existing
        sub = Subscription(name, period_ms, policy=policy)
        sub.on_data = lambda data, read_time: self._on_reading(name, data, read_time, sub)
        self._polled[name] = sub
        self._poll_owners[name] = owner
        self.subscribe_requested.emit(sub)
        return sub

    def is_polled(self, name: str) -> bool:
        """Whether *name* is being acquired: a poll runs, whoever started it."""
        return name in self._polled

    def stop_poll(self, name: str, owner: str | None = None) -> None:
        """Stop polling *name*. Its property keeps the last value received.

        Raises OwnershipError if another owner drives *name*, or if the poll is someone else's:
        nobody else changes its acquisition.
        """
        self._require_trigger(name, owner)
        self._require_acquirer(name, owner)
        self._stop_poll(name)

    def _stop_poll(self, name: str) -> None:
        sub = self._polled.pop(name, None)
        self._poll_owners.pop(name, None)
        if sub is not None:
            self.unsubscribe_requested.emit(sub)
            self.poll_stopped.emit(name)

    # ── Listeners: passive consumers of every reading ─────────────────────────

    def listen(self, name: str, callback, policy: str = 'latest') -> Listener:
        """Receive every reading of *name* reaching this Controller as ``callback(data, read_time)``.

        Passive: it triggers nothing, and works whoever drives *name* - a viewer keeps showing what a
        scan acquires. Readings are those of polls, one-shot reads and step reads (not
        ``read_blocking``'s, answered on the caller's own thread). See :class:`Listener` for
        *policy*. Raises ValueError for a name the device doesn't declare.
        """
        self._require_declared([name])
        listener = Listener(self, name, callback, policy)
        self._listeners.setdefault(name, []).append(listener)
        return listener

    def _forget_listener(self, listener: Listener) -> None:
        listeners = self._listeners.get(listener.name, [])
        if listener in listeners:
            listeners.remove(listener)

    def _publish(self, name: str, data: object, read_time: float) -> None:
        for listener in list(self._listeners.get(name, [])):
            listener._receive(data, read_time)

    def run_action(self, name: str, action_name: str, checked: bool | None = None,
                   owner: str | None = None) -> None:
        """Call *name*'s declared *action_name* callback. A no-op if it has none. Raises if closed.

        *checked* is the button's new state for a ``checkable`` action, forwarded to the callback as
        its second argument; leave it ``None`` for a plain, non-checkable action. An ``interrupts=True``
        action (``stop=``) is always allowed; any other raises OwnershipError if another owner drives
        *name*.
        """
        self._require_open(name)
        quantity = self._quantity_named(name)
        action = quantity.actions.get(action_name) if quantity is not None else None
        if action is None or not action.interrupts:
            self._require_trigger(name, owner)
        self.action_requested.emit(name, action_name, checked)

    def stop(self, name: str) -> None:
        """Call *name*'s declared ``stop`` action. A no-op if it has none. Raises if the device is closed."""
        self.run_action(name, 'stop')

    def _track_until_released(self, sub: Subscription) -> None:
        """Keep a strong reference to a one-shot *sub* until the device thread releases it.

        Nothing else holds one once the ``read``/``read_blocking`` call that creates it returns,
        and a bound-method connection (``sub.data_ready`` -> ``sub._deliver``, see
        ``Subscription.__init__``) only weakly tracks its own receiver - exactly the protection
        ``_on_timeout``'s own comment describes, which here would silently drop the one reading
        this object exists for, before it ever arrives, instead of protecting anything.
        """
        self._pending_reads.add(sub)
        sub.released.connect(functools.partial(self._pending_reads.discard, sub))

    def last_value(self, name: str) -> object:
        """The latest value known for *name*: its last reading or its last confirmed write, whichever arrived last;
        None until one has. Asks the device nothing, so anyone may call it, while another owner drives *name* too.
        ``controller.<name>`` is this, for a declared quantity; a settings entry made a quantity has no property.

        Raises ValueError if *name* is not a quantity of the device (declared, or a settings entry made one).
        """
        self.capabilities.quantity(name)
        return self._last_values.get(name)

    def read(self, name: str, on_value, owner: str | None = None) -> Subscription:
        """Read *name* once, asynchronously: *on_value(data)* is called when the reading arrives.

        Raises RuntimeError if the device is not open, OwnershipError if another owner drives *name*.
        """
        self._require_open(name)
        self._require_trigger(name, owner)
        return self._read(name, on_value)

    def _read(self, name: str, on_value) -> Subscription:
        """:meth:`read` without the ownership check, for reads made on an owner's behalf (settling)."""
        self._require_open(name)
        self._start_read_timeout(name)
        sub = Subscription(name, None)

        def _on_value(data, read_time):
            self._stop_read_timeout(name)
            self._receive_reading(name, data, read_time)
            on_value(data)

        sub.on_data = _on_value
        self._track_until_released(sub)
        self.subscribe_requested.emit(sub)
        return sub

    def read_blocking(self, name: str, timeout: float = 5.0, owner: str | None = None):
        """Read *name* once and wait for the value. For scripts only: never call it from the device thread.

        Raises OwnershipError if another owner drives *name*.
        """
        self._require_open(name)
        self._require_trigger(name, owner)
        if self.thread.is_device_thread():
            raise RuntimeError('read_blocking would wait on the device thread that must answer it')
        done = threading.Event()
        result: dict[str, object] = {}

        def on_value(data, _read_time):
            result['value'] = data
            done.set()

        # auto_delete=False: a script thread has no event loop to run a queued deletion.
        # Direct: the device thread calls on_value itself, so the script thread needs no event loop.
        sub = Subscription(name, None, auto_delete=False, connection_type=Qt.ConnectionType.DirectConnection)
        sub.on_data = on_value
        self._track_until_released(sub)
        self.subscribe_requested.emit(sub)
        if not done.wait(timeout):
            raise TimeoutError(f'no reading of {name!r} within {timeout} s')
        return result['value']

    # ── Step reads: several quantities at once, matched to their request by a token ──

    def read_step(self, names, on_done=None, owner: str | None = None) -> int:
        """Read *names* once, together, in one request to the device thread: the channels without
        their own ``get=``/``setting=`` share one plugin ``read`` call. Returns the step's token.

        The step completes exactly once, with ``step_done(token, readings, missing)`` and
        ``on_done(readings, missing)``: *readings* maps each name that answered to its reading,
        *missing* lists the others (each also reported by ``read_failed``). It completes on the
        device thread's answer, after the longest read timeout of *names* (their own ``timeout=``,
        else ``READ_TIMEOUT_S``) with every name missing, or when the device
        closes. An answer whose token is no longer pending - a step that already timed out - is
        dropped, so it can never complete a later step. Readings update the properties and reach
        :meth:`listen`'s listeners.

        Raises RuntimeError if the device is not open, ValueError for an undeclared name,
        OwnershipError if another owner drives or acquires one of them.
        """
        names = list(names)
        self._require_open(names[0] if names else '')
        self._require_declared(names)
        for name in names:
            self._require_trigger(name, owner)
            self._require_acquirer(name, owner)
        token = next(self._step_tokens)
        self._steps[token] = (names, on_done)
        seconds = max((self._timeout_of(name, READ_TIMEOUT_S) for name in names), default=READ_TIMEOUT_S)
        self._start_timeout('step', str(token), seconds)
        self.step_requested.emit(token, names)
        return token

    def _on_step_read_done(self, token: int, readings: dict, errors: dict, read_time: float) -> None:
        if token not in self._steps:
            return  # timed out or closed already: a late answer completes nothing
        self._stop_timeout('step', str(token))
        for name, data in readings.items():
            self._receive_reading(name, data, read_time)
        for name, message in errors.items():
            self.read_failed.emit(name, message)
        self._complete_step(token, readings)

    def _complete_step(self, token: int, readings: dict, failure: str | None = None) -> None:
        """Complete step *token* once: with *readings*, the rest missing (each failed with *failure* if given)."""
        names, on_done = self._steps.pop(token, ((), None))
        self._stop_timeout('step', str(token))
        missing = [name for name in names if name not in readings]
        if failure is not None:
            for name in missing:
                self.read_failed.emit(name, failure)
        self.step_done.emit(token, dict(readings), missing)
        if on_done is not None:
            on_done(dict(readings), missing)

    def _complete_all_steps(self, failure: str) -> None:
        for token in list(self._steps):
            self._complete_step(token, {}, failure)

    def close(self) -> None:
        """Stop every poll, fail any read or step still in flight, stop any outstanding
        write/read-timeout wait and end every settle watch.

        A read()/read_blocking() already queued on the device thread when this runs may still be
        answered - closing does not reach back to cancel it - but nothing here waits for that: a
        pending one-shot read is dropped and reported failed immediately, same as a real timeout.
        """
        for sub in self._polled.values():
            self.unsubscribe_requested.emit(sub)
        self._polled.clear()
        self._poll_owners.clear()
        for sub in list(self._pending_reads):
            self.read_failed.emit(sub.channel, 'the device was closed')
        self._pending_reads.clear()
        self._complete_all_steps('the device was closed')
        for kind, name in list(self._timers):
            self._stop_timeout(kind, name)
        self._end_all_settle_watches()

    def _on_reading(self, name: str, data: object, read_time: float, sub: Subscription) -> None:
        self._receive_reading(name, data, read_time)

    def _receive_reading(self, name: str, data: object, read_time: float) -> None:
        """Where every reading reaching the Controller goes - a poll's, a one-shot read's (the settle watch's
        included), a step's - whoever triggered it: it becomes *name*'s last value, goes out as ``new_reading``
        (every quantity's, for the device-wide consumers) and to *name*'s listeners. ``read_blocking`` is the one
        exception: its answer arrives on the device thread, for its caller only."""
        self._last_values[name] = data
        self.new_reading.emit(name, data, read_time)
        self._publish(name, data, read_time)


def clashing_names(names: Iterable[str]) -> list[str]:
    """Those of the quantity *names* a :class:`Controller` already has as attributes: its property would replace it"""
    return sorted(set(names) & (set(dir(Controller)) | {'capabilities', 'settings', 'thread'}))


@functools.lru_cache(maxsize=None)
def controller_class(device_cls: type) -> type:
    """A :class:`Controller` subclass with one property per quantity declared on *device_cls*.

    A quantity may not reuse the name of an existing :class:`Controller` attribute, since the
    property would replace it.
    """
    quantities = Capabilities.from_device(device_cls).quantities
    taken = clashing_names(q.name for q in quantities)
    if taken:
        raise ValueError(f'{device_cls.__name__}: quantity names {taken} clash with Controller attributes')
    attrs = {q.name: _quantity_property(q) for q in quantities}
    return type(f'{device_cls.__name__}Controller', (Controller,), attrs)
