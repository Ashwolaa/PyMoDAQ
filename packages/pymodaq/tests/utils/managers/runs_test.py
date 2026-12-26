"""ChannelRun: a run's ownership lifecycle (claim or refuse, stop on a takeover, release on every exit), against a fake
ModulesManager holding nothing but owners"""
from __future__ import annotations

from typing import Optional

import pytest
from qtpy.QtCore import QObject, Signal

from pymodaq.control_modules.devices.controller import OwnershipError
from pymodaq.utils.managers.modules.runs import ChannelRun, RunRefused


class FakeClaim:
    def __init__(self, manager: 'FakeManager', keys: list, owner: str):
        self.manager = manager
        self.keys = keys
        self.owner = owner

    def release(self):
        for key in self.keys:
            if self.manager.owners.get(key) == self.owner:
                del self.manager.owners[key]


class FakeManager(QObject):
    """What ChannelRun uses of a ModulesManager: claims by owner, takeovers, reads and writes recorded"""
    ownership_lost = Signal(list, str, str)

    def __init__(self, channels=('x', 'y', 'cam', 'pm'), mixed: tuple = ()):
        super().__init__()
        self.channels = set(channels)
        self.owners: dict[str, str] = {}
        self.mixed = mixed  # the detectors a selected DataMixer triggers itself
        self.claims: list[list] = []
        self.reads: list[tuple] = []
        self.writes: list[tuple] = []

    def owner_of(self, key: str) -> Optional[str]:
        return self.owners.get(key)

    def overridden_detectors(self, selected) -> list:
        return [key for key in selected if key in self.mixed]

    def claim(self, keys, owner, force=False):
        unknown = [key for key in keys if key not in self.channels]
        if unknown:
            raise KeyError(f'No channel {", ".join(unknown)}')
        held = [key for key in keys if self.owners.get(key) not in (None, owner)]
        if held and not force:
            raise OwnershipError(f'{held[0]} is driven by {self.owners[held[0]]}')
        for key in keys:
            self.owners[key] = owner
        self.claims.append(list(keys))
        return FakeClaim(self, list(keys), owner)

    def take_over(self, keys, owner):
        previous = self.owners[keys[0]]
        self.claim(keys, owner, force=True)
        self.ownership_lost.emit(list(keys), previous, owner)

    def read(self, keys, on_done, owner=None, **kwargs):
        self.reads.append((list(keys), owner))
        return 1

    def write(self, positions, on_done, mode='abs', owner=None, **kwargs):
        self.writes.append((positions, owner))
        return 2

    def start_acquisition(self, keys, owner=None, period_ms=None):
        self.acquisitions = getattr(self, 'acquisitions', []) + [(list(keys), owner)]
        return {}

    def stop_acquisition(self, keys, owner=None):
        return {}


@pytest.fixture
def manager():
    return FakeManager()


@pytest.fixture
def stops():
    return []


def started(manager, stops, owner='Scan', actuators=('x',), detectors=('cam',), **kwargs) -> ChannelRun:
    run = ChannelRun(manager, owner, **kwargs)
    run.stopped.connect(stops.append)
    run.start(list(actuators), list(detectors))
    return run


