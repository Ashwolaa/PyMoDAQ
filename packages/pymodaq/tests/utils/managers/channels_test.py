"""The ModulesManager's channels: read, write, claim and listen by key, a device and legacy modules alike

The device is conftest.py's ``device`` (a Controller titled 'stage'); the legacy modules are fakes answering through
the signals a DAQ_Move / DAQ_Viewer uses, later (queued), as the real ones do.
"""
from __future__ import annotations

import logging

import numpy as np
import pytest
from qtpy.QtCore import QObject, QTimer, Signal

from pymodaq_utils.utils import ThreadCommand
from pymodaq_data.data import DataRaw

from pymodaq.control_modules.devices.controller import OwnershipError
from pymodaq.control_modules.thread_commands import ControlToHardwareMove, ControlToHardwareViewer
from pymodaq.utils.data import DataActuator, DataToExport
from pymodaq.utils.managers.modules.channel_hub import ChannelHub
from pymodaq.utils.managers.modules.modules_manager import ModulesManager
from pymodaq.utils.managers.modules.quantity_modules import QuantityActuator, quantity_modules


class FakeMove(QObject):
    """A DAQ_Move: moves on MOVE_ABS / MOVE_REL, answering with move_done_signal (or move_failed_signal)"""
    move_done_signal = Signal(DataActuator)
    move_failed_signal = Signal(str, str)
    current_value_signal = Signal(DataActuator)
    command_hardware = Signal(ThreadCommand)

    def __init__(self, title: str):
        super().__init__()
        self.title = title
        self.value = 0.
        self.fail = None  # a message: the next move fails with it
        self.answer = True  # False: the next move never answers
        self.command_hardware.connect(self._on_command)

    @property
    def current_value(self) -> DataActuator:
        return DataActuator(self.title, data=self.value, origin=self.title)

    def _on_command(self, command: ThreadCommand):
        target = command.attribute[0].value()
        self.value = target if command.command == ControlToHardwareMove.MOVE_ABS else self.value + target
        if self.answer:
            QTimer.singleShot(0, self._answer)

    def _answer(self):
        if self.fail:
            self.move_failed_signal.emit(self.title, self.fail)
        else:
            self.current_value_signal.emit(self.current_value)
            self.move_done_signal.emit(self.current_value)


class FakeViewer(QObject):
    """A DAQ_Viewer with two data: answers a SINGLE grab with grab_done_signal, counting grabs and their Naverage"""
    grab_done_signal = Signal(DataToExport)
    command_hardware = Signal(ThreadCommand)

    def __init__(self, title: str):
        super().__init__()
        self.title = title
        self.Naverage = 4
        self.grabs = []
        self.answer = True
        self.command_hardware.connect(self._on_command)

    def _on_command(self, command: ThreadCommand):
        if command.command == ControlToHardwareViewer.SINGLE:
            self.grabs.append(command.attribute['Naverage'])
            if self.answer:
                QTimer.singleShot(0, self._answer)

    def _answer(self):
        self.grab_done_signal.emit(DataToExport(self.title, data=[
            DataRaw('ch1', data=[np.array([1.])], origin=self.title),
            DataRaw('ch2', data=[np.array([2.])], origin=self.title)]))


@pytest.fixture
def move():
    return FakeMove('delay')


@pytest.fixture
def viewer():
    return FakeViewer('camera')


@pytest.fixture
def hub():
    return ChannelHub()  # each test its own


@pytest.fixture
def modules(device):
    modules = quantity_modules(device, 'stage')
    yield modules
    for module in modules:
        module.dispose()


def make_manager(modules, move, viewer, hub) -> ModulesManager:
    return ModulesManager(actuators=[move] + [m for m in modules if isinstance(m, QuantityActuator)],
                          detectors=[viewer] + [m for m in modules if not isinstance(m, QuantityActuator)], hub=hub)


@pytest.fixture
def manager(modules, move, viewer, hub):
    return make_manager(modules, move, viewer, hub)


