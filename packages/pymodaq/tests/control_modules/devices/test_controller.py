"""Tests for Controller: the GUI-side handle to a device, over a real device thread."""
from __future__ import annotations

import threading
import time

import numpy as np
import pytest

from pymodaq.control_modules.devices import controller as controller_module
from pymodaq.control_modules.devices.capabilities import Action, Capabilities, control, measurement
from pymodaq.control_modules.devices.controller import Controller, OutOfBounds, controller_class
from pymodaq.control_modules.devices.device_registry import DeviceKey, DeviceRegistry
from pymodaq.control_modules.devices.device import Device


class _Reading:
    def __init__(self, names):
        self._arrays = {name: np.arange(4.0) + 1 for name in names}

    def get_data_from_name(self, name):
        return self._arrays[name]


class Spectrometer(Device):
    params: list = []
    spectrum = measurement(units='counts', shape=(4,))
    exposure = control(units='ms', lo=1, hi=1000, epsilon=0.1)

    def __init__(self):
        self.written = []

    def open(self, settings):
        pass

    def close(self):
        pass

    def read(self, names=None, fresh=True):
        return _Reading(names)

    def write(self, name, value):
        self.written.append((name, value))


@pytest.fixture
def registry():
    registry = DeviceRegistry()
    yield registry
    registry.close_all()


def attach(registry, hardware_class=Spectrometer, controller_id=0):
    key = DeviceKey(hardware_class=hardware_class, controller_id=controller_id)
    return key, registry.attach(key, hardware_class)


class TestGeneratedProperties:

    def test_one_property_per_declared_quantity(self):
        cls = controller_class(Spectrometer)
        assert issubclass(cls, Controller)
        assert isinstance(getattr(cls, 'spectrum'), property)
        assert isinstance(getattr(cls, 'exposure'), property)

    def test_measurement_property_has_no_setter(self):
        assert controller_class(Spectrometer).spectrum.fset is None

    def test_control_property_has_a_setter(self):
        assert controller_class(Spectrometer).exposure.fset is not None


class TestDeviceState:

    def test_connected_follows_the_device_status(self, registry, qtbot):
        key, ctrl = attach(registry)
        assert ctrl.connected is False
        ctrl.thread.ini_hardware()
        assert ctrl.connected is True
        ctrl.thread.close_hardware()
        assert ctrl.connected is False

    def test_controller_is_created_before_the_device_is_initialised(self, registry):
        key, ctrl = attach(registry)
        assert isinstance(ctrl, Controller)
        assert ctrl.capabilities.controls[0].name == 'exposure'


class Serial(Device):
    """Opens on the port its settings hold"""
    params = [{'title': 'Port:', 'name': 'port', 'type': 'str', 'value': 'COM1'},
              {'title': 'Gain:', 'name': 'gain', 'type': 'int', 'value': 1}]
    signal = measurement(units='V')
    opened_with: list = []

    def open(self, settings):
        Serial.opened_with.append((settings['port'], settings['gain']))

    def close(self):
        pass

    def read(self, names=None, fresh=True):
        return None


class TestOpen:
    """Opening starts from the settings as they are in the GUI, not as they were when the device was attached"""

    @pytest.fixture(autouse=True)
    def forget_openings(self):
        Serial.opened_with = []

    def test_a_setting_changed_while_closed_is_used_at_opening(self, registry, qtbot):
        key, ctrl = attach(registry, Serial)
        ctrl.settings.child('port').setValue('COM3')
        ctrl.open_device()
        qtbot.waitUntil(lambda: ctrl.connected, timeout=2000)
        assert Serial.opened_with == [('COM3', 1)]

    def test_settings_tuned_while_open_are_kept_at_the_next_opening(self, registry, qtbot):
        key, ctrl = attach(registry, Serial)
        ctrl.open_device()
        qtbot.waitUntil(lambda: ctrl.connected, timeout=2000)
        ctrl.settings.child('gain').setValue(5)
        ctrl.close_device()
        qtbot.waitUntil(lambda: not ctrl.connected, timeout=2000)
        ctrl.open_device()
        qtbot.waitUntil(lambda: ctrl.connected, timeout=2000)
        assert Serial.opened_with == [('COM1', 1), ('COM1', 5)]

    def test_everyone_is_told_before_it_closes(self, registry):
        key, ctrl = attach(registry)
        ctrl.thread.ini_hardware()
        told = []
        ctrl.about_to_close.connect(lambda: told.append(ctrl.connected))
        ctrl.close_device()
        assert told == [True]

    def test_an_opening_that_failed_is_remembered_until_the_next(self, registry, qtbot, monkeypatch):
        def unplugged(self, settings):
            raise ConnectionError('unplugged')

        key, ctrl = attach(registry, Serial)
        assert not ctrl.open_failed
        at_status = []
        ctrl.device_status.connect(lambda *_: at_status.append(ctrl.open_failed))
        with monkeypatch.context() as patch:
            patch.setattr(Serial, 'open', unplugged)
            ctrl.open_device()
            qtbot.waitUntil(lambda: ctrl.open_failed, timeout=2000)
        ctrl.open_device()
        qtbot.waitUntil(lambda: ctrl.connected, timeout=2000)
        ctrl.close_device()
        qtbot.waitUntil(lambda: not ctrl.connected, timeout=2000)
        assert at_status == [True, False, False]  # known when the status comes; a closing is no failure


class TestWrite:

    def test_setting_a_control_writes_it_on_the_device(self, registry, qtbot):
        key, ctrl = attach(registry)
        ctrl.thread.ini_hardware()
        plugin = ctrl.thread._plugin
        ctrl.exposure = 20.0
        qtbot.waitUntil(lambda: plugin.written == [('exposure', 20.0)], timeout=2000)

    def test_a_successful_write_emits_written(self, registry, qtbot):
        key, ctrl = attach(registry)
        ctrl.thread.ini_hardware()
        with qtbot.waitSignal(ctrl.written, timeout=2000) as blocker:
            ctrl.exposure = 20.0
        assert blocker.args == ['exposure', 20.0]

    def test_the_getter_reflects_a_confirmed_write_without_a_separate_read(self, registry, qtbot):
        """The getter returns the latest value received, and a confirmed write is one: it doesn't
        wait for a later poll or one-shot read to land."""
        key, ctrl = attach(registry)
        ctrl.thread.ini_hardware()
        with qtbot.waitSignal(ctrl.written, timeout=2000):
            ctrl.exposure = 20.0
        assert ctrl.exposure == 20.0

    def test_writing_while_closed_raises_immediately(self, registry):
        """Every other access path (poll/read/read_blocking/run_action) raises right away via
        _require_open when the device isn't open, and so does the property setter, instead of
        queueing a write doomed to time out."""
        key, ctrl = attach(registry)
        with pytest.raises(RuntimeError, match='not open'):
            ctrl.exposure = 20.0


class TestWriteTimeout:
    """written/write_failed never reaching this Controller at all must not leave a write
    outstanding forever - for a script driving it directly, same as for any GUI built on it."""

    def test_a_write_with_no_response_times_out(self, registry, qtbot, monkeypatch):
        monkeypatch.setattr(controller_module, 'WRITE_TIMEOUT_S', 0.05)
        key, ctrl = attach(registry)
        ctrl.thread.ini_hardware()
        # Simulate the answer never reaching this Controller at all - not the device refusing,
        # which write_failed already covers without any of this. Disconnects Controller's own
        # outgoing signal, not one owned by the hardware-thread object - thread-safe either way.
        ctrl.write_requested.disconnect(ctrl.thread.request_write)
        with qtbot.waitSignal(ctrl.write_failed, timeout=2000) as blocker:
            ctrl.exposure = 20.0
        name, message = blocker.args
        assert name == 'exposure'
        assert 'no response' in message

    def test_a_timely_response_cancels_the_write_timeout(self, registry, qtbot, monkeypatch):
        monkeypatch.setattr(controller_module, 'WRITE_TIMEOUT_S', 0.05)
        key, ctrl = attach(registry)
        ctrl.thread.ini_hardware()
        failures = []
        ctrl.write_failed.connect(lambda name, message: failures.append((name, message)))
        with qtbot.waitSignal(ctrl.written, timeout=2000):
            ctrl.exposure = 20.0
        qtbot.wait(150)  # well past the patched timeout - the already-cancelled timer must not fire late
        assert failures == []

    def test_a_successful_stop_cancels_the_write_timeout(self, registry, qtbot, monkeypatch):
        monkeypatch.setattr(controller_module, 'WRITE_TIMEOUT_S', 0.05)
        key, ctrl = attach(registry, hardware_class=Stoppable, controller_id=29)
        ctrl.thread.ini_hardware()
        ctrl.write_requested.disconnect(ctrl.thread.request_write)  # the write's own answer never arrives
        failures = []
        ctrl.write_failed.connect(lambda name, message: failures.append((name, message)))
        ctrl.axis = 5.0
        with qtbot.waitSignal(ctrl.action_done, timeout=2000):
            ctrl.stop('axis')
        qtbot.wait(150)  # well past the patched timeout - stop already resolved it, nothing left to time out
        assert failures == []

    def test_any_interrupts_action_cancels_it_not_just_one_named_stop(self, registry, qtbot, monkeypatch):
        monkeypatch.setattr(controller_module, 'WRITE_TIMEOUT_S', 0.05)

        class Abortable(Spectrometer):
            axis = control(units='mm', lo=0, hi=10,
                           actions={'abort': Action(lambda plugin: None, interrupts=True)})

        key, ctrl = attach(registry, hardware_class=Abortable, controller_id=30)
        ctrl.thread.ini_hardware()
        ctrl.write_requested.disconnect(ctrl.thread.request_write)
        failures = []
        ctrl.write_failed.connect(lambda name, message: failures.append((name, message)))
        ctrl.axis = 5.0
        with qtbot.waitSignal(ctrl.action_done, timeout=2000):
            ctrl.run_action('axis', 'abort')
        qtbot.wait(150)
        assert failures == []


class Stoppable(Spectrometer):
    axis = control(units='mm', lo=0, hi=10, stop=lambda plugin: plugin.stop_calls.append(True),
                   actions={'home': lambda plugin: plugin.home_calls.append(True)})

    def __init__(self):
        super().__init__()
        self.stop_calls = []
        self.home_calls = []


