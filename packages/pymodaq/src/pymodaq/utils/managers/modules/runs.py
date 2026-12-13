"""Runs: what an extension holds while it drives channels (a scan, a sequence, an optimization, a PID loop...)

A :class:`ChannelRun` is the ownership lifecycle every run shares: it claims its channels when it starts, or is
refused and keeps nothing; it acts on them as its owner; it stops once - ended, stopped, taken over or failed - and
releases what it holds whatever the way out. Drivers (a step loop, a feedback loop...) stand on it.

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

from typing import TYPE_CHECKING, Any, Callable, Optional, Sequence

from qtpy.QtCore import QObject, Signal

from pymodaq.control_modules.devices.controller import OwnershipError
from pymodaq_utils.logger import get_module_name, set_logger

if TYPE_CHECKING:
    from pymodaq_data.data import DataToExport

    from pymodaq.utils.managers.modules.modules_manager import Claim, ModulesManager

logger = set_logger(get_module_name(__file__))

__all__ = ['ChannelRun', 'RunRefused']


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
        Makes this run a child: it claims nothing, acts under its parent's claim and owner, and stops when its parent
        stops (a sub-sequence, a scan within an optimization). Stopping a child leaves its parent running.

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
        self._keys: list[str] = []
        self._state = 'new'  # new -> running -> stopped

    @property
    def running(self) -> bool:
        return self._state == 'running'

    @property
    def keys(self) -> list[str]:
        """The channels this run claimed (none for a child)"""
        return list(self._keys)

    def start(self, actuators: Sequence[str], detectors: Sequence[str] = ()) -> 'ChannelRun':
        """Claim *actuators* and the *detectors* nobody else drives, all or nothing.

        A detector another owner drives is not claimed: a read takes its owner's next reading (passive); neither is
        one a selected DataMixer triggers itself. A child run claims nothing. Returns the run, a context manager.

        Raises :class:`RunRefused` (nothing claimed) if another owner drives an actuator or a channel is unknown, or
        if the parent run is not running.
        """
        if self._state != 'new':
            raise RuntimeError(f'The run of {self.owner} already started')
        if self.parent_run is not None:
            if not self.parent_run.running:
                raise RunRefused(f'The run of {self.owner} is not running')
            self.parent_run.stopped.connect(self.stop)
        else:
            self._claim = self._claim_channels(actuators, detectors)
            self.manager.ownership_lost.connect(self._on_ownership_lost)
        self._state = 'running'
        return self

    def _claim_channels(self, actuators: Sequence[str], detectors: Sequence[str]) -> 'Claim':
        manager = self.manager
        mixed = set(manager.overridden_detectors(list(detectors)))
        keys = list(actuators) + [key for key in detectors
                                  if key not in mixed and manager.owner_of(key) in (None, self.owner)]
        try:
            claim = manager.claim(keys, self.owner)
        except (OwnershipError, KeyError) as error:  # driven by someone else, or a channel gone
            raise RunRefused(str(error).strip('\'"')) from error
        self._keys = keys
        return claim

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
        if previous == self.owner and set(keys) & set(self.keys):
            self.stop(f'{", ".join(keys)} taken over by {owner}')

    def read(self, keys: Sequence[str], on_done: Callable[['DataToExport', dict], Any], **kwargs) -> int:
        """:meth:`ModulesManager.read` as the run's owner (same arguments)"""
        self._check_running()
        return self.manager.read(keys, on_done, owner=self.owner, **kwargs)

    def write(self, positions: 'DataToExport', on_done: Callable[['DataToExport', dict], Any], **kwargs) -> int:
        """:meth:`ModulesManager.write` as the run's owner (same arguments)"""
        self._check_running()
        return self.manager.write(positions, on_done, owner=self.owner, **kwargs)

    def _check_running(self) -> None:
        if not self.running:
            raise RuntimeError(f'The run of {self.owner} is not running')

    def __enter__(self) -> 'ChannelRun':
        return self

    def __exit__(self, exc_type, exc, _tb) -> None:
        self.stop(str(exc) if exc is not None else self.ENDED)


def _disconnect(signal, slot) -> None:
    try:
        signal.disconnect(slot)
    except (TypeError, RuntimeError):
        pass