class TestStart:
    def test_a_run_claims_its_actuators_and_detectors(self, manager, stops):
        run = started(manager, stops)
        assert manager.owners == {'x': 'Scan', 'cam': 'Scan'}
        assert run.running
        assert run.keys == ['x', 'cam']

    def test_a_detector_another_owner_drives_is_read_passively_not_claimed(self, manager, stops):
        manager.owners['cam'] = 'PID'
        run = started(manager, stops)
        assert manager.owners == {'x': 'Scan', 'cam': 'PID'}
        assert run.keys == ['x']

    def test_a_detector_a_selected_data_mixer_triggers_is_left_to_it(self, stops):
        manager = FakeManager(mixed=('cam',))
        started(manager, stops, detectors=('cam', 'pm'))
        assert manager.owners == {'x': 'Scan', 'pm': 'Scan'}

    def test_an_actuator_another_owner_drives_refuses_the_run_keeping_nothing(self, manager, stops):
        manager.owners['x'] = 'PID'
        run = ChannelRun(manager, 'Scan')
        with pytest.raises(RunRefused, match='x is driven by PID') as refused:
            run.start(['x', 'y'], ['cam'])
        assert isinstance(refused.value, OwnershipError)
        assert manager.owners == {'x': 'PID'}
        assert not run.running

    def test_an_unknown_channel_refuses_the_run(self, manager):
        with pytest.raises(RunRefused, match='No channel z'):
            ChannelRun(manager, 'Scan').start(['z'], [])

    def test_a_refused_run_is_not_stopped_it_never_started(self, manager, stops):
        manager.owners['x'] = 'PID'
        run = ChannelRun(manager, 'Scan')
        run.stopped.connect(stops.append)
        with pytest.raises(RunRefused):
            run.start(['x'], [])
        assert stops == []

    def test_a_run_starts_once(self, manager, stops):
        run = started(manager, stops)
        with pytest.raises(RuntimeError):
            run.start(['y'], [])


class TestStop:
    def test_stop_releases_the_claim_and_says_why_once(self, manager, stops):
        run = started(manager, stops)
        run.stop('user stopped')
        run.stop('again')
        run.release()
        assert manager.owners == {}
        assert stops == ['user stopped']
        assert not run.running
        assert run.reason == 'user stopped'

    def test_release_before_start_is_harmless(self, manager, stops):
        run = ChannelRun(manager, 'Scan')
        run.stopped.connect(stops.append)
        run.release()
        assert stops == []

    def test_a_takeover_of_one_of_its_channels_stops_the_run(self, manager, stops):
        run = started(manager, stops)
        manager.take_over(['x'], 'user')
        assert stops == ['x taken over by user']
        assert not run.running
        assert manager.owners == {'x': 'user'}  # what was taken stays taken, the rest is released

    def test_a_takeover_of_another_runs_channel_leaves_it_running(self, manager, stops):
        run = started(manager, stops)
        manager.owners['y'] = 'PID'
        manager.take_over(['y'], 'user')
        assert run.running
        assert stops == []

    def test_after_stop_a_takeover_signal_reaches_nothing(self, manager, stops):
        run = started(manager, stops)
        run.stop('done')
        manager.owners['x'] = 'Scan'
        manager.take_over(['x'], 'user')
        assert stops == ['done']

    def test_a_context_manager_releases_on_an_exception_giving_it_as_reason(self, manager, stops):
        run = ChannelRun(manager, 'Scan')
        run.stopped.connect(stops.append)
        with pytest.raises(ValueError):
            with run.start(['x'], []):
                raise ValueError('boom')
        assert manager.owners == {}
        assert stops == ['boom']

    def test_a_context_manager_ends_the_run(self, manager, stops):
        run = ChannelRun(manager, 'Scan')
        run.stopped.connect(stops.append)
        with run.start(['x'], []):
            pass
        assert stops == [ChannelRun.ENDED]


class TestReadWrite:
    def test_reads_and_writes_go_as_the_runs_owner(self, manager, stops):
        run = started(manager, stops)
        run.read(['cam'], lambda *_: None)
        run.write('positions', lambda *_: None)
        assert manager.reads == [(['cam'], 'Scan')]
        assert manager.writes == [('positions', 'Scan')]

    def test_a_stopped_run_reads_and_writes_nothing(self, manager, stops):
        run = started(manager, stops)
        run.stop('done')
        with pytest.raises(RuntimeError):
            run.read(['cam'], lambda *_: None)
        with pytest.raises(RuntimeError):
            run.write('positions', lambda *_: None)
        assert manager.reads == manager.writes == []