class Answer:
    """Records the one answer of a request"""

    def __init__(self):
        self.calls = []

    def __call__(self, data, failed):
        self.calls.append((data, failed))

    @property
    def done(self) -> bool:
        return bool(self.calls)


# ── Reading ──────────────────────────────────────────────────────────────────


def test_a_read_asks_each_source_once(manager, viewer, device_reads, qtbot):
    answer = Answer()
    manager.read(['stage/power', 'stage/temperature', 'camera'], answer)
    qtbot.waitUntil(lambda: answer.done, timeout=3000)
    [(data, missing)] = answer.calls
    assert missing == {}
    assert sorted(dwa.get_full_name() for dwa in data) == ['camera/ch1', 'camera/ch2', 'stage/power',
                                                           'stage/temperature']
    assert device_reads == [['power', 'temperature']]  # one plugin read for the device's two channels
    assert viewer.grabs == [4]  # one grab, with the module's own Naverage


def test_where_an_actuator_is_is_read_from_its_readback(manager):
    assert manager.position_keys(['stage/x', 'stage/mode', 'delay']) == ['stage/x_readback', 'stage/mode', 'delay']


def test_an_empty_read_reads_nothing(manager, viewer, device_reads, qtbot):
    answer = Answer()
    manager.read([], answer)
    [(data, missing)] = answer.calls  # answered at once
    assert len(data) == 0 and missing == {}
    assert viewer.grabs == [] and device_reads == []


def test_what_does_not_answer_is_missing(manager, viewer, qtbot):
    viewer.answer = False
    answer = Answer()
    manager.read(['stage/power', 'camera', 'nope'], answer, timeout_s=0.3)
    qtbot.waitUntil(lambda: answer.done, timeout=3000)
    [(data, missing)] = answer.calls
    assert [dwa.get_full_name() for dwa in data] == ['stage/power']
    assert missing == {'camera': 'no answer in time', 'nope': 'unknown channel'}


def test_a_late_grab_completes_nothing_it_was_not_asked_for(manager, viewer, qtbot):
    viewer.answer = False
    first = Answer()
    manager.read(['camera'], first, timeout_s=0.1)
    qtbot.waitUntil(lambda: first.done, timeout=3000)
    viewer._answer()  # the grab of the first request, too late
    second = Answer()
    viewer.answer = True
    manager.read(['camera'], second)
    qtbot.waitUntil(lambda: second.done, timeout=3000)
    assert len(first.calls) == 1 and len(second.calls) == 1  # each completed exactly once


# ── Writing ──────────────────────────────────────────────────────────────────


def test_a_write_is_done_when_every_control_is(manager, move, qtbot):
    answer = Answer()
    manager.write(DataToExport('moves', data=[DataActuator('stage/x', data=4.), DataActuator('delay', data=1.5)]),
                  answer)
    qtbot.waitUntil(lambda: answer.done, timeout=3000)
    [(positions, failed)] = answer.calls
    assert failed == {}
    assert positions.get_data_from_full_name('stage/x').value() == pytest.approx(4.)
    assert positions.get_data_from_full_name('delay/delay').value() == 1.5  # a DAQ_Move's: name = origin = title


def test_a_relative_write(manager, move, qtbot):
    for mode, value, expected in (('abs', 2., 2.), ('rel', 0.5, 2.5)):
        answer = Answer()
        manager.write(DataToExport('moves', data=[DataActuator('stage/x', data=value),
                                                  DataActuator('delay', data=value)]), answer, mode=mode)
        qtbot.waitUntil(lambda: answer.done, timeout=3000)
        [(positions, _failed)] = answer.calls
        assert positions.get_data_from_full_name('stage/x').value() == pytest.approx(expected)
        assert move.value == expected