class TestReadTimeout:
    """Mirrors TestWriteTimeout: read() getting no answer at all must not hang forever either."""

    def test_a_read_with_no_response_times_out(self, registry, qtbot, monkeypatch):
        monkeypatch.setattr(controller_module, 'READ_TIMEOUT_S', 0.05)
        key, ctrl = attach(registry)
        ctrl.thread.ini_hardware()
        ctrl.subscribe_requested.disconnect(ctrl.thread.subscribe)  # the request never reaches the thread
        with qtbot.waitSignal(ctrl.read_failed, timeout=2000) as blocker:
            ctrl.read('exposure', lambda data: None)
        name, message = blocker.args
        assert name == 'exposure'
        assert 'no response' in message

    def test_a_timely_response_cancels_the_read_timeout(self, registry, qtbot, monkeypatch):
        monkeypatch.setattr(controller_module, 'READ_TIMEOUT_S', 0.05)
        key, ctrl = attach(registry)
        ctrl.thread.ini_hardware()
        failures = []
        ctrl.read_failed.connect(lambda name, message: failures.append((name, message)))
        received = []
        ctrl.read('exposure', received.append)
        qtbot.waitUntil(lambda: bool(received), timeout=2000)
        qtbot.wait(150)  # well past the patched timeout - the already-cancelled timer must not fire late
        assert failures == []

    def test_a_real_read_failure_is_relayed(self, registry, qtbot):
        key, ctrl = attach(registry)
        ctrl.thread.ini_hardware()
        ctrl.thread._plugin.read = lambda names=None, fresh=True: (_ for _ in ()).throw(RuntimeError('bus error'))
        with qtbot.waitSignal(ctrl.read_failed, timeout=2000) as blocker:
            ctrl.read('exposure', lambda data: None)
        assert blocker.args == ['exposure', 'bus error']


class _Values:
    def __init__(self, arrays):
        self._arrays = arrays

    def get_data_from_name(self, name):
        return self._arrays[name]


class SettlingStage(Spectrometer):
    """z accepts a write at once, but its readback only reaches the target when advance() is called."""

    z = control(units='mm', lo=0, hi=50, epsilon=0.5, readback=True,
                stop=lambda plugin: plugin.stop_calls.append(True))

    def __init__(self):
        super().__init__()
        self.position = 0.0
        self.target = None
        self.stop_calls = []

    def write(self, name, value):
        super().write(name, value)
        if name == 'z':
            self.target = value

    def read(self, names=None, fresh=True):
        return _Values({name: np.array([self.position]) if name == 'z_readback' else np.arange(4.0) + 1
                        for name in names})

    def advance(self, position=None):
        self.position = self.target if position is None else position


class TestSettle:
    """``settled`` is when a write has arrived, decided here and not in a GUI, so a script, a scan
    and a DeviceWindow all get the same answer."""

    @pytest.fixture(autouse=True)
    def fast_settle(self, monkeypatch):
        monkeypatch.setattr(controller_module, 'SETTLE_POLL_MS', 10)
        monkeypatch.setattr(controller_module, 'SETTLE_TIMEOUT_S', 2.0)

    @staticmethod
    def record(signal):
        received = []
        signal.connect(lambda *args: received.append(args))
        return received

    def test_a_control_without_a_readback_settles_with_its_written_value(self, registry, qtbot):
        key, ctrl = attach(registry)
        ctrl.thread.ini_hardware()
        with qtbot.waitSignal(ctrl.settled, timeout=2000) as blocker:
            ctrl.exposure = 20.0
        assert blocker.args == ['exposure', 20.0]

    def test_a_control_with_a_readback_settles_only_once_the_readback_arrives(self, registry, qtbot):
        key, ctrl = attach(registry, SettlingStage, 40)
        ctrl.thread.ini_hardware()
        settled = self.record(ctrl.settled)
        with qtbot.waitSignal(ctrl.written, timeout=2000):
            ctrl.z = 20.0
        qtbot.wait(100)  # several settle polls: the readback is still at 0
        assert settled == []
        ctrl.thread._plugin.advance(19.8)  # within epsilon=0.5
        qtbot.waitUntil(lambda: bool(settled), timeout=2000)
        name, value = settled[0]
        assert name == 'z'
        assert float(np.asarray(value).ravel()[0]) == pytest.approx(19.8)  # the readback, where it really is

    def test_a_tuned_epsilon_decides_when_a_move_is_done(self, registry, qtbot):
        """As a DAQ_Move's Epsilon: the user's, over the declared one, from the next write on"""
        key, ctrl = attach(registry, SettlingStage, 45)
        ctrl.thread.ini_hardware()
        assert ctrl.default_epsilon('z') == ctrl.epsilon('z') == 0.5
        ctrl.set_epsilon('z', 0.05)
        settled = self.record(ctrl.settled)
        with qtbot.waitSignal(ctrl.written, timeout=2000):
            ctrl.z = 20.0
        ctrl.thread._plugin.advance(19.8)  # within the declared 0.5, not within 0.05
        qtbot.wait(100)
        assert settled == []
        ctrl.thread._plugin.advance(19.98)
        qtbot.waitUntil(lambda: bool(settled), timeout=2000)
        ctrl.set_epsilon('z', None)
        assert ctrl.epsilon('z') == 0.5

    def test_an_epsilon_of_zero_does_not_wait_for_the_readback(self, registry, qtbot):
        key, ctrl = attach(registry, SettlingStage, 46)
        ctrl.thread.ini_hardware()
        ctrl.set_epsilon('z', 0)
        with qtbot.waitSignal(ctrl.settled, timeout=2000) as blocker:
            ctrl.z = 20.0  # the readback stays at 0
        assert blocker.args == ['z', 20.0]

    def test_only_a_control_with_a_readback_has_an_epsilon(self, registry):
        key, ctrl = attach(registry, SettlingStage, 47)
        for name in ('exposure', 'z_readback'):  # no readback; a measurement
            with pytest.raises(ValueError, match='not a control with a readback'):
                ctrl.set_epsilon(name, 0.1)
        with pytest.raises(ValueError, match='negative'):
            ctrl.set_epsilon('z', -1.0)

    def test_a_readback_that_never_arrives_fails_the_write(self, registry, qtbot, monkeypatch):
        monkeypatch.setattr(controller_module, 'SETTLE_TIMEOUT_S', 0.1)
        key, ctrl = attach(registry, SettlingStage, 41)
        ctrl.thread.ini_hardware()
        settled = self.record(ctrl.settled)
        with qtbot.waitSignal(ctrl.write_failed, timeout=2000) as blocker:
            ctrl.z = 20.0
        assert blocker.args[0] == 'z'
        assert 'did not settle' in blocker.args[1]
        assert settled == []

    def test_a_readback_slower_than_the_settle_polls_is_not_queued(self, registry, qtbot):
        """One read of the readback at a time: queued ones would keep the device busy long after the move"""
        class SlowStage(SettlingStage):
            z = control(units='mm', lo=0, hi=50, epsilon=0.5, readback=True, settle_timeout=0.5)
            reads = 0

            def read(self, names=None, fresh=True):
                type(self).reads += 1
                time.sleep(0.1)  # ten settle polls
                return super().read(names)

        key, ctrl = attach(registry, SlowStage, 47)
        ctrl.thread.ini_hardware()
        with qtbot.waitSignal(ctrl.write_failed, timeout=3000):
            ctrl.z = 20.0  # the readback never moves
        qtbot.wait(700)
        assert 2 <= SlowStage.reads <= 7

    def test_a_failed_reading_does_not_end_the_wait(self, registry, qtbot):
        class FlakyStage(SettlingStage):
            fails = 2

            def read(self, names=None, fresh=True):
                if FlakyStage.fails:
                    FlakyStage.fails -= 1
                    raise RuntimeError('no answer')
                return super().read(names)

        key, ctrl = attach(registry, FlakyStage, 48)
        ctrl.thread.ini_hardware()
        with qtbot.waitSignal(ctrl.written, timeout=2000):
            ctrl.z = 20.0
        with qtbot.waitSignal(ctrl.settled, timeout=2000):
            ctrl.thread._plugin.advance()

    def test_a_rejected_write_never_settles(self, registry, qtbot):
        class Refusing(SettlingStage):
            def write(self, name, value):
                raise RuntimeError('stalled')

        key, ctrl = attach(registry, Refusing, 42)
        ctrl.thread.ini_hardware()
        settled = self.record(ctrl.settled)
        with qtbot.waitSignal(ctrl.write_failed, timeout=2000):
            ctrl.z = 20.0
        qtbot.wait(100)
        assert settled == []

    def test_a_new_write_ends_the_previous_watch(self, registry, qtbot):
        """Reaching the *old* target while a newer write is in flight must not report the newer one settled."""
        key, ctrl = attach(registry, SettlingStage, 43)
        ctrl.thread.ini_hardware()
        settled = self.record(ctrl.settled)
        with qtbot.waitSignal(ctrl.written, timeout=2000):
            ctrl.z = 20.0
        ctrl.write_requested.disconnect(ctrl.thread.request_write)  # the second write is never answered
        ctrl.z = 30.0
        ctrl.thread._plugin.advance(20.0)
        qtbot.wait(100)
        assert settled == []

    def test_an_interrupting_action_ends_the_watch_silently(self, registry, qtbot, monkeypatch):
        monkeypatch.setattr(controller_module, 'SETTLE_TIMEOUT_S', 0.1)
        key, ctrl = attach(registry, SettlingStage, 44)
        ctrl.thread.ini_hardware()
        settled, failed = self.record(ctrl.settled), self.record(ctrl.write_failed)
        with qtbot.waitSignal(ctrl.written, timeout=2000):
            ctrl.z = 20.0
        with qtbot.waitSignal(ctrl.action_done, timeout=2000):
            ctrl.stop('z')
        qtbot.wait(250)  # past the patched settle timeout: nothing is left to time out
        assert settled == [] and failed == []

    def test_a_disconnect_ends_the_watch_silently(self, registry, qtbot, monkeypatch):
        monkeypatch.setattr(controller_module, 'SETTLE_TIMEOUT_S', 0.1)
        key, ctrl = attach(registry, SettlingStage, 45)
        ctrl.thread.ini_hardware()
        settled, failed = self.record(ctrl.settled), self.record(ctrl.write_failed)
        with qtbot.waitSignal(ctrl.written, timeout=2000):
            ctrl.z = 20.0
        ctrl.thread.close_hardware()
        qtbot.wait(250)
        assert settled == [] and failed == []

    def test_the_target_is_the_confirmed_value_not_the_requested_one(self, registry, qtbot):
        """An 'int' settings entry confirms 20 for a requested 20.7: the readback reaching 20 is arrived."""
        class IntStage(Spectrometer):
            params = [{'name': 'step', 'type': 'int', 'limits': [0, 100], 'value': 0},
                      {'name': 'step_position', 'type': 'float', 'value': 0.0}]
            step = control(setting='step', readback='step_position', epsilon=0.1)

        key, ctrl = attach(registry, IntStage, 46)
        ctrl.thread.ini_hardware()
        settled = self.record(ctrl.settled)
        with qtbot.waitSignal(ctrl.written, timeout=2000) as blocker:
            ctrl.step = 20.7
        assert blocker.args == ['step', 20]
        ctrl.thread._plugin_settings.child('step_position').setValue(20.0)
        qtbot.waitUntil(lambda: bool(settled), timeout=2000)

    def test_a_setpoint_the_plugin_changes_itself_settles_too(self, registry, qtbot):
        """The plugin moving its own setting=-backed setpoint emits written, and settles like a write would."""
        class PidStage(Spectrometer):
            params = [{'name': 'setpoint', 'type': 'float', 'limits': [0, 100], 'value': 0.0},
                      {'name': 'actual_temperature', 'type': 'float', 'value': 0.0}]
            setpoint = control(setting='setpoint', readback='actual_temperature', epsilon=0.5)

        key, ctrl = attach(registry, PidStage, 47)
        ctrl.thread.ini_hardware()
        settled, failed = self.record(ctrl.settled), self.record(ctrl.write_failed)
        with qtbot.waitSignal(ctrl.written, timeout=2000):
            ctrl.thread._plugin_settings.child('setpoint').setValue(40.0)
        ctrl.thread._plugin_settings.child('actual_temperature').setValue(40.2)
        qtbot.waitUntil(lambda: bool(settled), timeout=2000)
        assert failed == []


