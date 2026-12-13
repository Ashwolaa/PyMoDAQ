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