class TestRoles:
    """Owned: claimed, controlled directly; delegated: controlled under a parent's claim; listened: data only"""

    def test_a_run_owns_what_it_claimed_and_listens_to_the_detectors_others_drive(self, manager, stops):
        manager.owners['pm'] = 'PID'
        run = started(manager, stops, actuators=('x',), detectors=('cam', 'pm'))
        assert run.owned == ['x', 'cam']
        assert run.listened == ['pm']

    def test_a_run_writes_only_what_it_owns(self, manager, stops):
        run = started(manager, stops, actuators=('x',), detectors=('cam',))
        with pytest.raises(OwnershipError, match='y'):
            run.write(positions('y'), lambda *_: None)
        assert manager.writes == []
        run.write(positions('x'), lambda *_: None)
        assert len(manager.writes) == 1

    def test_a_run_acquires_only_what_it_owns(self, manager, stops):
        manager.owners['pm'] = 'PID'
        run = started(manager, stops, actuators=('x',), detectors=('cam', 'pm'))
        with pytest.raises(OwnershipError, match='pm'):
            run.start_acquisition(['pm'])
        run.start_acquisition(['cam'])
        assert manager.acquisitions == [(['cam'], 'Scan')]

    def test_a_child_is_delegated_only_the_keys_it_names(self, manager, stops):
        parent = started(manager, stops, actuators=('x', 'y'), detectors=('cam',))
        child = ChannelRun(manager, parent_run=parent).start(['x'], ['cam'])
        assert child.owned == ['x', 'cam']
        with pytest.raises(OwnershipError, match='y'):
            child.write(positions('y'), lambda *_: None)

    def test_a_child_naming_a_key_its_parent_does_not_own_is_refused(self, manager, stops):
        parent = started(manager, stops, actuators=('x',), detectors=())
        with pytest.raises(RunRefused, match='y'):
            ChannelRun(manager, parent_run=parent).start(['x', 'y'])

    def test_a_childs_detector_its_parent_only_listens_to_is_listened(self, manager, stops):
        manager.owners['pm'] = 'PID'
        parent = started(manager, stops, actuators=('x',), detectors=('pm',))
        child = ChannelRun(manager, parent_run=parent).start([], ['pm'])
        assert child.owned == [] and child.listened == ['pm']


def positions(*keys):
    from pymodaq.utils.data import DataActuator, DataToActuators
    return DataToActuators('positions', data=[DataActuator(key, data=1.) for key in keys], mode='abs')


class TestNesting:
    def test_a_child_run_claims_nothing_and_acts_as_its_parents_owner(self, manager, stops):
        parent = started(manager, stops)
        child = ChannelRun(manager, parent_run=parent)
        child.start(['x'], ['cam'])
        assert manager.claims == [['x', 'cam']]
        assert child.owner == 'Scan'
        child.write('positions', lambda *_: None)
        assert manager.writes == [('positions', 'Scan')]

    def test_a_child_stops_with_its_parent(self, manager, stops):
        parent = started(manager, stops)
        child_stops = []
        child = ChannelRun(manager, parent_run=parent)
        child.stopped.connect(child_stops.append)
        child.start(['x'], [])
        manager.take_over(['x'], 'user')
        assert child_stops == ['x taken over by user']
        assert not child.running

    def test_a_child_stopping_leaves_its_parent_and_the_claim(self, manager, stops):
        parent = started(manager, stops)
        child = ChannelRun(manager, parent_run=parent)
        child.start(['x'], [])
        child.stop('sub-sequence done')
        assert parent.running
        assert manager.owners == {'x': 'Scan', 'cam': 'Scan'}

    def test_a_child_of_a_stopped_parent_cannot_start(self, manager, stops):
        parent = started(manager, stops)
        parent.stop('done')
        with pytest.raises(RunRefused):
            ChannelRun(manager, parent_run=parent).start(['x'], [])

    def test_a_child_owner_is_its_parents(self, manager, stops):
        parent = started(manager, stops)
        with pytest.raises(ValueError):
            ChannelRun(manager, 'Other', parent_run=parent)


# ── Workers and the Step driver ──────────────────────────────────────────────

import threading

from pymodaq.utils.managers.modules.runs import Pending, StepRun


class AnsweringManager(FakeManager):
    """Answers each write and read at once (synchronously), or fails the keys in *fail_writes* / *fail_reads*"""

    def __init__(self):
        super().__init__()
        self.fail_writes: dict = {}
        self.fail_reads: dict = {}

    def read(self, keys, on_done, owner=None, **kwargs):
        super().read(keys, on_done, owner=owner)
        on_done([f'{key}@{len(self.writes)}' for key in keys if key not in self.fail_reads], dict(self.fail_reads))
        return 1

    def write(self, positions, on_done, mode='abs', owner=None, **kwargs):
        super().write(positions, on_done, owner=owner)
        on_done(positions, dict(self.fail_writes))
        return 2