class SlowAndFast(Spectrometer):
    """One channel with its own timeouts next to channels on the config defaults."""
    image = measurement(units='counts', shape=(4,), timeout=0.5)
    slow = control(units='mm', lo=0, hi=50, timeout=0.5)

    def read(self, names=None, fresh=True):
        return _Values({name: np.arange(4.0) + 1 for name in names})


class TestChannelTimeouts:
    """A quantity's own timeout=/settle_timeout= replaces the [device_window] default for it only."""

    @pytest.fixture
    def ctrl(self, registry, monkeypatch):
        monkeypatch.setattr(controller_module, 'WRITE_TIMEOUT_S', 0.05)
        monkeypatch.setattr(controller_module, 'READ_TIMEOUT_S', 0.05)
        key, ctrl = attach(registry, SlowAndFast, 80)
        ctrl.thread.ini_hardware()
        return ctrl

    @staticmethod
    def record(signal):
        received = []
        signal.connect(lambda name, message: received.append((name, message)))
        return received

    def test_a_write_waits_for_its_own_timeout(self, ctrl, qtbot):
        ctrl.write_requested.disconnect(ctrl.thread.request_write)  # no answer ever arrives
        failures = self.record(ctrl.write_failed)
        ctrl.exposure = 20.0
        ctrl.slow = 5.0
        qtbot.waitUntil(lambda: [name for name, _ in failures] == ['exposure'], timeout=2000)
        qtbot.wait(150)  # past the default, well before slow's own 0.5 s
        assert [name for name, _ in failures] == ['exposure']
        qtbot.waitUntil(lambda: len(failures) == 2, timeout=2000)
        assert failures[1] == ('slow', 'no response within 0.5 s')

    def test_a_read_waits_for_its_own_timeout(self, ctrl, qtbot):
        ctrl.subscribe_requested.disconnect(ctrl.thread.subscribe)
        failures = self.record(ctrl.read_failed)
        ctrl.read('spectrum', lambda data: None)
        ctrl.read('image', lambda data: None)
        qtbot.waitUntil(lambda: [name for name, _ in failures] == ['spectrum'], timeout=2000)
        qtbot.wait(150)
        assert [name for name, _ in failures] == ['spectrum']
        qtbot.waitUntil(lambda: len(failures) == 2, timeout=2000)
        assert failures[1] == ('image', 'no response within 0.5 s')

    def test_a_step_waits_for_its_longest_timeout(self, ctrl, qtbot):
        ctrl.step_requested.disconnect(ctrl.thread.read_step)
        done = []
        ctrl.step_done.connect(lambda token, readings, missing: done.append(missing))
        ctrl.read_step(['spectrum', 'image'])
        qtbot.wait(200)  # past the default: the step still waits for image
        assert done == []
        qtbot.waitUntil(lambda: done == [['spectrum', 'image']], timeout=2000)

    def test_a_settle_waits_for_its_own_settle_timeout(self, registry, qtbot, monkeypatch):
        monkeypatch.setattr(controller_module, 'SETTLE_POLL_MS', 10)
        monkeypatch.setattr(controller_module, 'SETTLE_TIMEOUT_S', 30.0)

        class QuickToGiveUp(SettlingStage):
            z = control(units='mm', lo=0, hi=50, epsilon=0.5, readback=True, settle_timeout=0.2)

        key, ctrl = attach(registry, QuickToGiveUp, 81)
        ctrl.thread.ini_hardware()
        with qtbot.waitSignal(ctrl.write_failed, timeout=2000) as blocker:
            ctrl.z = 20.0  # the readback never moves
        assert blocker.args == ['z', 'did not settle within 0.2 s']


class TestSetTimeout:
    """set_timeout: a user's timeout for one quantity, over its declared and config ones."""

    def test_the_default_is_the_settle_timeout_of_a_control_and_the_read_timeout_of_a_measurement(
            self, registry, monkeypatch):
        monkeypatch.setattr(controller_module, 'READ_TIMEOUT_S', 3.0)
        monkeypatch.setattr(controller_module, 'SETTLE_TIMEOUT_S', 30.0)
        key, ctrl = attach(registry, SlowAndFast, 82)
        assert ctrl.default_timeout('spectrum') == 3.0
        assert ctrl.default_timeout('image') == 0.5  # declared
        assert ctrl.default_timeout('exposure') == 30.0
        assert ctrl.timeout('exposure') == 30.0

    def test_it_replaces_the_write_and_read_timeouts_and_none_restores_them(self, registry, qtbot, monkeypatch):
        monkeypatch.setattr(controller_module, 'WRITE_TIMEOUT_S', 0.05)
        monkeypatch.setattr(controller_module, 'READ_TIMEOUT_S', 0.05)
        key, ctrl = attach(registry, SlowAndFast, 83)
        ctrl.thread.ini_hardware()
        ctrl.write_requested.disconnect(ctrl.thread.request_write)
        ctrl.subscribe_requested.disconnect(ctrl.thread.subscribe)
        write_failures, read_failures = [], []
        ctrl.write_failed.connect(lambda name, message: write_failures.append(message))
        ctrl.read_failed.connect(lambda name, message: read_failures.append(message))
        ctrl.set_timeout('exposure', 0.3)
        ctrl.set_timeout('image', 0.2)  # over its declared 0.5
        assert ctrl.timeout('exposure') == 0.3
        ctrl.exposure = 20.0
        ctrl.read('image', lambda data: None)
        qtbot.waitUntil(lambda: bool(write_failures and read_failures), timeout=2000)
        assert write_failures == ['no response within 0.3 s']
        assert read_failures == ['no response within 0.2 s']
        ctrl.set_timeout('exposure', None)
        assert ctrl.timeout('exposure') == ctrl.default_timeout('exposure')
        ctrl.exposure = 21.0
        qtbot.waitUntil(lambda: len(write_failures) == 2, timeout=2000)
        assert write_failures[1] == 'no response within 0.05 s'

    def test_it_replaces_the_settle_timeout(self, registry, qtbot, monkeypatch):
        monkeypatch.setattr(controller_module, 'SETTLE_POLL_MS', 10)
        monkeypatch.setattr(controller_module, 'SETTLE_TIMEOUT_S', 30.0)
        key, ctrl = attach(registry, SettlingStage, 84)
        ctrl.thread.ini_hardware()
        ctrl.set_timeout('z', 0.2)
        with qtbot.waitSignal(ctrl.write_failed, timeout=2000) as blocker:
            ctrl.z = 20.0  # the readback never moves
        assert blocker.args == ['z', 'did not settle within 0.2 s']

    @pytest.mark.parametrize('seconds', [0, -1])
    def test_it_must_be_positive(self, registry, seconds):
        key, ctrl = attach(registry, SlowAndFast, 85)
        with pytest.raises(ValueError):
            ctrl.set_timeout('exposure', seconds)

    def test_it_is_for_a_declared_quantity(self, registry):
        key, ctrl = attach(registry, SlowAndFast, 86)
        with pytest.raises(ValueError):
            ctrl.set_timeout('nothing', 1.0)


class TestSettleConfig:

    def test_settle_settings_come_from_config(self):
        from pymodaq_utils.config import GlobalConfig as Config
        config = Config()
        assert controller_module.SETTLE_POLL_MS == config('pymodaq', 'device_window', 'settle_poll_ms')
        assert controller_module.SETTLE_TIMEOUT_S == config('pymodaq', 'device_window', 'settle_timeout_s')


