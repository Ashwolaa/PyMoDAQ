"""Runs: what an extension holds while it drives channels (a scan, a sequence, an optimization, a PID loop...)

A :class:`ChannelRun` is the ownership lifecycle every run shares: it claims its channels when it starts, or is
refused and keeps nothing; it acts on them as its owner; it stops once - ended, stopped, taken over or failed - and
releases what it holds whatever the way out. Drivers (a step loop, a feedback loop...) stand on it.

Three roles, kept apart:

- **owner**: a run claims channels and controls them directly (:attr:`ChannelRun.owned`);
- **delegate**: a child run controls some of its parent's channels, named at its start, under its parent's claim
  (a sub-sequence, a sequence's scanner element, a state applied by a sequence);
- **listener**: follows readings only, controlling nothing - a run's detectors another owner drives
  (:attr:`ChannelRun.listened`), a :class:`ReactiveRun` without a run (the DataMixer).

A run writes and acquires only the channels it owns (or was delegated); it reads any.

A third-party extension uses it as::

    run = ChannelRun(dashboard.modules_manager, 'MyExtension')
    run.stopped.connect(on_stopped)  # the reason: ChannelRun.ENDED, a takeover, a failure...
    try:
        run.start(actuators, detectors)
    except RunRefused as refused:  # another owner drives one of them
        show(refused)
        return
    run.write(positions, on_moved)
    ...
    run.stop()  # or with run.start(...): released even when the run raises
"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from typing import TYPE_CHECKING, Any, Callable, Optional, Sequence, Union

from qtpy.QtCore import QObject, Qt, QTimer, Signal, Slot

from pymodaq.control_modules.devices.controller import OwnershipError
from pymodaq.control_modules.devices.data_device import SUPERSEDED
from pymodaq.utils.managers.modules.modules_manager import NO_ANSWER
from pymodaq_utils.logger import get_module_name, set_logger

from pymodaq_data.data import DataToExport

if TYPE_CHECKING:
    from pymodaq.utils.managers.modules.modules_manager import Claim, ModulesManager

logger = set_logger(get_module_name(__file__))

__all__ = ['ChannelRun', 'FeedbackRun', 'Pending', 'ReactiveRun', 'RunRefused', 'StepRun', 'read_once',
           'write_once']


class RunRefused(OwnershipError):
    """A run could not start: another owner drives one of its channels, or one is unknown. Nothing was claimed; the
    message says why."""


class ChannelRun(QObject):
    """The channels a run drives, held as its *owner* from :meth:`start` until it stops

    Parameters
    ----------
    manager: ModulesManager
        Where the channels are.
    owner: str
        Who the run acts as (an :class:`~pymodaq.control_modules.devices.controller.Owner` or any name).
    parent_run: ChannelRun, optional
        Makes this run a delegate of *parent_run*: it claims nothing, controls the channels of its parent it names at
        :meth:`start`, as its parent's owner, and stops when its parent stops (a sub-sequence, a sequence's scanner
        element). Stopping a child leaves its parent running.

    Signals
    -------
    stopped(str)
        Once, when the run stops, with the reason: :attr:`ENDED`, the one given to :meth:`stop`, a takeover...
        Not emitted by a run that was refused.
    """

    stopped = Signal(str)

    ENDED = 'ended'

    def __init__(self, manager: 'ModulesManager', owner: Optional[str] = None,
                 parent_run: Optional['ChannelRun'] = None) -> None:
        super().__init__()
        if parent_run is not None:
            if owner not in (None, parent_run.owner):
                raise ValueError(f'A child run acts as its parent, {parent_run.owner}, not {owner}')
            owner = parent_run.owner
        if not owner:
            raise ValueError('A run needs an owner')
        self.manager = manager
        self.owner: str = owner
        self.parent_run = parent_run
        self.reason: Optional[str] = None  # why it stopped, once it did
        self._claim: Optional['Claim'] = None
        self._owned: list[str] = []
        self._listened: list[str] = []
        self._state = 'new'  # new -> running -> stopped

    @property
    def running(self) -> bool:
        return self._state == 'running'

    @property
    def owned(self) -> list[str]:
        """The channels this run controls: claimed, or delegated by its parent"""
        return list(self._owned)

    keys = owned

    @property
    def listened(self) -> list[str]:
        """The detectors this run only listens to: another owner drives them (or a DataMixer triggers them), a read
        takes their next reading"""
        return list(self._listened)

    def start(self, actuators: Sequence[str], detectors: Sequence[str] = ()) -> 'ChannelRun':
        """Claim *actuators* and the *detectors* nobody else drives, all or nothing; listen to the other detectors.

        A detector another owner drives is not claimed: a read takes its owner's next reading (passive); neither is
        one a selected DataMixer triggers itself. A child run claims nothing: it is delegated *actuators* and the
        *detectors* its parent owns, and listens to the others. Returns the run, a context manager.

        Raises :class:`RunRefused` (nothing claimed) if another owner drives an actuator or a channel is unknown; for
        a child, if its parent is not running or does not own one of the *actuators*.
        """
        if self._state != 'new':
            raise RuntimeError(f'The run of {self.owner} already started')
        if self.parent_run is not None:
            self._delegate(actuators, detectors)
            self.parent_run.stopped.connect(self.stop)
        else:
            self._claim = self._claim_channels(actuators, detectors)
            self.manager.ownership_lost.connect(self._on_ownership_lost)
        self._state = 'running'
        return self

    def _claim_channels(self, actuators: Sequence[str], detectors: Sequence[str]) -> 'Claim':
        manager = self.manager
        mixed = set(manager.overridden_detectors(list(detectors)))
        claimed = [key for key in detectors if key not in mixed and manager.owner_of(key) in (None, self.owner)]
        keys = list(actuators) + claimed
        try:
            claim = manager.claim(keys, self.owner)
        except (OwnershipError, KeyError) as error:  # driven by someone else, or a channel gone
            raise RunRefused(str(error).strip('\'"')) from error
        self._owned = keys
        self._listened = [key for key in detectors if key not in claimed]
        return claim

    def _delegate(self, actuators: Sequence[str], detectors: Sequence[str]) -> None:
        parent = self.parent_run
        if not parent.running:
            raise RunRefused(f'The run of {self.owner} is not running')
        held = set(parent.owned)
        missing = [key for key in actuators if key not in held]
        if missing:
            raise RunRefused(f'{", ".join(missing)} not held by the run of {self.owner}')
        self._owned = list(actuators) + [key for key in detectors if key in held]
        self._listened = [key for key in detectors if key not in held]

    def stop(self, reason: str = ENDED) -> None:
        """Stop the run, releasing what it holds; ``stopped(reason)`` is emitted the first time only"""
        if self._state != 'running':
            self._state = 'stopped' if self._state == 'new' else self._state
            return
        self._state = 'stopped'
        self.reason = reason
        if self.parent_run is not None:
            _disconnect(self.parent_run.stopped, self.stop)
        else:
            _disconnect(self.manager.ownership_lost, self._on_ownership_lost)
        if self._claim is not None:
            self._claim.release()  # only what the owner still holds: a takeover keeps what it took
            self._claim = None
        self.stopped.emit(reason)

    def release(self) -> None:
        """Release what the run holds; harmless twice, after a stop or before a start"""
        self.stop()

    def _on_ownership_lost(self, keys: list, previous: str, owner: str) -> None:
        if previous == self.owner and set(keys) & set(self._owned):
            self.stop(f'{", ".join(keys)} taken over by {owner}')

    def read(self, keys: Sequence[str], on_done: Callable[['DataToExport', dict], Any], **kwargs) -> int:
        """:meth:`ModulesManager.read` as the run's owner (same arguments)"""
        self._check_running()
        return self.manager.read(keys, on_done, owner=self.owner, **kwargs)

    def write(self, positions: 'DataToExport', on_done: Callable[['DataToExport', dict], Any], **kwargs) -> int:
        """:meth:`ModulesManager.write` as the run's owner (same arguments). Raises OwnershipError, writing nothing,
        if one of *positions* is not a channel the run owns"""
        self._check_running()
        names = positions.get_names() if hasattr(positions, 'get_names') else []
        self._check_owned(names)
        return self.manager.write(positions, on_done, owner=self.owner, **kwargs)

    def start_acquisition(self, keys: Sequence[str], **kwargs) -> dict[str, str]:
        """:meth:`ModulesManager.start_acquisition` as the run's owner (same arguments; the run's channels only)"""
        self._check_running()
        self._check_owned(keys)
        return self.manager.start_acquisition(keys, owner=self.owner, **kwargs)

    def stop_acquisition(self, keys: Sequence[str]) -> dict[str, str]:
        """:meth:`ModulesManager.stop_acquisition` as the run's owner (the run's channels only)"""
        self._check_running()
        self._check_owned(keys)
        return self.manager.stop_acquisition(keys, owner=self.owner)

    def _check_owned(self, keys: Sequence[str]) -> None:
        foreign = [key for key in keys if key not in self._owned]
        if foreign:
            raise OwnershipError(f'{", ".join(foreign)} not held by the run of {self.owner}: it can only read them')

    def in_worker(self, fn: Callable[..., Any], *args, **kwargs) -> 'Pending':
        """Compute *fn(*args, **kwargs)* in a worker thread, for a heavy compute that must not freeze the GUI
        (a Bayesian ask); returns its :class:`Pending` result, delivered in the GUI thread. *fn* must not touch Qt
        objects (settings, plots...): those stay in the GUI thread."""
        return in_worker(fn, *args, **kwargs)

    def _check_running(self) -> None:
        if not self.running:
            raise RuntimeError(f'The run of {self.owner} is not running')

    def __enter__(self) -> 'ChannelRun':
        return self

    def __exit__(self, exc_type, exc, _tb) -> None:
        self.stop(str(exc) if exc is not None else self.ENDED)