def test_failed_writes_are_reported_with_the_others_done(manager, move, device, qtbot):
    move.fail = 'stalled'
    answer = Answer()
    with device.claim(['x'], 'Ramping'):
        manager.write(DataToExport('moves', data=[DataActuator('stage/x', data=4.), DataActuator('delay', data=1.),
                                                  DataActuator('nope', data=0.)]), answer)
    qtbot.waitUntil(lambda: answer.done, timeout=3000)
    [(positions, failed)] = answer.calls
    assert len(positions) == 0
    assert set(failed) == {'stage/x', 'delay', 'nope'}
    assert 'Ramping' in failed['stage/x'] and failed['delay'] == 'stalled'


def test_a_legacy_move_is_done_on_move_done_only(manager, move, qtbot):
    answer = Answer()
    manager.write(DataToExport('moves', data=[DataActuator('delay', data=2.)]), answer, timeout_s=0.3)
    move.current_value_signal.emit(move.current_value)  # moving: not done
    assert not answer.done
    qtbot.waitUntil(lambda: answer.done, timeout=3000)
    assert answer.calls[0][1] == {}


# ── Claims and listening ─────────────────────────────────────────────────────


def test_a_claim_is_enforced_for_a_device_and_warned_for_a_legacy_module(manager, caplog):
    with manager.claim(['stage/x', 'delay'], 'Scan') as claim:
        assert sorted(claim.keys) == ['delay', 'stage/x']
        assert manager.owner_of('stage/x') == 'Scan' and manager.owner_of('delay') == 'Scan'
        with pytest.raises(OwnershipError, match='Scan'):
            manager.claim(['stage/x'], 'Ramping')
        with caplog.at_level(logging.WARNING):
            manager.claim(['delay'], 'Ramping').release()
        assert 'driven by Scan' in caplog.text
    assert manager.owner_of('stage/x') is None and manager.owner_of('delay') is None


def test_a_claim_is_all_or_nothing_and_released_on_errors(manager, device):
    device.claim(['power'], 'Logger')
    with pytest.raises(OwnershipError):
        manager.claim(['stage/x', 'stage/power'], 'Scan')
    assert manager.owner_of('stage/x') is None  # nothing kept of a refused claim
    with pytest.raises(RuntimeError, match='boom'):
        with manager.claim(['stage/x'], 'Scan'):
            raise RuntimeError('boom')
    assert manager.owner_of('stage/x') is None


def test_a_forced_takeover_tells_the_previous_owner(manager, qtbot):
    manager.claim(['stage/x'], 'Ramping')
    with qtbot.waitSignal(manager.ownership_lost, timeout=1000) as lost:
        manager.claim(['stage/x'], 'Scan', force=True)
    assert lost.args == [['stage/x'], 'Ramping', 'Scan']
    assert manager.owner_of('stage/x') == 'Scan'


def test_listening_is_passive(manager, viewer, qtbot):
    heard = []
    stop = manager.listen('stage/power', heard.append)
    stop_camera = manager.listen('camera', heard.append)
    answer = Answer()
    manager.read(['stage/power', 'camera'], answer)
    qtbot.waitUntil(lambda: answer.done and len(heard) == 3, timeout=3000)
    assert sorted(dwa.get_full_name() for dwa in heard) == ['camera/ch1', 'camera/ch2', 'stage/power']
    stop()
    stop_camera()
    viewer._answer()
    assert len(heard) == 3


def test_forgetting_a_module_drops_its_source(manager, move, hub):
    move.answer = False
    answer = Answer()
    manager.write(DataToExport('moves', data=[DataActuator('delay', data=1.)]), answer)
    hub.forget(move)  # the Dashboard does, when it removes the module
    assert answer.calls[0][1] == {'delay': 'the module was removed'}  # its source let go of it, failing its move
    manager.remove_modules([move])
    with pytest.raises(KeyError):
        manager.source_of('delay')


# ── Sharing: the hub ─────────────────────────────────────────────────────────