class TestOwnership:
    """One trigger owner per quantity: while an owner holds a quantity, anyone else's write, read,
    poll or (non-interrupting) action on it is refused with an error naming the owner."""

    @pytest.fixture
    def ctrl(self, registry):
        key, ctrl = attach(registry, Stoppable, 50)
        ctrl.thread.ini_hardware()
        return ctrl

    def test_an_unclaimed_quantity_is_free_to_anyone(self, ctrl):
        assert ctrl.owner_of('axis') is None
        ctrl.axis = 1.0  # no OwnershipError

    def test_a_claimed_control_refuses_anyone_elses_write(self, ctrl):
        ctrl.claim(['axis'], 'Scan')
        with pytest.raises(controller_module.OwnershipError, match="'axis' is driven by Scan"):
            ctrl.axis = 1.0
        with pytest.raises(controller_module.OwnershipError):
            ctrl.write('axis', 1.0, owner='Ramping')

    def test_the_owner_writes_through_write(self, ctrl, qtbot):
        ctrl.claim(['axis'], 'Scan')
        with qtbot.waitSignal(ctrl.written, timeout=2000) as blocker:
            ctrl.write('axis', 3.0, owner='Scan')
        assert blocker.args == ['axis', 3.0]

    def test_a_claimed_quantity_refuses_anyone_elses_read_and_poll(self, ctrl):
        ctrl.claim(['spectrum'], 'Scan')
        with pytest.raises(controller_module.OwnershipError):
            ctrl.read('spectrum', lambda data: None)
        with pytest.raises(controller_module.OwnershipError):
            ctrl.read_blocking('spectrum')
        with pytest.raises(controller_module.OwnershipError):
            ctrl.poll('spectrum', 100)

    def test_the_owner_reads_and_polls(self, ctrl, qtbot):
        ctrl.claim(['spectrum'], 'Scan')
        received = []
        ctrl.read('spectrum', received.append, owner='Scan')
        qtbot.waitUntil(lambda: bool(received), timeout=2000)
        ctrl.poll('spectrum', 50, owner='Scan')
        with pytest.raises(controller_module.OwnershipError):
            ctrl.stop_poll('spectrum')  # nobody else changes the owner's acquisition
        ctrl.stop_poll('spectrum', owner='Scan')

    def test_a_claimed_control_refuses_anyone_elses_non_interrupting_action(self, ctrl):
        ctrl.claim(['axis'], 'Scan')
        with pytest.raises(controller_module.OwnershipError):
            ctrl.run_action('axis', 'home')

    def test_stop_is_always_allowed(self, ctrl, qtbot):
        """Stopping a stage mid-scan must never be refused: an interrupting action bypasses ownership."""
        ctrl.claim(['axis'], 'Scan')
        with qtbot.waitSignal(ctrl.action_done, timeout=2000):
            ctrl.stop('axis')
        assert ctrl.thread._plugin.stop_calls == [True]

    def test_a_second_owner_is_refused_and_nothing_is_claimed(self, ctrl):
        ctrl.claim(['axis'], 'Scan')
        with pytest.raises(controller_module.OwnershipError, match='Scan'):
            ctrl.claim(['exposure', 'axis'], 'Ramping')
        assert ctrl.owner_of('exposure') is None  # all or nothing
        assert ctrl.owner_of('axis') == 'Scan'

    def test_claiming_again_by_the_same_owner_is_harmless(self, ctrl):
        ctrl.claim(['axis'], 'Scan')
        ctrl.claim(['axis', 'exposure'], 'Scan')
        assert ctrl.owner_of('axis') == ctrl.owner_of('exposure') == 'Scan'

    def test_claiming_an_undeclared_name_raises(self, ctrl):
        with pytest.raises(ValueError, match='nope'):
            ctrl.claim(['nope'], 'Scan')

    def test_release_frees_the_quantity(self, ctrl):
        ctrl.claim(['axis'], 'Scan')
        ctrl.release(['axis'], 'Scan')
        assert ctrl.owner_of('axis') is None
        ctrl.axis = 1.0

    def test_release_by_someone_else_changes_nothing(self, ctrl):
        ctrl.claim(['axis'], 'Scan')
        ctrl.release(['axis'], 'Ramping')
        assert ctrl.owner_of('axis') == 'Scan'

    def test_the_handle_releases_even_when_the_run_raises(self, ctrl):
        with pytest.raises(RuntimeError, match='scan crashed'):
            with ctrl.claim(['axis'], 'Scan'):
                raise RuntimeError('scan crashed')
        assert ctrl.owner_of('axis') is None

    def test_a_forced_takeover_notifies_the_previous_owner(self, ctrl, qtbot):
        ctrl.claim(['axis', 'exposure'], 'Scan')
        with qtbot.waitSignal(ctrl.ownership_lost, timeout=1000) as blocker:
            ctrl.claim(['axis'], 'user', force=True)
        assert blocker.args == [['axis'], 'Scan', 'user']
        assert ctrl.owner_of('axis') == 'user'
        assert ctrl.owner_of('exposure') == 'Scan'  # only what was taken over changes hands

    def test_after_a_takeover_the_previous_owner_is_refused_and_cannot_release_it(self, ctrl):
        handle = ctrl.claim(['axis'], 'Scan')
        ctrl.claim(['axis'], 'user', force=True)
        with pytest.raises(controller_module.OwnershipError, match='driven by user'):
            ctrl.write('axis', 1.0, owner='Scan')
        handle.release()  # the aborting scan's own cleanup
        assert ctrl.owner_of('axis') == 'user'

    def test_owner_changed_reports_every_change(self, ctrl):
        changes = []
        ctrl.owner_changed.connect(lambda name, owner: changes.append((name, owner)))
        ctrl.claim(['axis'], 'Scan')
        ctrl.claim(['axis'], 'user', force=True)
        ctrl.release(['axis'], 'user')
        assert changes == [('axis', 'Scan'), ('axis', 'user'), ('axis', None)]

    def test_the_owners_write_still_settles(self, registry, qtbot, monkeypatch):
        """The settle watch reads the readback for whoever wrote: it is not refused as someone else's read."""
        monkeypatch.setattr(controller_module, 'SETTLE_POLL_MS', 10)
        key, ctrl = attach(registry, SettlingStage, 51)
        ctrl.thread.ini_hardware()
        ctrl.claim(['z', 'z_readback'], 'Scan')
        with qtbot.waitSignal(ctrl.written, timeout=2000):
            ctrl.write('z', 20.0, owner='Scan')
        ctrl.thread._plugin.advance()
        with qtbot.waitSignal(ctrl.settled, timeout=2000):
            pass

    def test_a_dock_edit_of_a_claimed_setting_control_is_refused_and_undone(self, registry, qtbot):
        class Tunable(Spectrometer):
            params = [{'name': 'gain', 'type': 'float', 'limits': [0, 10], 'value': 1.0}]
            gain = control(setting='gain')

        key, ctrl = attach(registry, Tunable, 52)
        ctrl.thread.ini_hardware()
        with qtbot.waitSignal(ctrl.written, timeout=2000):
            ctrl.gain = 2.0
        ctrl.claim(['gain'], 'Scan')
        with qtbot.waitSignal(ctrl.write_failed, timeout=1000) as blocker:
            ctrl.settings.child('gain').setValue(5.0)  # the user editing the Settings dock
        assert blocker.args[0] == 'gain' and 'driven by Scan' in blocker.args[1]
        assert ctrl.settings['gain'] == 2.0  # the dock shows the real value again
        qtbot.wait(100)
        assert ctrl.thread._plugin_settings['gain'] == 2.0  # nothing reached the plugin


class TestAcquisitionOwner:
    """A poll is the quantity's one acquisition, and it has an owner (None: started without one).
    Nobody else polls it, stops it or claims the quantity while it runs."""

    @pytest.fixture
    def ctrl(self, registry):
        key, ctrl = attach(registry, Stoppable, 60)
        ctrl.thread.ini_hardware()
        return ctrl

    @staticmethod
    def record(signal):
        received = []
        signal.connect(lambda *args: received.append(args))
        return received

    def test_two_callers_without_an_owner_share_one_poll(self, ctrl):
        """Two windows on one device both grabbing: unchanged behaviour."""
        assert ctrl.poll('spectrum', 20.0) is ctrl.poll('spectrum', 20.0)

    def test_an_owner_cannot_poll_what_someone_else_acquires(self, ctrl):
        ctrl.poll('spectrum', 20.0)
        with pytest.raises(controller_module.OwnershipError, match="'spectrum' is acquired by a poll without an owner"):
            ctrl.poll('spectrum', 20.0, owner='Ramping')

    def test_nobody_else_stops_an_owners_poll(self, ctrl):
        ctrl.poll('spectrum', 20.0, owner='Ramping')
        with pytest.raises(controller_module.OwnershipError, match='acquired by Ramping'):
            ctrl.stop_poll('spectrum')
        ctrl.stop_poll('spectrum', owner='Ramping')
        assert 'spectrum' not in ctrl._polled

    def test_a_claim_is_refused_while_someone_else_acquires_and_claims_nothing(self, ctrl):
        ctrl.poll('spectrum', 20.0)  # e.g. a Grab started from a window
        with pytest.raises(controller_module.OwnershipError, match="'spectrum' is acquired"):
            ctrl.claim(['axis', 'spectrum'], 'Scan')
        assert ctrl.owner_of('axis') is None
        assert 'spectrum' in ctrl._polled

    def test_a_forced_claim_stops_the_other_acquisition(self, ctrl):
        stopped = self.record(ctrl.poll_stopped)
        ctrl.poll('spectrum', 20.0)
        ctrl.claim(['spectrum'], 'Scan', force=True)
        assert 'spectrum' not in ctrl._polled
        assert stopped == [('spectrum',)]
        assert ctrl.owner_of('spectrum') == 'Scan'

    def test_the_owners_own_poll_does_not_block_its_claim(self, ctrl):
        ctrl.poll('spectrum', 20.0, owner='Ramping')
        ctrl.claim(['spectrum'], 'Ramping')
        assert 'spectrum' in ctrl._polled

    def test_release_stops_the_owners_acquisitions(self, ctrl):
        stopped = self.record(ctrl.poll_stopped)
        with ctrl.claim(['spectrum'], 'Ramping'):
            ctrl.poll('spectrum', 20.0, owner='Ramping')
        assert 'spectrum' not in ctrl._polled
        assert stopped == [('spectrum',)]

    def test_a_takeover_stops_the_previous_owners_acquisitions(self, ctrl):
        ctrl.claim(['spectrum'], 'Ramping')
        ctrl.poll('spectrum', 20.0, owner='Ramping')
        ctrl.claim(['spectrum'], 'user', force=True)
        assert 'spectrum' not in ctrl._polled
        ctrl.poll('spectrum', 50.0, owner='user')  # the new owner starts its own

    def test_a_disconnect_does_not_report_polls_as_stopped(self, ctrl):
        """A window restarts its grabs on reconnect; poll_stopped would make it give them up."""
        stopped = self.record(ctrl.poll_stopped)
        ctrl.poll('spectrum', 20.0)
        ctrl.thread.close_hardware()
        assert stopped == []