@pytest.fixture
def answering():
    return AnsweringManager()


class TestInWorker:
    def test_a_result_computed_in_a_worker_is_delivered_in_the_gui_thread(self, manager, stops, qtbot):
        run = started(manager, stops)
        threads, results = [], []
        pending = run.in_worker(lambda: threads.append(threading.current_thread()) or 42)
        pending.on_done(lambda value: results.append((value, threading.current_thread())))
        qtbot.waitUntil(lambda: bool(results), timeout=3000)
        assert results == [(42, threading.main_thread())]
        assert threads[0] is not threading.main_thread()

    def test_an_exception_in_the_worker_rejects_the_result(self, manager, stops, qtbot):
        run = started(manager, stops)
        failures = []
        run.in_worker(lambda: 1 / 0).on_done(lambda value: None, failures.append)
        qtbot.waitUntil(lambda: bool(failures), timeout=3000)
        assert 'division by zero' in failures[0]

    def test_then_chains_on_the_gui_thread_and_flattens_a_pending(self, manager, stops, qtbot):
        run = started(manager, stops)
        results = []
        run.in_worker(lambda: 2).then(lambda value: run.in_worker(lambda: value * 10)).then(
            lambda value: value + 1).on_done(results.append)
        qtbot.waitUntil(lambda: bool(results), timeout=3000)
        assert results == [21]

    def test_a_settled_pending_calls_back_at_once(self):
        results = []
        Pending.resolved(3).on_done(results.append)
        assert results == [3]


class Climb:
    """Step hooks: moves to 0, 1, 2... reading 'pm' each time, done after *n* steps"""

    def __init__(self, n=3, run=None, in_worker=False, fail_at=None):
        self.n = n
        self.run = run
        self.in_worker = in_worker
        self.fail_at = fail_at
        self.readings = []

    def first(self):
        return self._value(0)

    def next(self, readings):
        self.readings.append(list(readings))
        if len(self.readings) == self.fail_at:
            raise ValueError('the model choked')
        if len(self.readings) >= self.n:
            return None
        return self._value(len(self.readings))

    def _value(self, value):
        return self.run.in_worker(lambda: value) if self.in_worker else value


def stepping(manager, stops, hooks, detectors=('pm',)) -> StepRun:
    run = started(manager, stops, detectors=detectors)
    hooks.run = run
    steps = StepRun(run, list(detectors), hooks.first, hooks.next)
    return steps