# ── Results computed in a worker ─────────────────────────────────────────────


class Pending:
    """A result to come: :meth:`on_done` calls back with it (or with why it failed), in the GUI thread

    A plain Python object, not a Qt one: the worker computing it may drop the last reference to it.
    """

    def __init__(self) -> None:
        self._settled = False
        self._value: Any = None
        self._error: Optional[str] = None
        self._callbacks: list[tuple[Callable[[Any], Any], Optional[Callable[[str], Any]]]] = []

    @classmethod
    def resolved(cls, value: Any) -> 'Pending':
        pending = cls()
        pending.resolve(value)
        return pending

    @property
    def settled(self) -> bool:
        return self._settled

    def on_done(self, on_value: Callable[[Any], Any], on_error: Optional[Callable[[str], Any]] = None) -> None:
        """Call *on_value(value)* once the result is there, or *on_error(message)* if it failed; at once if it is"""
        if self._settled:
            self._call(on_value, on_error)
        else:
            self._callbacks.append((on_value, on_error))

    def then(self, fn: Callable[[Any], Any]) -> 'Pending':
        """The result of *fn(value)*, called in the GUI thread once this one is there; *fn* may return a Pending,
        awaited in turn. A failure, here or in *fn*, fails the result"""
        chained = Pending()

        def call(value: Any) -> None:
            try:
                result = fn(value)
            except Exception as error:
                logger.exception(f'{error}')
                chained.reject(str(error))
                return
            if isinstance(result, Pending):
                result.on_done(chained.resolve, chained.reject)
            else:
                chained.resolve(result)
        self.on_done(call, chained.reject)
        return chained

    def resolve(self, value: Any) -> None:
        self._settle(value, None)

    def reject(self, message: str) -> None:
        self._settle(None, message)

    def _settle(self, value: Any, error: Optional[str]) -> None:
        if self._settled:
            return
        self._settled, self._value, self._error = True, value, error
        callbacks, self._callbacks = self._callbacks, []
        for on_value, on_error in callbacks:
            self._call(on_value, on_error)

    def _call(self, on_value: Callable[[Any], Any], on_error: Optional[Callable[[str], Any]]) -> None:
        if self._error is None:
            on_value(self._value)
        elif on_error is not None:
            on_error(self._error)