class TestListen:
    """A listener receives every reading of a quantity that reaches the Controller and never triggers one."""

    @pytest.fixture
    def ctrl(self, registry):
        key, ctrl = attach(registry, Spectrometer, 61)
        ctrl.thread.ini_hardware()
        return ctrl

    def test_a_listener_gets_poll_readings_with_their_read_time(self, ctrl, qtbot):
        received = []
        ctrl.listen('spectrum', lambda data, read_time: received.append((data, read_time)), policy='all')
        ctrl.poll('spectrum', 20.0)
        qtbot.waitUntil(lambda: len(received) >= 2, timeout=2000)
        data, read_time = received[0]
        assert list(data) == [1.0, 2.0, 3.0, 4.0]
        assert read_time > 0

    def test_a_listener_gets_one_shot_reads_too(self, ctrl, qtbot):
        received = []
        ctrl.listen('spectrum', lambda data, read_time: received.append(data), policy='all')
        ctrl.read('spectrum', lambda data: None)
        qtbot.waitUntil(lambda: bool(received), timeout=2000)

    def test_listening_triggers_nothing(self, ctrl, qtbot):
        requests = self.record_requests(ctrl)
        ctrl.listen('spectrum', lambda data, read_time: None)
        qtbot.wait(50)
        assert requests == []

    @staticmethod
    def record_requests(ctrl):
        requests = []
        ctrl.subscribe_requested.connect(requests.append)
        return requests

    def test_a_latest_listener_gets_only_the_last_of_a_burst(self, ctrl, qtbot):
        received = []
        ctrl.listen('spectrum', lambda data, read_time: received.append(data), policy='latest')
        for value in (1, 2, 3):
            ctrl._publish('spectrum', value, 0.0)
        assert received == []  # delivered once the event loop runs, not while the burst arrives
        qtbot.waitUntil(lambda: bool(received), timeout=1000)
        qtbot.wait(20)
        assert received == [3]

    def test_an_all_listener_gets_every_reading_of_a_burst(self, ctrl):
        received = []
        ctrl.listen('spectrum', lambda data, read_time: received.append(data), policy='all')
        for value in (1, 2, 3):
            ctrl._publish('spectrum', value, 0.0)
        assert received == [1, 2, 3]

    def test_a_closed_listener_gets_nothing_more(self, ctrl):
        received = []
        listener = ctrl.listen('spectrum', lambda data, read_time: received.append(data), policy='all')
        listener.close()
        ctrl._publish('spectrum', 1, 0.0)
        assert received == []

    def test_listening_to_an_undeclared_name_raises(self, ctrl):
        with pytest.raises(ValueError, match='nope'):
            ctrl.listen('nope', lambda data, read_time: None)

    def test_listening_works_while_another_owner_drives_the_quantity(self, ctrl, qtbot):
        """Passive: a viewer keeps showing what a scan acquires."""
        ctrl.claim(['spectrum'], 'Scan')
        received = []
        ctrl.listen('spectrum', lambda data, read_time: received.append(data), policy='all')
        ctrl.read('spectrum', lambda data: None, owner='Scan')
        qtbot.waitUntil(lambda: bool(received), timeout=2000)


class TwoChannels(Spectrometer):
    """Two batched measurements, recording every read() call, and one failing get=."""
    power = measurement(units='W')
    broken = measurement(get=lambda plugin: (_ for _ in ()).throw(RuntimeError('sensor unplugged')))

    def __init__(self):
        super().__init__()
        self.read_calls = []

    def read(self, names=None, fresh=True):
        self.read_calls.append(list(names))
        return super().read(names, fresh)


class TestReadStep:
    """A step: several quantities of the device read once, in one hardware request, completed once
    under its own token - a late reply can never complete a later step."""

    @pytest.fixture
    def ctrl(self, registry):
        key, ctrl = attach(registry, TwoChannels, 70)
        ctrl.thread.ini_hardware()
        return ctrl

    @staticmethod
    def collect(ctrl):
        done = []
        ctrl.step_done.connect(lambda token, readings, missing: done.append((token, readings, missing)))
        return done

    def test_one_request_reads_every_quantity_in_one_plugin_read(self, ctrl, qtbot):
        results = []
        token = ctrl.read_step(['spectrum', 'power'], lambda readings, missing: results.append((readings, missing)))
        qtbot.waitUntil(lambda: bool(results), timeout=2000)
        readings, missing = results[0]
        assert sorted(readings) == ['power', 'spectrum'] and missing == []
        assert ctrl.thread._plugin.read_calls == [['spectrum', 'power']]
        assert isinstance(token, int)

    def test_step_done_carries_the_token(self, ctrl, qtbot):
        done = self.collect(ctrl)
        token = ctrl.read_step(['spectrum'])
        qtbot.waitUntil(lambda: bool(done), timeout=2000)
        assert done[0][0] == token

    def test_tokens_are_never_reused(self, ctrl):
        assert len({ctrl.read_step(['spectrum']) for _ in range(5)}) == 5

    def test_a_failing_quantity_is_missing_and_reported_the_rest_arrive(self, ctrl, qtbot):
        failed = []
        ctrl.read_failed.connect(lambda name, message: failed.append((name, message)))
        done = self.collect(ctrl)
        ctrl.read_step(['spectrum', 'broken'])
        qtbot.waitUntil(lambda: bool(done), timeout=2000)
        _, readings, missing = done[0]
        assert list(readings) == ['spectrum'] and missing == ['broken']
        assert failed == [('broken', 'sensor unplugged')]

    def test_step_readings_update_the_property_and_reach_listeners(self, ctrl, qtbot):
        heard = []
        ctrl.listen('power', lambda data, read_time: heard.append(read_time), policy='all')
        done = self.collect(ctrl)
        ctrl.read_step(['power'])
        qtbot.waitUntil(lambda: bool(done), timeout=2000)
        assert ctrl.power is not None
        assert len(heard) == 1 and heard[0] > 0

    def test_a_step_with_no_answer_times_out_with_everything_missing(self, ctrl, qtbot, monkeypatch):
        monkeypatch.setattr(controller_module, 'READ_TIMEOUT_S', 0.05)
        ctrl.step_requested.disconnect(ctrl.thread.read_step)  # the request never reaches the thread
        done = self.collect(ctrl)
        token = ctrl.read_step(['spectrum', 'power'])
        qtbot.waitUntil(lambda: bool(done), timeout=2000)
        assert done[0] == (token, {}, ['spectrum', 'power'])

    def test_a_late_reply_completes_nothing(self, ctrl, qtbot, monkeypatch):
        """Review bug 2: the answer to a timed-out step must not complete the next one."""
        monkeypatch.setattr(controller_module, 'READ_TIMEOUT_S', 0.05)
        ctrl.step_requested.disconnect(ctrl.thread.read_step)
        done = self.collect(ctrl)
        first = ctrl.read_step(['spectrum'])
        qtbot.waitUntil(lambda: len(done) == 1, timeout=2000)  # timed out
        monkeypatch.setattr(controller_module, 'READ_TIMEOUT_S', 10.0)
        second = ctrl.read_step(['spectrum'])
        ctrl._on_step_read_done(first, {'spectrum': 'stale'}, {}, 1.0)  # the first step's answer, late
        assert len(done) == 1  # neither completed again nor taken as the second one's
        ctrl._on_step_read_done(second, {'spectrum': 'fresh'}, {}, 2.0)
        assert done[1] == (second, {'spectrum': 'fresh'}, [])

    def test_closing_completes_a_pending_step_with_everything_missing(self, ctrl):
        ctrl.step_requested.disconnect(ctrl.thread.read_step)
        done = self.collect(ctrl)
        token = ctrl.read_step(['spectrum'])
        ctrl.close()
        assert done == [(token, {}, ['spectrum'])]

    def test_a_disconnect_completes_a_pending_step_with_everything_missing(self, ctrl):
        ctrl.step_requested.disconnect(ctrl.thread.read_step)
        done = self.collect(ctrl)
        token = ctrl.read_step(['spectrum'])
        ctrl.thread.close_hardware()
        assert done == [(token, {}, ['spectrum'])]

    def test_a_step_respects_ownership(self, ctrl, qtbot):
        ctrl.claim(['spectrum'], 'Scan')
        with pytest.raises(controller_module.OwnershipError, match='driven by Scan'):
            ctrl.read_step(['power', 'spectrum'])
        done = self.collect(ctrl)
        ctrl.read_step(['spectrum'], owner='Scan')
        qtbot.waitUntil(lambda: bool(done), timeout=2000)

    def test_a_step_before_open_or_of_an_undeclared_name_raises(self, registry):
        key, ctrl = attach(registry, TwoChannels, 71)
        with pytest.raises(RuntimeError, match='not open'):
            ctrl.read_step(['spectrum'])
        ctrl.thread.ini_hardware()
        with pytest.raises(ValueError, match='nope'):
            ctrl.read_step(['nope'])


class TestStop:

    def test_stop_calls_the_declared_callback(self, registry, qtbot):
        key, ctrl = attach(registry, hardware_class=Stoppable, controller_id=23)
        ctrl.thread.ini_hardware()
        plugin = ctrl.thread._plugin
        ctrl.stop('axis')
        qtbot.waitUntil(lambda: plugin.stop_calls == [True], timeout=2000)

    def test_stop_before_open_raises(self, registry):
        key, ctrl = attach(registry)
        with pytest.raises(RuntimeError, match='not open'):
            ctrl.stop('exposure')

    def test_run_action_calls_a_differently_named_declared_callback(self, registry, qtbot):
        key, ctrl = attach(registry, hardware_class=Stoppable, controller_id=24)
        ctrl.thread.ini_hardware()
        plugin = ctrl.thread._plugin
        ctrl.run_action('axis', 'home')
        qtbot.waitUntil(lambda: plugin.home_calls == [True], timeout=2000)
        assert plugin.stop_calls == []  # only 'home' was called, not 'stop'

    def test_run_action_before_open_raises(self, registry):
        key, ctrl = attach(registry)
        with pytest.raises(RuntimeError, match='not open'):
            ctrl.run_action('exposure', 'home')

    def test_a_successful_action_emits_action_done_with_no_result(self, registry, qtbot):
        key, ctrl = attach(registry, hardware_class=Stoppable, controller_id=25)
        ctrl.thread.ini_hardware()
        with qtbot.waitSignal(ctrl.action_done, timeout=2000) as blocker:
            ctrl.stop('axis')
        assert blocker.args == ['axis', 'stop', None]  # Stoppable's stop callback reports nothing

    def test_an_action_returning_a_value_is_carried_by_action_done(self, registry, qtbot):
        class Reporting(Spectrometer):
            axis = control(units='mm', lo=0, hi=10, stop=lambda plugin: 4.2)

        key, ctrl = attach(registry, hardware_class=Reporting, controller_id=26)
        ctrl.thread.ini_hardware()
        with qtbot.waitSignal(ctrl.action_done, timeout=2000) as blocker:
            ctrl.stop('axis')
        assert blocker.args == ['axis', 'stop', 4.2]

    def test_a_failing_action_emits_action_failed(self, registry, qtbot):
        class Faulty(Spectrometer):
            axis = control(units='mm', lo=0, hi=10,
                           stop=lambda plugin: (_ for _ in ()).throw(RuntimeError('refused')))

        key, ctrl = attach(registry, hardware_class=Faulty, controller_id=27)
        ctrl.thread.ini_hardware()
        with qtbot.waitSignal(ctrl.action_failed, timeout=2000) as blocker:
            ctrl.stop('axis')
        assert blocker.args == ['axis', 'stop', 'refused']

    def test_run_action_forwards_the_checked_state_to_a_checkable_callback(self, registry, qtbot):
        class WithToggle(Spectrometer):
            spectrum = measurement(units='counts', shape=(4,), actions={
                'subtract_bkg': Action(lambda plugin, checked: plugin.toggle_calls.append(checked),
                                       checkable=True),
            })

            def __init__(self):
                super().__init__()
                self.toggle_calls = []

        key, ctrl = attach(registry, hardware_class=WithToggle, controller_id=28)
        ctrl.thread.ini_hardware()
        plugin = ctrl.thread._plugin
        ctrl.run_action('spectrum', 'subtract_bkg', True)
        qtbot.waitUntil(lambda: plugin.toggle_calls == [True], timeout=2000)