class TestStepRun:
    def test_it_writes_reads_and_steps_until_next_says_done(self, answering, stops, qtbot):
        hooks = Climb(n=3)
        steps = stepping(answering, stops, hooks)
        with qtbot.waitSignal(steps.finished, timeout=3000):
            steps.start()
        assert [positions for positions, _ in answering.writes] == [0, 1, 2]
        assert {owner for _, owner in answering.writes + answering.reads} == {'Scan'}
        assert hooks.readings == [['pm@1'], ['pm@2'], ['pm@3']]
        assert steps.run.running  # done stepping: the extension ends the run (a last move first, maybe)

    def test_hooks_computing_in_a_worker_are_awaited(self, answering, stops, qtbot):
        hooks = Climb(n=3, in_worker=True)
        steps = stepping(answering, stops, hooks)
        with qtbot.waitSignal(steps.finished, timeout=3000):
            steps.start()
        assert [positions for positions, _ in answering.writes] == [0, 1, 2]

    def test_a_failed_write_stops_the_run(self, answering, stops, qtbot):
        answering.fail_writes = {'x': 'out of range'}
        steps = stepping(answering, stops, Climb())
        steps.start()
        qtbot.waitUntil(lambda: bool(stops), timeout=3000)
        assert stops == ["could not move {'x': 'out of range'}"]
        assert answering.reads == []

    def test_a_missing_reading_stops_the_run(self, answering, stops, qtbot):
        answering.fail_reads = {'pm': 'no answer'}
        hooks = Climb()
        steps = stepping(answering, stops, hooks)
        steps.start()
        qtbot.waitUntil(lambda: bool(stops), timeout=3000)
        assert stops == ["no data from {'pm': 'no answer'}"]
        assert hooks.readings == []

    def test_a_hook_raising_stops_the_run(self, answering, stops, qtbot):
        steps = stepping(answering, stops, Climb(fail_at=2))
        steps.start()
        qtbot.waitUntil(lambda: bool(stops), timeout=3000)
        assert stops == ['the model choked']

    def test_a_pause_finishes_the_step_in_progress_then_holds(self, answering, stops, qtbot):
        hooks = Climb(n=5, in_worker=True)
        steps = stepping(answering, stops, hooks)
        steps.start()
        steps.pause()
        qtbot.wait(200)
        assert [positions for positions, _ in answering.writes] == []  # the first positions are held
        assert steps.paused and steps.run.running  # the claim is kept
        with qtbot.waitSignal(steps.finished, timeout=3000):
            steps.resume()
        assert [positions for positions, _ in answering.writes] == [0, 1, 2, 3, 4]

    def test_a_stopped_run_steps_no_more(self, answering, stops, qtbot):
        hooks = Climb(n=50, in_worker=True)
        steps = stepping(answering, stops, hooks)
        steps.start()
        qtbot.waitUntil(lambda: len(answering.writes) >= 2, timeout=3000)
        answering.take_over(['x'], 'user')
        written = len(answering.writes)
        qtbot.wait(200)
        assert len(answering.writes) == written
        assert stops == ['x taken over by user']

    def test_a_stopped_driver_steps_no_more_and_leaves_the_run(self, answering, stops, qtbot):
        hooks = Climb(n=50, in_worker=True)
        steps = stepping(answering, stops, hooks)
        steps.start()
        qtbot.waitUntil(lambda: len(answering.writes) >= 2, timeout=3000)
        steps.stop()
        written = len(answering.writes)
        qtbot.wait(200)
        assert len(answering.writes) == written
        assert steps.run.running and stops == []


# ── The Feedback driver ──────────────────────────────────────────────────────

from pymodaq.utils.managers.modules.modules_manager import NO_ANSWER
from pymodaq.utils.managers.modules.runs import FeedbackRun
from pymodaq.control_modules.devices.data_device import SUPERSEDED


class HoldingManager(AnsweringManager):
    """Keeps the read callbacks of *held* keys, to answer them later"""

    def __init__(self):
        super().__init__()
        self.held: list = []
        self.holding = False

    def read(self, keys, on_done, owner=None, **kwargs):
        if self.holding:
            FakeManager.read(self, keys, on_done, owner=owner)
            self.held.append((keys, on_done))
            return 1
        return super().read(keys, on_done, owner=owner)


class Follow:
    """Feedback hook: writes the number of readings so far"""

    def __init__(self):
        self.readings = []

    def next(self, readings):
        self.readings.append(list(readings))
        return len(self.readings)


def feeding(manager, stops, hook, period_s=0.02, read_first=()) -> FeedbackRun:
    run = started(manager, stops, detectors=('pm',))
    return FeedbackRun(run, ['pm'], period_s, hook.next, read_first=read_first)