class _Relay(QObject):
    """Brings a worker's result back to the GUI thread: one for the application, never deleted"""
    deliver = Signal(object)

    def __init__(self) -> None:
        super().__init__()
        self.deliver.connect(self._call)

    @Slot(object)
    def _call(self, call: Callable[[], None]) -> None:
        call()


_relay: Optional[_Relay] = None
_workers: Optional[ThreadPoolExecutor] = None


def in_worker(fn: Callable[..., Any], *args, **kwargs) -> Pending:
    """Compute *fn(*args, **kwargs)* in a worker thread; its :class:`Pending` result is delivered in the GUI
    thread. Call it from the GUI thread."""
    global _relay, _workers
    if _relay is None:
        _relay = _Relay()
        _workers = ThreadPoolExecutor(max_workers=4, thread_name_prefix='pymodaq-run')
    relay = _relay
    pending = Pending()

    def work() -> None:
        try:
            value = fn(*args, **kwargs)
        except Exception as error:
            logger.exception(f'{error}')
            message = str(error)  # error is gone once the except block ends
            relay.deliver.emit(lambda: pending.reject(message))
            return
        relay.deliver.emit(lambda: pending.resolve(value))
    assert _workers is not None
    _workers.submit(work)
    return pending


# ── Drivers ──────────────────────────────────────────────────────────────────