class TestLifecycle:

    def test_attach_poll_write_detach(self, registry, qtbot):
        key, ctrl = attach(registry)
        ctrl.thread.ini_hardware()
        plugin = ctrl.thread._plugin
        ctrl.poll('spectrum', 20.0)
        ctrl.exposure = 50.0
        qtbot.waitUntil(lambda: ctrl.spectrum is not None and len(plugin.written) == 1, timeout=2000)
        assert list(ctrl.spectrum) == [1.0, 2.0, 3.0, 4.0]
        assert plugin.written == [('exposure', 50.0)]
        registry.detach(key)
        assert not registry.is_known(key)


class TestPoll:

    def test_polled_measurement_updates_its_property(self, registry, qtbot):
        key, ctrl = attach(registry)
        ctrl.thread.ini_hardware()
        assert ctrl.spectrum is None
        ctrl.poll('spectrum', 20.0)
        qtbot.waitUntil(lambda: ctrl.spectrum is not None, timeout=2000)
        assert list(ctrl.spectrum) == [1.0, 2.0, 3.0, 4.0]

    def test_poll_before_open_raises(self, registry):
        key, ctrl = attach(registry)
        with pytest.raises(RuntimeError, match='not open'):
            ctrl.poll('spectrum', 20.0)

    def test_read_before_open_raises(self, registry):
        key, ctrl = attach(registry)
        with pytest.raises(RuntimeError, match='not open'):
            ctrl.read('spectrum', lambda data: None)

    def test_polls_are_cleared_when_the_device_closes(self, registry, qtbot):
        key, ctrl = attach(registry)
        ctrl.thread.ini_hardware()
        ctrl.poll('spectrum', 20.0)
        ctrl.thread.close_hardware()
        assert ctrl._polled == {}
        ctrl.thread.ini_hardware()
        assert ctrl.poll('spectrum', 20.0) is not None

    def test_polling_again_with_the_same_period_returns_the_same_subscription(self, registry):
        key, ctrl = attach(registry)
        ctrl.thread.ini_hardware()
        assert ctrl.poll('spectrum', 20.0) is ctrl.poll('spectrum', 20.0)

    def test_polling_again_with_another_period_raises(self, registry):
        key, ctrl = attach(registry)
        ctrl.thread.ini_hardware()
        ctrl.poll('spectrum', 20.0)
        with pytest.raises(ValueError, match='already polled'):
            ctrl.poll('spectrum', 50.0)

    def test_stop_poll_keeps_the_last_value(self, registry, qtbot):
        key, ctrl = attach(registry)
        ctrl.thread.ini_hardware()
        ctrl.poll('spectrum', 20.0)
        qtbot.waitUntil(lambda: ctrl.spectrum is not None, timeout=2000)
        ctrl.stop_poll('spectrum')
        last = ctrl.spectrum
        qtbot.wait(100)
        assert ctrl.spectrum is last
        assert 'spectrum' not in ctrl._polled

    def test_stop_poll_of_an_unpolled_name_is_a_noop(self, registry):
        key, ctrl = attach(registry)
        ctrl.stop_poll('spectrum')


class TestPollPolicy:
    """policy= lets a caller ask for Subscription's 'all' (lossless - for recording) instead of
    the default 'latest' (a slow consumer may skip a reading - for display)."""

    def test_default_policy_is_latest(self, registry):
        key, ctrl = attach(registry)
        ctrl.thread.ini_hardware()
        assert ctrl.poll('spectrum', 20.0).policy == 'latest'

    def test_an_explicit_policy_is_honored(self, registry):
        key, ctrl = attach(registry)
        ctrl.thread.ini_hardware()
        assert ctrl.poll('spectrum', 20.0, policy='all').policy == 'all'

    def test_polling_again_with_the_same_policy_returns_the_same_subscription(self, registry):
        key, ctrl = attach(registry)
        ctrl.thread.ini_hardware()
        assert ctrl.poll('spectrum', 20.0, policy='all') is ctrl.poll('spectrum', 20.0, policy='all')

    def test_polling_again_with_a_different_policy_raises(self, registry):
        key, ctrl = attach(registry)
        ctrl.thread.ini_hardware()
        ctrl.poll('spectrum', 20.0, policy='latest')
        with pytest.raises(ValueError, match='already polled'):
            ctrl.poll('spectrum', 20.0, policy='all')


class TestClose:
    """Controller.close() - called right before the device thread itself closes, see
    DeviceRegistry._stop_thread."""

    def test_pending_reads_are_failed_and_cleared(self, registry, qtbot):
        key, ctrl = attach(registry)
        ctrl.thread.ini_hardware()
        ctrl.subscribe_requested.disconnect(ctrl.thread.subscribe)  # the request never reaches the thread
        received = []
        ctrl.read('exposure', received.append)
        assert len(ctrl._pending_reads) == 1
        with qtbot.waitSignal(ctrl.read_failed, timeout=2000) as blocker:
            ctrl.close()
        assert blocker.args == ['exposure', 'the device was closed']
        assert ctrl._pending_reads == set()
        assert received == []

    def test_polled_subscriptions_are_unsubscribed_and_cleared(self, registry, qtbot):
        key, ctrl = attach(registry)
        ctrl.thread.ini_hardware()
        ctrl.poll('spectrum', 20.0)
        qtbot.waitUntil(lambda: ctrl.spectrum is not None, timeout=2000)
        ctrl.close()
        assert ctrl._polled == {}


class TestBlockingRead:

    def test_script_thread_gets_the_reading(self, registry, qtbot):
        key, ctrl = attach(registry)
        ctrl.thread.ini_hardware()
        result = {}

        def script():
            result['value'] = ctrl.read_blocking('spectrum', timeout=3)

        worker = threading.Thread(target=script)
        worker.start()
        qtbot.waitUntil(lambda: not worker.is_alive(), timeout=5000)
        assert list(result['value']) == [1.0, 2.0, 3.0, 4.0]

    def test_fails_at_once_when_the_device_is_not_open(self, registry):
        key, ctrl = attach(registry)
        with pytest.raises(RuntimeError, match='not open'):
            ctrl.read_blocking('spectrum')


class TestNewReading:

    def test_each_poll_reading_is_announced(self, registry, qtbot):
        key, ctrl = attach(registry)
        ctrl.thread.ini_hardware()
        with qtbot.waitSignal(ctrl.new_reading, timeout=2000) as blocker:
            ctrl.poll('spectrum', 20.0)
        assert blocker.args[0] == 'spectrum'
        ctrl.stop_poll('spectrum')

    def test_the_reading_carries_a_real_wall_clock_read_time(self, registry, qtbot):
        # Not time.monotonic() - DeviceThread deliberately switched to time.time() so this
        # value can be used directly as a DataWithAxes.timestamp (see device_thread.py's note).
        import time as time_module

        key, ctrl = attach(registry)
        ctrl.thread.ini_hardware()
        before = time_module.time()
        with qtbot.waitSignal(ctrl.new_reading, timeout=2000) as blocker:
            ctrl.poll('spectrum', 20.0)
        after = time_module.time()
        name, data, read_time = blocker.args
        assert before <= read_time <= after
        ctrl.stop_poll('spectrum')


class Gained(Spectrometer):
    params = [{'name': 'gain', 'type': 'float', 'value': 1.0}]


class Grouped(Spectrometer):
    params = [{'name': 'group', 'type': 'group', 'children': []}]


class TestDeviceSettingsChanged:

    def test_a_plugin_driven_change_updates_the_settings_tree(self, registry, qtbot):
        key, ctrl = attach(registry, hardware_class=Gained, controller_id=20)
        ctrl.thread.ini_hardware()
        ctrl.thread._plugin_settings.child('gain').setValue(3.0)  # as the plugin would, on its own
        qtbot.waitUntil(lambda: ctrl.settings.child('gain').value() == 3.0, timeout=2000)

    def test_it_does_not_loop_back_as_a_write_to_the_device_settings(self, registry, qtbot):
        key, ctrl = attach(registry, hardware_class=Gained, controller_id=21)
        ctrl.thread.ini_hardware()
        calls = []
        ctrl.settings.sigTreeStateChanged.connect(lambda *_: calls.append(None))
        ctrl.thread._plugin_settings.child('gain').setValue(3.0)
        qtbot.waitUntil(lambda: ctrl.settings.child('gain').value() == 3.0, timeout=2000)
        # the device tree is unaffected a second time: no write was queued back to it
        assert ctrl.thread._plugin_settings.child('gain').value() == 3.0
        assert not ctrl._syncing_from_device

    def test_a_plugin_driven_limits_change_updates_the_settings_tree(self, registry, qtbot):
        """E.g. a plugin discovering its real choices only once open, via setLimits() inside its
        own open()/commit_settings."""
        key, ctrl = attach(registry, hardware_class=Gained, controller_id=23)
        ctrl.thread.ini_hardware()
        ctrl.thread._plugin_settings.child('gain').setLimits((0, 10))
        # .get, not []: 'limits' has no default entry at all until this arrives, unlike 'value' -
        # waitUntil only retries on AssertionError, so a KeyError on an early poll would fail outright
        qtbot.waitUntil(lambda: ctrl.settings.child('gain').opts.get('limits') == (0, 10), timeout=2000)

    def test_a_plugin_driven_options_change_updates_the_settings_tree(self, registry, qtbot):
        key, ctrl = attach(registry, hardware_class=Gained, controller_id=24)
        ctrl.thread.ini_hardware()
        ctrl.thread._plugin_settings.child('gain').setOpts(readonly=True)
        qtbot.waitUntil(lambda: ctrl.settings.child('gain').opts['readonly'] is True, timeout=2000)

    def test_a_plugin_driven_child_added_rebuilds_it_on_the_gui_tree(self, registry, qtbot):
        """The GUI side never sees the original Parameter the thread serialized - insertChild()
        builds a fresh one from its saved state (see controller.py's _on_device_settings_changed)."""
        key, ctrl = attach(registry, hardware_class=Grouped, controller_id=25)
        ctrl.thread.ini_hardware()
        ctrl.thread._plugin_settings.child('group').addChild(
            {'name': 'new_child', 'type': 'float', 'value': 2.5})
        # 'new_child' not in .names at all until this arrives - .child() would raise KeyError on
        # an early poll, and waitUntil only retries on AssertionError (see the .opts.get() fix above)
        qtbot.waitUntil(lambda: 'new_child' in ctrl.settings.child('group').names, timeout=2000)
        gui_child = ctrl.settings.child('group', 'new_child')
        assert gui_child.value() == 2.5
        thread_child = ctrl.thread._plugin_settings.child('group', 'new_child')
        assert gui_child is not thread_child  # rebuilt, not the same object crossing threads

    def test_a_plugin_driven_child_added_at_the_top_reaches_the_gui_tree(self, registry, qtbot):
        key, ctrl = attach(registry, hardware_class=Gained, controller_id=27)
        ctrl.thread.ini_hardware()
        ctrl.thread._plugin_settings.addChild({'name': 'top', 'type': 'float', 'value': 1.5})
        qtbot.waitUntil(lambda: 'top' in ctrl.settings.names, timeout=2000)
        assert ctrl.settings.child('top').value() == 1.5

    def test_a_malformed_child_added_emits_device_error_instead_of_crashing(self, registry, qtbot):
        """_on_device_settings_changed runs as a queued, cross-thread slot - an exception escaping
        it would crash the process (the exact shape of bug this PR's own crash fix addresses
        elsewhere), so it's caught and reported through device_error instead."""
        key, ctrl = attach(registry, hardware_class=Grouped, controller_id=26)
        ctrl.thread.ini_hardware()
        errors = []
        ctrl.device_error.connect(errors.append)
        ctrl._on_device_settings_changed(['group'], ('not a valid state', 0), 'childAdded')
        assert len(errors) == 1
        assert ctrl._syncing_from_device is False  # the flag is still released on failure