def test_a_channel_driven_by_someone_else_is_read_passively(manager, device, device_reads, qtbot):
    device.claim(['power'], 'PID')
    answer = Answer()
    manager.read(['stage/power'], answer, owner='DAQ_Scan')
    qtbot.wait(50)
    assert device_reads == [] and not answer.done  # nothing triggered: it waits for the PID's next reading
    device.read_step(['power'], owner='PID')  # the PID's iteration
    qtbot.waitUntil(lambda: answer.done, timeout=3000)
    [(data, missing)] = answer.calls
    assert missing == {} and data.get_data_from_full_name('stage/power').value() == 2.5
    assert device_reads == [['power']]  # the PID's read only


def test_a_passive_read_of_a_legacy_detector(manager, viewer, qtbot):
    manager.hub.source(viewer, actuator=False).claim(['camera'], 'PID')
    answer = Answer()
    manager.read(['camera'], answer, owner='DAQ_Scan')
    viewer._answer()  # the PID's grab
    assert answer.done and viewer.grabs == []  # never triggered by the read


def test_a_passive_read_that_gets_nothing_is_missing(manager, device, qtbot):
    device.claim(['power'], 'PID')
    answer = Answer()
    manager.read(['stage/power'], answer, owner='DAQ_Scan', timeout_s=0.2)
    qtbot.waitUntil(lambda: answer.done, timeout=3000)
    assert answer.calls[0][1] == {'stage/power': 'no answer in time'}
    device.read_step(['power'], owner='PID')
    qtbot.wait(100)
    assert len(answer.calls) == 1  # the cancelled wait completes nothing


def test_latest_answers_at_once(manager, qtbot):
    first = Answer()
    manager.read(['stage/power'], first)
    qtbot.waitUntil(lambda: first.done, timeout=3000)
    latest = Answer()
    manager.read(['stage/power', 'stage/temperature'], latest, policy='latest')
    [(data, missing)] = latest.calls  # at once
    assert [dwa.get_full_name() for dwa in data] == ['stage/power']
    assert missing == {'stage/temperature': 'no reading yet'}


def test_managers_share_their_sources_and_readings(modules, move, viewer, hub, qtbot):
    scan, pid = make_manager(modules, move, viewer, hub), make_manager(modules, move, viewer, hub)
    assert scan.source_of('stage/power')[0] is pid.source_of('stage/power')[0]
    heard = []
    scan.listen('stage/power', heard.append)
    answer = Answer()
    pid.read(['stage/power'], answer)  # read by one: heard by the other
    qtbot.waitUntil(lambda: len(heard) == 1, timeout=3000)
    assert hub.latest('stage/power').counter == 1


# ── Discrete quantities: by index ────────────────────────────────────────────


def test_a_discrete_control_is_written_by_index_and_read_as_one(manager, device_writes, qtbot):
    answer = Answer()
    manager.write(DataToExport('moves', data=[DataActuator('stage/mode', data=1)]), answer)
    qtbot.waitUntil(lambda: answer.done, timeout=3000)
    [(positions, failed)] = answer.calls
    assert failed == {} and device_writes == [('mode', 'fast')]
    position = positions.get_data_from_full_name('stage/mode')
    assert position.value() == 1 and position.discrete_values == ['slow', 'fast', 'turbo']

    relative = Answer()
    manager.write(DataToExport('moves', data=[DataActuator('stage/mode', data=1)]), relative, mode='rel')
    qtbot.waitUntil(lambda: relative.done, timeout=3000)
    assert device_writes[-1] == ('mode', 'turbo')

    read = Answer()
    manager.read(['stage/mode'], read)
    qtbot.waitUntil(lambda: read.done, timeout=3000)
    [(data, missing)] = read.calls
    reading = data.get_data_from_full_name('stage/mode')
    assert missing == {} and reading.value() == 2 and reading.discrete_values == ['slow', 'fast', 'turbo']


def test_an_index_outside_the_values_fails(manager, device_writes, qtbot):
    answer = Answer()
    manager.write(DataToExport('moves', data=[DataActuator('stage/mode', data=5)]), answer)
    [(_positions, failed)] = answer.calls  # at once
    assert 'no value at index 5' in failed['stage/mode'] and device_writes == []