class TestFeedbackRun:
    def test_each_tick_reads_then_writes_without_waiting(self, answering, stops, qtbot):
        hook = Follow()
        loop = feeding(answering, stops, hook)
        loop.start()
        qtbot.waitUntil(lambda: len(answering.writes) >= 3, timeout=3000)
        loop.stop()
        assert [positions for positions, _ in answering.writes][:3] == [1, 2, 3]
        assert {owner for _, owner in answering.writes + answering.reads} == {'Scan'}

    def test_it_reads_the_read_first_keys_before_the_first_tick(self, answering, stops, qtbot):
        loop = feeding(answering, stops, Follow(), read_first=['x'])
        loop.start()
        qtbot.waitUntil(lambda: len(answering.reads) >= 2, timeout=3000)
        loop.stop()
        assert answering.reads[0] == (['x'], 'Scan')

    def test_a_missing_read_first_position_stops_the_run(self, answering, stops, qtbot):
        answering.fail_reads = {'x': 'not open'}
        loop = feeding(answering, stops, Follow(), read_first=['x'])
        loop.start()
        qtbot.waitUntil(lambda: bool(stops), timeout=3000)
        assert stops == ["no position from {'x': 'not open'}"]

    def test_a_tick_whose_previous_read_has_not_answered_is_skipped_and_counted(self, stops, qtbot):
        manager = HoldingManager()
        manager.holding = True
        loop = feeding(manager, stops, Follow())
        loop.start()
        qtbot.waitUntil(lambda: loop.skipped >= 3, timeout=3000)
        assert len(manager.held) == 1  # never queued
        loop.stop()

    def test_a_pause_keeps_reading_and_writes_nothing(self, answering, stops, qtbot):
        hook = Follow()
        loop = feeding(answering, stops, hook)
        loop.pause()
        loop.start()
        qtbot.waitUntil(lambda: len(hook.readings) >= 3, timeout=3000)
        assert answering.writes == [] and steps_running(loop)
        loop.resume()
        qtbot.waitUntil(lambda: len(answering.writes) >= 1, timeout=3000)
        loop.stop()

    def test_a_missing_reading_stops_the_run(self, answering, stops, qtbot):
        answering.fail_reads = {'pm': 'unplugged'}
        loop = feeding(answering, stops, Follow())
        loop.start()
        qtbot.waitUntil(lambda: bool(stops), timeout=3000)
        assert stops == ["no data from {'pm': 'unplugged'}"]

    def test_a_refused_write_stops_the_run(self, answering, stops, qtbot):
        answering.fail_writes = {'x': 'driven by Ramping'}
        loop = feeding(answering, stops, Follow())
        loop.start()
        qtbot.waitUntil(lambda: bool(stops), timeout=3000)
        assert stops == ["could not move {'x': 'driven by Ramping'}"]

    @pytest.mark.parametrize('why', [NO_ANSWER, SUPERSEDED])
    def test_a_late_or_superseded_write_is_only_logged(self, answering, stops, qtbot, why):
        answering.fail_writes = {'x': why}
        loop = feeding(answering, stops, Follow())
        loop.start()
        qtbot.waitUntil(lambda: len(answering.writes) >= 3, timeout=3000)
        loop.stop()
        assert stops == []

    def test_a_stopped_run_stops_the_ticks(self, answering, stops, qtbot):
        loop = feeding(answering, stops, Follow())
        loop.start()
        qtbot.waitUntil(lambda: len(answering.writes) >= 2, timeout=3000)
        answering.take_over(['x'], 'user')
        reads = len(answering.reads)
        qtbot.wait(150)
        assert len(answering.reads) == reads

    def test_stop_leaves_the_run(self, answering, stops, qtbot):
        loop = feeding(answering, stops, Follow())
        loop.start()
        qtbot.waitUntil(lambda: len(answering.writes) >= 2, timeout=3000)
        loop.stop()
        reads = len(answering.reads)
        qtbot.wait(150)
        assert len(answering.reads) == reads and loop.run.running


def steps_running(loop: FeedbackRun) -> bool:
    return loop.run.running and loop.active


# ── The Reactive driver and one-shots ────────────────────────────────────────

from pymodaq.utils.managers.modules.runs import ReactiveRun, read_once, write_once


class ListenedManager(AnsweringManager):
    """Its listeners get what :meth:`publish` sends"""

    def __init__(self):
        super().__init__()
        self.listeners: dict[str, list] = {}

    def listen(self, key, callback, whole=False):
        self.listeners.setdefault(key, []).append(callback)
        return lambda: self.listeners[key].remove(callback)

    def publish(self, key, data):
        for callback in list(self.listeners.get(key, [])):
            callback(data)


@pytest.fixture
def listened():
    return ListenedManager()