class TestGuiSettingsRelay:
    """The opposite direction from TestDeviceSettingsChanged above: a dock edit, relayed by
    Controller._relay_settings_change - connected once on Controller itself, not per
    DeviceWindow window (see that method's own docstring)."""

    def test_a_dock_edit_reaches_the_device(self, registry, qtbot):
        key, ctrl = attach(registry, hardware_class=Gained, controller_id=40)
        ctrl.thread.ini_hardware()
        ctrl.settings.child('gain').setValue(3.0)
        qtbot.waitUntil(lambda: ctrl.thread._plugin_settings.child('gain').value() == 3.0, timeout=2000)

    def test_a_dock_edit_fires_commit_settings_exactly_once_across_shared_attaches(self, registry, qtbot):
        """attach() is ref-counted: a second attach for the same key returns the same Controller,
        so this relay is only ever connected once no matter how many windows share the device - a
        per-window connection would instead fire once per open window for a single edit, double
        (or N-tuple) applying any real side effect commit_settings has."""
        class Tracked(Gained):
            def __init__(self):
                super().__init__()
                self.commit_calls = []

            def commit_settings(self, param):
                self.commit_calls.append((param.name(), param.value()))

        key = DeviceKey(hardware_class=Tracked, controller_id=41)
        first = registry.attach(key, Tracked)
        second = registry.attach(key, Tracked)
        assert first is second
        first.thread.ini_hardware()
        first.settings.child('gain').setValue(3.0)
        plugin = first.thread._plugin
        qtbot.waitUntil(lambda: bool(plugin.commit_calls), timeout=2000)
        qtbot.wait(100)  # give a would-be duplicate relay a chance to also fire
        assert plugin.commit_calls == [('gain', 3.0)]

    def test_a_dock_added_child_serializes_before_crossing_threads(self, registry, qtbot):
        """The opposite direction of TestDeviceSettingsChanged's own child-added test: a child
        added from the dock must not hand a live GUI-thread Parameter across the thread boundary
        - it's serialized to (state, pos) first, the same way the device->GUI direction already
        does, and rebuilt fresh on the device side."""
        key, ctrl = attach(registry, hardware_class=Grouped, controller_id=42)
        ctrl.thread.ini_hardware()
        ctrl.settings.child('group').addChild({'name': 'new_child', 'type': 'float', 'value': 2.5})
        qtbot.waitUntil(lambda: 'new_child' in ctrl.thread._plugin_settings.child('group').names, timeout=2000)
        device_child = ctrl.thread._plugin_settings.child('group', 'new_child')
        assert device_child.value() == 2.5
        gui_child = ctrl.settings.child('group', 'new_child')
        assert gui_child is not device_child  # rebuilt on the device side, not the same object


class Buttoned(Spectrometer):
    """A plugin with settings-tree buttons: a plain one, and a toggle with a LED its handler sets."""
    params = [{'name': 'home', 'type': 'action'},
              {'name': 'live', 'type': 'action_led', 'checkable': True}]

    def __init__(self):
        super().__init__()
        self.clicks = []
        self.commit_calls = []

    def open(self, settings):
        self.settings = settings
        settings.child('home').sigActivated.connect(lambda param: self.clicks.append(('home', None)))
        settings.child('live').sigActivated.connect(self._on_live)

    def _on_live(self, param):
        checked = param.opts['checked']
        self.clicks.append(('live', checked))
        param.setValue('true' if checked else 'false')

    def commit_settings(self, param):
        self.commit_calls.append(param.name())


class TestGuiSettingsButtons:
    """A click on a settings-tree button (``'action'``/``'action_led'``) runs the plugin's own
    ``sigActivated`` handlers on the device thread, as the legacy modules' ``update_settings`` does."""

    def test_a_click_runs_the_plugin_handler_once(self, registry, qtbot):
        key, ctrl = attach(registry, hardware_class=Buttoned, controller_id=60)
        ctrl.thread.ini_hardware()
        plugin = ctrl.thread._plugin
        ctrl.settings.child('home').activate()
        qtbot.waitUntil(lambda: plugin.clicks == [('home', None)], timeout=2000)
        qtbot.wait(100)  # a duplicate relay would land by now
        assert plugin.clicks == [('home', None)]
        assert plugin.commit_calls == ['home']

    def test_a_toggle_carries_its_checked_state(self, registry, qtbot):
        key, ctrl = attach(registry, hardware_class=Buttoned, controller_id=61)
        ctrl.thread.ini_hardware()
        plugin = ctrl.thread._plugin
        ctrl.settings.child('live').toggle(True)
        qtbot.waitUntil(lambda: plugin.clicks == [('live', True)], timeout=2000)
        ctrl.settings.child('live').toggle(False)
        qtbot.waitUntil(lambda: plugin.clicks == [('live', True), ('live', False)], timeout=2000)

    def test_what_the_handler_sets_comes_back_to_the_dock(self, registry, qtbot):
        key, ctrl = attach(registry, hardware_class=Buttoned, controller_id=62)
        ctrl.thread.ini_hardware()
        ctrl.settings.child('live').toggle(True)
        qtbot.waitUntil(lambda: ctrl.settings.child('live').value() == 'true', timeout=2000)

    def test_a_click_while_closed_reaches_nothing(self, registry, qtbot):
        key, ctrl = attach(registry, hardware_class=Buttoned, controller_id=63)
        errors = []
        ctrl.device_error.connect(errors.append)
        ctrl.settings.child('home').activate()
        qtbot.wait(200)
        assert errors == []


class SettingBacked(Spectrometer):
    params = [{'name': 'setpoint', 'type': 'float', 'limits': [0, 100]}]
    setpoint = control(setting='setpoint')


class TestGuiSettingsRelaySettingBacked:
    """setting=-backed controls route through write_requested instead of the generic dock relay
    (see Controller._relay_settings_change) - the open-check that implies needs its own coverage,
    separate from TestGuiSettingsRelay's plain-param tests above."""

    def test_a_dock_edit_on_a_setting_backed_control_reroutes_through_write_requested(self, registry, qtbot):
        key, ctrl = attach(registry, hardware_class=SettingBacked, controller_id=43)
        ctrl.thread.ini_hardware()
        with qtbot.waitSignal(ctrl.written, timeout=2000) as blocker:
            ctrl.settings.child('setpoint').setValue(42.0)
        assert blocker.args == ['setpoint', 42.0]

    def test_a_dock_edit_while_closed_fails_immediately(self, registry, qtbot):
        """The same rejection _require_open raises for the equivalent controller.<name> = value -
        not a write_requested left to queue and only fail after the full write-timeout wait."""
        key, ctrl = attach(registry, hardware_class=SettingBacked, controller_id=44)
        requests = []
        ctrl.write_requested.connect(lambda name, value: requests.append((name, value)))
        with qtbot.waitSignal(ctrl.write_failed, timeout=2000) as blocker:
            ctrl.settings.child('setpoint').setValue(42.0)
        assert blocker.args[0] == 'setpoint'
        assert 'not open' in blocker.args[1]
        assert requests == []  # never queued at all - no timeout wait involved



class Bounded(Spectrometer):
    params = [{'name': 'setpoint', 'type': 'float', 'value': 5., 'limits': [0, 100]}]
    setpoint = control(setting='setpoint')


class Exposed(Spectrometer):
    params = [{'title': 'Exposure:', 'name': 'integration', 'type': 'float', 'value': 10., 'suffix': 'ms',
               'limits': [1, 100]}]