Positions = Any  # what a run writes: a DataToActuators (its ``mode`` used), or anything its manager takes
StepResult = Union[Positions, Pending, None]

_FAILED = object()  # a hook raised: the driver already failed


class _Driver(QObject):
    """What every driver shares: the run it drives, :meth:`pause` / :meth:`resume`, :meth:`stop` (driving stops, the
    run goes on; it also follows the run stopping), and a failure - a hook raising, a reading missing, a write refused -
    stopping the run with the reason"""

    def __init__(self, run: Optional[ChannelRun]) -> None:
        super().__init__()
        self.run = run
        self.paused = False
        self.active = False
        if run is not None:
            run.stopped.connect(self._on_run_stopped)

    def pause(self) -> None:
        self.paused = True

    def resume(self) -> None:
        self.paused = False

    def stop(self) -> None:
        """Stop driving, leaving the run"""
        self.active = False

    def _on_run_stopped(self, _reason: str) -> None:
        self.stop()

    @property
    def _live(self) -> bool:
        return self.active and self.run is not None and self.run.running

    def _fail(self, message: str) -> None:
        if not self._live:
            return
        self.stop()
        self.run.stop(message)

    def _compute(self, hook: Callable[..., Any], *args) -> Any:
        """*hook(*args)*, or :data:`_FAILED` (the run stopped with why) if it raised"""
        try:
            return hook(*args)
        except Exception as error:
            logger.exception(f'{error}')
            self._fail(str(error))
            return _FAILED

    def _write(self, positions: Positions, on_done: Callable[['DataToExport', dict], Any], **kwargs) -> None:
        self.run.write(positions, on_done, mode=getattr(positions, 'mode', 'abs'), **kwargs)

    def _got_all(self, missing: dict, what: str = 'data') -> bool:
        """Whether a read answered for every key; else the run stops"""
        if missing:
            self._fail(f'no {what} from {missing}')
        return not missing

    def _on_written_lenient(self, _positions: 'DataToExport', failed: dict) -> None:
        """A write not waited for: refused stops the run; still moving at the timeout, or superseded by the next
        write, is only logged"""
        if not self._live:
            return
        refused = {key: why for key, why in failed.items() if why not in (NO_ANSWER, SUPERSEDED)}
        if refused:
            self._fail(f'could not move {refused}')
        elif failed:
            logger.warning(f'{self.run.owner}: {", ".join(failed)} still moving after the timeout')