class TestReactiveRun:
    def test_together_it_reacts_once_every_key_has_a_new_reading(self, listened):
        rounds = []
        reactive = ReactiveRun(listened, ['cam', 'pm'], lambda readings: rounds.append(dict(readings)))
        reactive.start()
        listened.publish('cam', 'c1')
        listened.publish('cam', 'c2')  # the latest one counts
        assert rounds == []
        listened.publish('pm', 'p1')
        assert rounds == [{'cam': 'c2', 'pm': 'p1'}]
        listened.publish('pm', 'p2')
        assert len(rounds) == 1

    def test_one_by_one_it_reacts_to_each_reading(self, listened):
        seen = []
        reactive = ReactiveRun(listened, ['cam', 'pm'], lambda readings: seen.append(dict(readings)), together=False)
        reactive.start()
        listened.publish('cam', 'c1')
        listened.publish('pm', 'p1')
        assert seen == [{'cam': 'c1'}, {'pm': 'p1'}]

    def test_it_claims_nothing_and_stop_stops_listening(self, listened):
        rounds = []
        reactive = ReactiveRun(listened, ['cam'], rounds.append)
        reactive.start()
        assert listened.owners == {}
        reactive.stop()
        listened.publish('cam', 'c1')
        assert rounds == [] and listened.listeners == {'cam': []}

    def test_a_pause_drops_the_readings_and_the_round_in_progress(self, listened):
        rounds = []
        reactive = ReactiveRun(listened, ['cam', 'pm'], rounds.append)
        reactive.start()
        listened.publish('cam', 'c1')
        reactive.pause()
        listened.publish('pm', 'p1')
        reactive.resume()
        listened.publish('pm', 'p2')
        assert rounds == []
        listened.publish('cam', 'c2')
        assert rounds == [{'cam': 'c2', 'pm': 'p2'}]

    def test_with_a_run_what_it_returns_is_written_as_the_runs_owner(self, listened, stops):
        run = started(listened, stops, owner='Interlock')
        reactive = ReactiveRun(listened, ['pm'], lambda readings: 'safe position', run=run)
        reactive.start()
        listened.publish('pm', 'too hot')
        assert listened.writes == [('safe position', 'Interlock')]

    def test_without_a_run_it_cannot_write(self, listened):
        reactive = ReactiveRun(listened, ['pm'], lambda readings: 'a position')
        reactive.start()
        with pytest.raises(RuntimeError):
            listened.publish('pm', 'p1')

    def test_a_refused_write_stops_the_run_and_the_listening(self, listened, stops):
        listened.fail_writes = {'x': 'driven by user'}
        run = started(listened, stops, owner='Interlock')
        reactive = ReactiveRun(listened, ['pm'], lambda readings: 'safe position', run=run)
        reactive.start()
        listened.publish('pm', 'too hot')
        assert stops == ["could not move {'x': 'driven by user'}"]
        listened.publish('pm', 'still hot')
        assert len(listened.writes) == 1

    def test_its_run_stopping_stops_the_listening(self, listened, stops):
        run = started(listened, stops, owner='Interlock')
        reactive = ReactiveRun(listened, ['pm'], lambda readings: None, run=run)
        reactive.start()
        run.stop()
        assert listened.listeners == {'pm': []}


class TestOneShots:
    def test_a_read_once_reads_as_its_owner_claiming_nothing(self, answering):
        answers = []
        read_once(answering, 'DataMixer', ['pm'], lambda data, missing: answers.append((data, missing)))
        assert answering.reads == [(['pm'], 'DataMixer')] and answering.claims == []
        assert answers == [(['pm@0'], {})]

    def test_a_claimed_write_once_holds_its_keys_until_answered(self, answering):
        seen = []

        def done(positions, failed):
            seen.append(dict(answering.owners))
        write_once(answering, 'State', 'positions', done, claim=['x'])
        assert seen == [{'x': 'State'}]  # held while it moved
        assert answering.owners == {}  # released once answered

    def test_a_refused_claim_raises_and_moves_nothing(self, answering):
        answering.owners['x'] = 'PID'
        with pytest.raises(RunRefused):
            write_once(answering, 'State', 'positions', lambda *_: None, claim=['x'])
        assert answering.writes == []