class TestSettingChangesFollowed:
    """A quantity backed by a setting follows the setting's range and unit when the plugin changes them at run
    time (setLimits, or param_from_q(..., update_units=True) changing the suffix): its writes are checked against
    the new range, and the GUI side is told with quantity_updated"""

    def test_a_write_inside_limits_the_plugin_widened_is_accepted(self, registry, qtbot):
        key, ctrl = attach(registry, hardware_class=Bounded, controller_id=70)
        ctrl.thread.ini_hardware()
        ctrl.thread._plugin_settings.child('setpoint').setLimits((0, 500))
        qtbot.waitUntil(lambda: ctrl._quantity_named('setpoint').hi == 500, timeout=2000)
        with qtbot.waitSignal(ctrl.written, timeout=2000) as blocker:
            ctrl.write('setpoint', 300.0)
        assert blocker.args == ['setpoint', 300.0]

    def test_a_write_outside_limits_the_plugin_narrowed_is_refused(self, registry, qtbot):
        key, ctrl = attach(registry, hardware_class=Bounded, controller_id=71)
        ctrl.thread.ini_hardware()
        ctrl.thread._plugin_settings.child('setpoint').setLimits((0, 10))
        qtbot.waitUntil(lambda: ctrl._quantity_named('setpoint').hi == 10, timeout=2000)
        with pytest.raises(OutOfBounds):
            ctrl.write('setpoint', 50.0)

    def test_the_gui_side_is_told_of_a_new_range(self, registry, qtbot):
        key, ctrl = attach(registry, hardware_class=Bounded, controller_id=72)
        ctrl.thread.ini_hardware()
        with qtbot.waitSignal(ctrl.quantity_updated, timeout=2000) as blocker:
            ctrl.thread._plugin_settings.child('setpoint').setLimits((0, 500))
        assert blocker.args == ['setpoint']

    def test_a_setting_made_a_quantity_follows_its_suffix(self, registry, qtbot):
        from pymodaq_data import Q_
        from pymodaq_gui.parameter.utils import param_from_q
        key, ctrl = attach(registry, hardware_class=Exposed, controller_id=73)
        ctrl.thread.ini_hardware()
        ctrl.add_setting_quantity('integration')
        assert ctrl._quantity_named('integration').units == 'ms'
        with qtbot.waitSignal(ctrl.quantity_updated, timeout=2000) as blocker:
            param_from_q(Q_(0.02, 's'), ctrl.thread._plugin_settings.child('integration'), update_units=True)
        assert blocker.args == ['integration']
        assert ctrl._quantity_named('integration').units == 's'
        # what the extensions use reads the same quantity: it follows too
        from pymodaq.utils.managers.modules.quantity_modules import quantity_modules
        [module] = [m for m in quantity_modules(ctrl, 'camera') if m.quantity.name == 'integration']
        assert module.units == 's'

    def test_an_unrelated_options_change_tells_nothing(self, registry, qtbot):
        key, ctrl = attach(registry, hardware_class=Bounded, controller_id=74)
        ctrl.thread.ini_hardware()
        updates = []
        ctrl.quantity_updated.connect(updates.append)
        ctrl.thread._plugin_settings.child('setpoint').setOpts(readonly=True)
        qtbot.waitUntil(lambda: ctrl.settings.child('setpoint').opts['readonly'] is True, timeout=2000)
        assert updates == []


class TestOneOwnerOfTheQuantities:
    """The Controller holds a device's one live set of quantities: declared, made of settings, following their
    settings. A changed quantity is a new object; nobody is to keep one"""

    def test_a_quantity_is_asked_by_name(self, registry):
        key, ctrl = attach(registry, hardware_class=Bounded, controller_id=75)
        assert ctrl.quantity('setpoint').name == 'setpoint'
        assert [q.name for q in ctrl.quantities] == [q.name for q in ctrl.capabilities.quantities]
        with pytest.raises(ValueError):
            ctrl.quantity('nothing')

    def test_a_quantity_following_its_setting_is_replaced_not_edited(self, registry, qtbot):
        key, ctrl = attach(registry, hardware_class=Bounded, controller_id=76)
        ctrl.thread.ini_hardware()
        before = ctrl.quantity('setpoint')
        ctrl.thread._plugin_settings.child('setpoint').setLimits((0, 500))
        qtbot.waitUntil(lambda: ctrl.quantity('setpoint').hi == 500, timeout=2000)
        assert ctrl.quantity('setpoint') is not before and before.hi == 100  # whoever kept it sees no half change
        assert ctrl.capabilities.quantity('setpoint') is ctrl.quantity('setpoint')

    def test_what_was_built_before_a_change_sees_the_quantity_as_it_is_now(self, registry, qtbot):
        from pymodaq_data import Q_
        from pymodaq_gui.parameter.utils import param_from_q
        from pymodaq.utils.managers.modules.quantity_modules import quantity_modules
        key, ctrl = attach(registry, hardware_class=Exposed, controller_id=79)
        ctrl.thread.ini_hardware()
        ctrl.add_setting_quantity('integration')
        [module] = [m for m in quantity_modules(ctrl, 'camera') if m.name == 'integration']
        with qtbot.waitSignal(ctrl.quantity_updated, timeout=2000):
            param_from_q(Q_(0.02, 's'), ctrl.thread._plugin_settings.child('integration'), update_units=True)
        assert module.units == 's' and module.quantity is ctrl.quantity('integration')

    def test_the_capabilities_are_not_replaced_from_outside(self, registry):
        key, ctrl = attach(registry, hardware_class=Bounded, controller_id=77)
        with pytest.raises(AttributeError):
            ctrl.capabilities = None

    def test_a_plugin_s_own_capabilities_are_not_read(self, registry, qtbot):
        """Dropped: they were stored and acted on nowhere"""
        class Own(Bounded):
            def open(self, settings):
                super().open(settings)
                self.capabilities = Capabilities()

        key, ctrl = attach(registry, hardware_class=Own, controller_id=78)
        ctrl.thread.ini_hardware()
        qtbot.waitUntil(lambda: ctrl.connected, timeout=2000)
        assert [q.name for q in ctrl.quantities] == [q.name for q in Capabilities.from_device(Own).quantities]


class Switched(Spectrometer):
    mode = control(values=['internal', 'external', 'burst'])


class TestBounds:
    """The user narrows what a control may be set to: Min/Max for a continuous one, the allowed values for a discrete
    one. Every write is checked against them and the declared range, whoever writes"""

    def test_a_write_inside_the_bounds_reaches_the_device(self, registry, qtbot):
        key, ctrl = attach(registry, controller_id=80)
        ctrl.thread.ini_hardware()
        ctrl.set_bounds('exposure', (10, 20))
        with qtbot.waitSignal(ctrl.written, timeout=2000):
            ctrl.write('exposure', 15)

    @pytest.mark.parametrize('value', [5, 25])
    def test_a_write_outside_the_bounds_is_refused_before_the_device(self, registry, qtbot, value):
        key, ctrl = attach(registry, controller_id=81)
        ctrl.thread.ini_hardware()
        ctrl.set_bounds('exposure', (10, 20))
        requests = []
        ctrl.write_requested.connect(lambda *args: requests.append(args))
        with pytest.raises(OutOfBounds, match='10'):
            ctrl.write('exposure', value)
        assert requests == []

    def test_the_declared_range_is_checked_for_every_control(self, registry, qtbot):
        """Not only a setting-backed one: exposure is declared lo=1, hi=1000"""
        key, ctrl = attach(registry, controller_id=82)
        ctrl.thread.ini_hardware()
        with pytest.raises(OutOfBounds):
            ctrl.write('exposure', 5000)

    def test_bounds_only_narrow_the_declared_range(self, registry):
        key, ctrl = attach(registry, controller_id=83)
        ctrl.set_bounds('exposure', (0, 5000))
        assert ctrl.limits('exposure') == (1, 1000)
        assert ctrl.bounds('exposure') == (0, 5000)  # what the user set, kept as set

    def test_a_bound_can_be_left_open(self, registry):
        key, ctrl = attach(registry, controller_id=84)
        ctrl.set_bounds('exposure', (None, 50))
        assert ctrl.limits('exposure') == (1, 50)
        assert ctrl.allows('exposure', 2) and not ctrl.allows('exposure', 60)

    def test_none_takes_the_bounds_away(self, registry):
        key, ctrl = attach(registry, controller_id=85)
        ctrl.set_bounds('exposure', (10, 20))
        ctrl.set_bounds('exposure', None)
        assert ctrl.bounds('exposure') is None and ctrl.limits('exposure') == (1, 1000)

    def test_a_discrete_control_allows_some_of_its_values(self, registry, qtbot):
        key, ctrl = attach(registry, hardware_class=Switched, controller_id=86)
        ctrl.thread.ini_hardware()
        ctrl.set_bounds('mode', ['internal', 'external'])
        assert ctrl.limits('mode') == ['internal', 'external']
        with pytest.raises(OutOfBounds, match='burst'):
            ctrl.write('mode', 'burst')
        with qtbot.waitSignal(ctrl.written, timeout=2000):
            ctrl.write('mode', 'external')

    def test_a_discrete_control_refuses_a_value_it_does_not_have(self, registry):
        key, ctrl = attach(registry, hardware_class=Switched, controller_id=87)
        with pytest.raises(ValueError, match='single'):
            ctrl.set_bounds('mode', ['internal', 'single'])

    def test_a_measurement_has_no_bounds(self, registry):
        key, ctrl = attach(registry, controller_id=88)
        with pytest.raises(ValueError):
            ctrl.set_bounds('spectrum', (0, 1))

    def test_continuous_bounds_need_a_pair(self, registry):
        key, ctrl = attach(registry, controller_id=89)
        with pytest.raises(ValueError):
            ctrl.set_bounds('exposure', ['a', 'b'])
        with pytest.raises(ValueError):
            ctrl.set_bounds('exposure', (20, 10))

    def test_a_change_of_bounds_is_told(self, registry, qtbot):
        key, ctrl = attach(registry, controller_id=90)
        with qtbot.waitSignal(ctrl.quantity_updated, timeout=1000) as blocker:
            ctrl.set_bounds('exposure', (10, 20))
        assert blocker.args == ['exposure']

    def test_an_array_value_is_checked_element_by_element(self, registry, qtbot):
        key, ctrl = attach(registry, controller_id=91)
        ctrl.set_bounds('exposure', (10, 20))
        assert ctrl.allows('exposure', np.array([10, 15, 20]))
        assert not ctrl.allows('exposure', np.array([10, 25]))

    def test_a_setting_backed_range_change_still_meets_the_bounds(self, registry, qtbot):
        key, ctrl = attach(registry, hardware_class=Bounded, controller_id=92)
        ctrl.thread.ini_hardware()
        ctrl.set_bounds('setpoint', (10, 80))
        ctrl.thread._plugin_settings.child('setpoint').setLimits((0, 50))
        qtbot.waitUntil(lambda: ctrl.limits('setpoint') == (10, 50), timeout=2000)

class TestConfigDefaults:
    """WRITE_TIMEOUT_S/READ_TIMEOUT_S come from config_template.toml's [device_window] section,
    not a hardcoded literal - but stay plain module globals (not read fresh on every call) so
    the rest of this file can monkeypatch them directly."""

    def test_write_timeout_comes_from_config(self):
        from pymodaq_utils.config import GlobalConfig as Config
        config = Config()
        assert controller_module.WRITE_TIMEOUT_S == config('pymodaq', 'device_window', 'write_timeout_s')

    def test_read_timeout_comes_from_config(self):
        from pymodaq_utils.config import GlobalConfig as Config
        config = Config()
        assert controller_module.READ_TIMEOUT_S == config('pymodaq', 'device_window', 'read_timeout_s')