class StepRun(_Driver):
    """The Step driver: write the positions, wait for them, read the detectors, compute the next positions, as fast
    as the hardware answers (an optimizer, an adaptive scan)

    *first()* gives the first positions, *next(readings)* the next ones from the last step's readings, or None when
    done (``finished`` is then emitted; the run goes on, for a last move maybe: the extension stops it). Either may
    return a :class:`Pending` (``run.in_worker(...)``), awaited without blocking.

    A failed or late write or read, or a hook raising, stops the run with the reason. :meth:`pause` finishes the
    step in progress and holds its next positions (the run keeps its claim); :meth:`resume` writes them.
    :meth:`stop` drops the driver, leaving the run (a restart with new hooks).
    """

    finished = Signal()

    def __init__(self, run: ChannelRun, detectors: Sequence[str], first: Callable[[], StepResult],
                 next: Callable[['DataToExport'], StepResult]) -> None:
        super().__init__(run)
        self.detectors = list(detectors)
        self._first = first
        self._next = next
        self._held: Optional[Positions] = None
        self._has_held = False
        self._write_timer = QTimer(self)  # each step starts from the event loop: no recursion, the GUI breathes
        self._write_timer.setSingleShot(True)
        self._write_timer.timeout.connect(self._write_held)

    def start(self) -> None:
        self.active = True
        self._advance(self._first)

    def resume(self) -> None:
        super().resume()
        if self._has_held:
            self._write_timer.start(0)

    def stop(self) -> None:
        super().stop()
        self._write_timer.stop()
        self._held, self._has_held = None, False

    def _advance(self, hook: Callable[..., StepResult], *args) -> None:
        result = self._compute(hook, *args)
        if result is _FAILED:
            return
        if isinstance(result, Pending):
            result.on_done(self._on_positions, self._fail)
        else:
            self._on_positions(result)

    def _on_positions(self, positions: Optional[Positions]) -> None:
        if not self._live:
            return
        if positions is None:
            self.active = False
            self.finished.emit()
            return
        self._held, self._has_held = positions, True
        if not self.paused:
            self._write_timer.start(0)

    def _write_held(self) -> None:
        if not self._live or not self._has_held or self.paused:
            return
        positions, self._held, self._has_held = self._held, None, False
        self._write(positions, self._on_written)

    def _on_written(self, _positions: 'DataToExport', failed: dict) -> None:
        if not self._live:
            return
        if failed:
            self._fail(f'could not move {failed}')
            return
        self.run.read(self.detectors, self._on_read)

    def _on_read(self, data: 'DataToExport', missing: dict) -> None:
        if self._live and self._got_all(missing):
            self._advance(self._next, data)


class FeedbackRun(_Driver):
    """The Feedback driver: every *period_s*, read the detectors, compute the positions, write them without waiting
    (a PID loop)

    *next(readings)* gives the positions to write, or None to write nothing this tick. A tick whose previous read has
    not answered is skipped (counted in :attr:`skipped`), never queued. *read_first* keys are read once before the
    first tick (a relative output needs the actuators' positions known). *readbacks* are read with the detectors at
    every tick, for relative positions to start from where the actuators are, not from their targets, which a loop
    faster than an actuator would send far ahead of it; *next* does not get them.

    A failed read, a refused write or a hook raising stops the run with the reason; a write still moving at the
    actuators' timeout, or replaced by the next tick's, is only logged. :meth:`pause` keeps reading and computing,
    writing nothing (the run keeps its claim); :meth:`stop` stops ticking, leaving the run.
    """

    def __init__(self, run: ChannelRun, detectors: Sequence[str], period_s: float,
                 next: Callable[['DataToExport'], Optional[Positions]], read_first: Sequence[str] = (),
                 readbacks: Sequence[str] = ()) -> None:
        super().__init__(run)
        self.detectors = list(detectors)
        self.read_first = list(read_first)
        self.readbacks = [key for key in readbacks if key not in self.detectors]  # those not recorded anyway
        self._from_reading = {'from_reading': True} if readbacks else {}
        self._next = next
        self.skipped = 0  # ticks skipped: the previous read had not answered
        self._reading = False
        self._timer = QTimer(self)
        self._timer.setTimerType(Qt.TimerType.PreciseTimer)
        self._timer.timeout.connect(self._tick)
        self.set_period(period_s)

    def set_period(self, period_s: float) -> None:
        self._timer.setInterval(max(1, int(round(period_s * 1000))))

    def start(self) -> None:
        self.active = True
        if self.read_first:
            self.run.read(self.read_first, self._on_first_read)
        else:
            self._begin()

    def _on_first_read(self, _data: 'DataToExport', missing: dict) -> None:
        if self._live and self._got_all(missing, 'position'):
            self._begin()

    def _begin(self) -> None:
        self._timer.start()
        self._tick()

    def stop(self) -> None:
        super().stop()
        self._timer.stop()

    def _tick(self) -> None:
        if not self._live:
            return
        if self._reading:
            self.skipped += 1
            return
        self._reading = True
        self.run.read(self.detectors + self.readbacks, self._on_read)

    def _on_read(self, data: 'DataToExport', missing: dict) -> None:
        self._reading = False
        if not (self._live and self._got_all(missing)):
            return
        if self.readbacks:
            data = DataToExport(data.name, control_module='DAQ_Viewer',
                                data=[dwa for dwa in data if dwa.get_full_name() not in self.readbacks])
        positions = self._compute(self._next, data)
        if positions is not None and positions is not _FAILED and not self.paused:
            self._write(positions, self._on_written_lenient, **self._from_reading)


class ReactiveRun(_Driver):
    """The Reactive driver: react to the readings of *keys*, whoever triggers them (passive: it triggers nothing,
    claims nothing): a DataMixer, an interlock

    With *together*, *react(readings)* is called once every key has a new reading since the last call, with the
    latest of each ({key: DataToExport}); else with each reading alone. What it returns, if not None, is written as
    the *run*'s owner, without waiting: only with a *run* (a refused write stops it); without one, returning
    positions raises. :meth:`pause` ignores the readings (and drops the round in progress) until :meth:`resume`;
    :meth:`stop` stops listening.
    """

    def __init__(self, manager: 'ModulesManager', keys: Sequence[str],
                 react: Callable[[dict], Optional[Positions]], run: Optional[ChannelRun] = None,
                 together: bool = True) -> None:
        super().__init__(run)
        self.manager = manager
        self.keys = list(keys)
        self.together = together
        self._react = react
        self._latest: dict[str, Any] = {}
        self._stops: list[Callable[[], None]] = []

    @property
    def listening(self) -> bool:
        return self.active

    def start(self) -> None:
        self.stop()
        self._stops = [self.manager.listen(key, lambda data, key=key: self._on_reading(key, data), whole=True)
                       for key in self.keys]
        self.active = True

    def stop(self) -> None:
        super().stop()
        stops, self._stops = self._stops, []
        for stop in stops:
            stop()
        self._latest = {}

    def pause(self) -> None:
        super().pause()
        self._latest = {}

    def _on_reading(self, key: str, data: Any) -> None:
        if self.paused or not self.active:
            return
        if not self.together:
            self._call({key: data})
            return
        self._latest[key] = data
        if len(self._latest) == len(self.keys):
            readings = {key: self._latest[key] for key in self.keys}
            self._latest = {}
            self._call(readings)

    def _call(self, readings: dict) -> None:
        positions = self._react(readings)  # raising here reaches whoever published the reading
        if positions is None:
            return
        if self.run is None:
            raise RuntimeError('A ReactiveRun writes only within a run: give it one')
        if self.run.running:
            self._write(positions, self._on_written_lenient)


# ── One-shots ────────────────────────────────────────────────────────────────


def read_once(manager: 'ModulesManager', owner: str, keys: Sequence[str],
              on_done: Callable[['DataToExport', dict], Any], claim: Sequence[str] = (), **kwargs) -> int:
    """One read of *keys* as *owner* (:meth:`ModulesManager.read`'s arguments), outside any run (a snap). *claim*
    keys are held for its duration (raises :class:`RunRefused` if another owner drives one, reading nothing)"""
    return _once(manager, owner, claim, lambda done: manager.read(keys, done, owner=owner, **kwargs), on_done)


def write_once(manager: 'ModulesManager', owner: str, positions: 'DataToExport',
               on_done: Callable[['DataToExport', dict], Any], claim: Sequence[str] = (), **kwargs) -> int:
    """One write of *positions* as *owner* (:meth:`ModulesManager.write`'s arguments), outside any run (a Go to).
    *claim* keys are held until it answers (raises :class:`RunRefused` if another owner drives one, moving
    nothing)"""
    return _once(manager, owner, claim, lambda done: manager.write(positions, done, owner=owner, **kwargs), on_done)


def _once(manager: 'ModulesManager', owner: str, claim: Sequence[str], request: Callable[[Callable], int],
          on_done: Callable[['DataToExport', dict], Any]) -> int:
    if not claim:
        return request(on_done)
    run = ChannelRun(manager, owner).start(list(claim))

    def done(data: 'DataToExport', failed: dict) -> None:
        try:
            on_done(data, failed)
        finally:
            run.stop()
    try:
        return request(done)
    except Exception:
        run.stop()
        raise


def _disconnect(signal, slot) -> None:
    try:
        signal.disconnect(slot)
    except (TypeError, RuntimeError):
        pass
